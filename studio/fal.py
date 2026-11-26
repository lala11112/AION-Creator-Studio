"""fal.ai image-to-video from storyboard images only (curated endpoints, no text-to-video).

- The API key lives in Windows DPAPI under the app data folder. It is never returned, logged or stored in a job.
- Submit persists the request id and queue URLs before any polling starts.
- Failed, uncertain or interrupted submissions are never resubmitted automatically.
- Result downloads go to an https media host without credentials. The API host allowlist is enforced on every call.

Verified against fal's queue documentation (2026-10-30): submit/status/result/cancel paths, the
Authorization header, and status fields. Storage upload and pricing endpoints are not documented,
so images are sent as JPEG data URIs (<= 2 MB) and prices come from the model pages (as of 2026-10-30).
"""
from __future__ import annotations

import base64
import datetime as dt
import http.client
import io
import json
import math
import re
import shutil
import ssl
import threading
import time
import urllib.error
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

import certifi

from .secret_store import SecretError, read_json_secret, write_json_secret
from .store import Invalid, atomic_json, identifier, now, uid

QUEUE_HOST = 'queue.fal.run'
PRICE_AS_OF = '2026-10-30'
PROMO_UNTIL = dt.date(2026, 10, 31)
DURATIONS = (5, 8, 10)
RESOLUTIONS = ('480P', '768P', '1080P')
MAX_PROMPT = 2000
MAX_IMAGE_EDGE = 1536
MAX_DATA_URI_BYTES = 2 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
POLL_SECONDS = 4
POLL_DEADLINE_SECONDS = 45 * 60
MAX_TRANSIENT = 20
PENDING = ('preparing', 'submitted', 'queued', 'running')
# An uncertain record that already has a fal request id can still be collected (never resubmitted).
RESUMABLE = ('submitted', 'queued', 'running', 'uncertain')
# A new request for the same scene waits until these are settled.
BLOCKING = PENDING + ('uncertain',)
DISMISSIBLE = ('preparing', 'uncertain', 'failed', 'cancelled', 'lost')
DETACHED_MESSAGE = '앱을 닫아 진행 확인을 멈췄어요. 접수된 요청은 취소하지 않았어요. 다음 실행에서 결과 가져오기로 회수할 수 있어요.'
UNCLEAR_CANCEL_MESSAGE = '취소 응답을 확인하지 못했어요. 접수 여부를 fal.ai 대시보드에서 확인해 주세요. 결과 가져오기로 다시 확인할 수 있어요.'
ACCEPTED_CANCEL_MESSAGE = '취소 신호를 보냈지만 fal.ai가 이미 실행 중이라 완료될 수 있어요. 완료되면 과금될 수 있어요. 결과 가져오기로 확인하거나 fal.ai 대시보드에서 접수 여부를 확인해 주세요.'

# Per-second USD. minimax rates are per resolution: (promotional until PROMO_UNTIL, regular).
MODELS = {
    'fast': {'label': '빠른 초안 (기본)', 'endpoint': 'minimax/h3-max-turbo/image-to-video', 'kind': 'minimax',
             'rates': {'480P': (0.01625, 0.025), '768P': (0.026, 0.04), '1080P': (0.052, 0.08)}, 'promo': True},
    'quality': {'label': '고품질', 'endpoint': 'minimax/h3-max/image-to-video', 'kind': 'minimax',
                'rates': {'480P': (0.0325, 0.05), '768P': (0.052, 0.08), '1080P': (0.104, 0.16)}, 'promo': True},
    # Kling price is not confirmed on the model page (404 at check time); value taken from the handoff table.
    'audio': {'label': '소리 포함 (Kling 3)', 'endpoint': 'fal-ai/kling-video/v3/standard/image-to-video', 'kind': 'kling',
              'rates': {None: (0.14, 0.14)}, 'promo': False},
}
MEDIA_HOST_SUFFIX = '.fal.media'
GOOGLE_MEDIA_HOST = 'storage.googleapis.com'
GOOGLE_MEDIA_PREFIX = '/falserverless/'


class FalError(Invalid):
    def __init__(self, message, code=None, uncertain=False):
        super().__init__(message)
        self.code = code
        self.uncertain = uncertain


def usd_per_second(model, resolution=None, today=None):
    spec = MODELS[model]
    key = resolution if spec['kind'] == 'minimax' else None
    promo, regular = spec['rates'][key]
    today = today or dt.date.today()
    return promo if spec['promo'] and today <= PROMO_UNTIL else regular


def estimate_usd(model, resolution, duration, today=None):
    return round(usd_per_second(model, resolution, today) * duration, 4)


def clean_request(data):
    model = data.get('model')
    if model not in MODELS:
        raise Invalid('영상 모델을 선택해 주세요.')
    kind = MODELS[model]['kind']
    resolution = None
    if kind == 'minimax':
        resolution = data.get('resolution')
        if resolution not in RESOLUTIONS:
            raise Invalid('해상도를 선택해 주세요.')
    duration = data.get('durationSec')
    if isinstance(duration, bool) or not isinstance(duration, int) or duration not in DURATIONS:
        raise Invalid('길이는 5·8·10초 중에서 선택해 주세요.')
    prompt = data.get('prompt')
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT:
        raise Invalid('영상 설명은 1~2,000자로 입력해 주세요.')
    estimated = data.get('estimatedUsd')
    if isinstance(estimated, bool) or not isinstance(estimated, (int, float)) or not math.isfinite(estimated) or estimated < 0:
        raise Invalid('예상 금액을 다시 확인해 주세요.')
    request_key = data.get('requestKey')
    if not isinstance(request_key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', request_key):
        raise Invalid('요청 번호가 없어요. 화면을 새로고침한 뒤 다시 눌러 주세요.')
    board = data.get('boardId')
    return {'model': model, 'kind': kind, 'resolution': resolution, 'duration': duration, 'prompt': prompt.strip(),
            'estimatedUsd': float(estimated), 'sceneId': identifier(data.get('sceneId')),
            'imageAssetId': identifier(data.get('imageAssetId')), 'boardId': identifier(board) if board else None,
            'requestKey': request_key}


def counts_toward_spend(record):
    """Requests that reached fal, or may have, count toward the app's estimate. Dismissing a record keeps them counted."""
    sending = record.get('state') == 'preparing' and bool(record.get('submittingAt'))  # the POST may have arrived
    return bool(record.get('requestId')) or record.get('state') == 'uncertain' or sending


def needs_dashboard_check(record):
    state = record.get('state')
    return state in ('preparing', 'uncertain') or (bool(record.get('requestId')) and state in ('failed', 'lost'))


def spent_usd(project):
    rows = list(project.get('aiVideoGenerations', [])) + list(project.get('aiVideoLedger', []))
    return round(sum(float(r.get('estimatedUsd') or 0) for r in rows if counts_toward_spend(r)), 2)


def validate_key(value):
    if not isinstance(value, str):
        raise Invalid('fal.ai 키를 입력해 주세요.')
    clean = value.strip()
    if not 20 <= len(clean) <= 300 or any(ord(c) < 33 or ord(c) > 126 for c in clean):
        raise Invalid('fal.ai 키 형식을 확인해 주세요. 키를 공백 없이 그대로 붙여 넣어 주세요.')
    return clean


def _queue_url(url):
    parsed = urlsplit(url) if isinstance(url, str) else None
    if not parsed or parsed.scheme != 'https' or parsed.hostname != QUEUE_HOST or parsed.username or parsed.password:
        raise FalError('허용되지 않은 fal.ai 주소예요.', code='fal_host')
    return url


def _media_url_ok(url):
    parsed = urlsplit(url) if isinstance(url, str) else None
    if not parsed or parsed.scheme != 'https' or parsed.username or parsed.password or not parsed.hostname:
        return False
    host = parsed.hostname
    return host.endswith(MEDIA_HOST_SUFFIX) or (host == GOOGLE_MEDIA_HOST and parsed.path.startswith(GOOGLE_MEDIA_PREFIX))


def _ssl_context():
    """Windows roots plus Mozilla's: Python only sees roots Windows already downloaded, and the fal media CDN's
    root (SSL.com TLS ECC Root CA 2022) was missing, so every result download failed verification."""
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


SSL_CONTEXT = _ssl_context()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _transport(method, url, headers, data, timeout=60):
    """Return (status, body bytes); HTTP errors come back as statuses. Redirects are not followed."""
    request = Request(url, method=method, headers=headers, data=data)
    try:
        response = build_opener(HTTPSHandler(context=SSL_CONTEXT), _NoRedirect()).open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        return response.code, response.read(MAX_JSON_BYTES)


def _download(url, destination, limit=MAX_DOWNLOAD_BYTES, timeout=300):
    request = Request(url, method='GET', headers={'Accept': 'video/mp4,*/*'})
    try:
        with build_opener(HTTPSHandler(context=SSL_CONTEXT), _NoRedirect()).open(request, timeout=timeout) as response:
            if response.status != 200:
                raise FalError('결과 영상을 내려받지 못했어요.', code='fal_download')
            expected = response.headers.get('Content-Length')
            total = 0
            with Path(destination).open('xb') as out:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > limit:
                        raise FalError('결과 영상이 허용 크기를 넘어 내려받지 않았어요.', code='fal_download')
                    out.write(chunk)
            # A connection closed early reads as a short, silent end of file.
            if expected and expected.isdigit() and total != int(expected):
                raise FalError('결과 영상이 끝까지 내려받아지지 않았어요. 결과 가져오기로 다시 시도할 수 있어요.', code='fal_download', uncertain=True)
    except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException):
        raise FalError('결과 영상을 내려받지 못했어요. 결과 가져오기로 다시 시도할 수 있어요.', code='fal_download', uncertain=True) from None


STATUS_MESSAGES = {
    401: ('fal.ai 키를 확인해 주세요. 키가 맞지 않거나 사용할 수 없어요.', 'fal_auth'),
    403: ('fal.ai 잔액이나 사용 한도를 확인해 주세요.', 'fal_billing'),
    404: ('fal.ai에서 요청을 찾지 못했어요. 다른 계정의 요청이거나 이미 지워졌을 수 있어요.', 'fal_not_found'),
    422: ('입력 조건(이미지 크기·비율 등)이 맞지 않아요. 콘티 이미지를 바꿔 보세요.', 'fal_input'),
    429: ('fal.ai 요청이 많아요. 잠시 뒤 다시 확인해 주세요.', 'fal_rate'),
}


class FalClient:
    def __init__(self, key, transport=None, download=None):
        self._key = key
        self.transport = transport or _transport
        self.download_file = download or _download

    def _raw(self, method, url, body=None):
        _queue_url(url)
        headers = {'Authorization': 'Key ' + self._key, 'Accept': 'application/json'}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        try:
            code, raw = self.transport(method, url, headers, data)
        # http.client errors (IncompleteRead, BadStatusLine...) are not OSError: a garbled answer is just as uncertain.
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException):
            raise FalError('fal.ai에 연결하지 못했어요. 요청이 접수됐는지 확인할 수 없어 자동으로 다시 보내지 않았어요.', code='fal_network', uncertain=True) from None
        return code, raw

    def _send(self, method, url, body=None):
        code, raw = self._raw(method, url, body)
        if 200 <= code < 300:
            try:
                return json.loads(raw or b'{}')
            except ValueError:
                raise FalError('fal.ai 응답을 읽지 못했어요.', code='fal_response', uncertain=method == 'POST') from None
        if code >= 500:
            raise FalError(f'fal.ai 서버 응답 오류 (HTTP {code}). 자동으로 다시 보내지 않았어요.', code='fal_server', uncertain=True)
        message, code_name = STATUS_MESSAGES.get(code, (f'fal.ai 응답 오류 (HTTP {code})', 'fal_http'))
        raise FalError(message, code=code_name)

    def submit(self, endpoint, payload):
        body = self._send('POST', f'https://{QUEUE_HOST}/{endpoint}', payload)
        request_id = body.get('request_id')
        urls = {k: body.get(k) for k in ('status_url', 'response_url', 'cancel_url')}
        if not isinstance(request_id, str) or not request_id or not all(isinstance(v, str) for v in urls.values()):
            raise FalError('fal.ai 요청 번호를 받지 못했어요. 접수 여부를 fal.ai 대시보드에서 확인해 주세요.', code='fal_response', uncertain=True)
        for value in urls.values():
            try:
                _queue_url(value)
            except FalError:
                # The request was already accepted by fal; only its URLs are unusable.
                raise FalError('fal.ai가 알 수 없는 주소를 돌려줘서 요청 상태를 확인할 수 없어요. 접수 여부를 fal.ai 대시보드에서 확인해 주세요.',
                               code='fal_host', uncertain=True) from None
        return {'requestId': request_id, 'statusUrl': urls['status_url'], 'responseUrl': urls['response_url'],
                'cancelUrl': urls['cancel_url'], 'queuePosition': body.get('queue_position')}

    def status(self, status_url):
        body = self._send('GET', status_url)
        return {'status': body.get('status'), 'queuePosition': body.get('queue_position'),
                'error': body.get('error'), 'errorType': body.get('error_type')}

    def result(self, response_url):
        return self._send('GET', response_url)

    def cancel(self, cancel_url):
        """Return the HTTP code and the documented status word (OK, ALREADY_COMPLETED, CANCELLATION_REQUESTED, NOT_FOUND)."""
        code, raw = self._raw('PUT', cancel_url)
        try:
            word = json.loads(raw or b'{}').get('status')
        except (ValueError, AttributeError):
            word = None
        return {'code': code, 'status': word if isinstance(word, str) else None}

    def check_key(self, endpoint):
        owner_app = '/'.join(endpoint.split('/')[:2])
        code, _ = self._raw('GET', f'https://{QUEUE_HOST}/{owner_app}/requests/{uuid.uuid4().hex}/status')
        if code == 401:
            return 'rejected'
        if code == 403:
            # Billing, usage limit or permission: the key itself may be fine.
            return 'forbidden'
        if code in (200, 404):
            return 'accepted'
        raise FalError('fal.ai 키를 확인하지 못했어요. 잠시 뒤 다시 시도해 주세요.', code='fal_unknown', uncertain=True)

    def download(self, url, destination):
        if not _media_url_ok(url):
            raise FalError('허용되지 않은 결과 영상 주소예요.', code='fal_host')
        self.download_file(url, destination)


def image_data_uri(path, kind):
    from PIL import Image
    try:
        with Image.open(path) as source:
            width, height = source.size
            if kind == 'kling':
                if min(width, height) < 300:
                    raise FalError('이 모델은 콘티 이미지의 짧은 변이 300px 이상이어야 해요.', code='fal_input')
                if not 0.4 <= width / height <= 2.5:
                    raise FalError('이 모델은 가로세로 비율이 0.4~2.5인 콘티 이미지만 받아요.', code='fal_input')
            image = source.convert('RGB')
            image.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE))
            buffer = io.BytesIO()
            image.save(buffer, 'JPEG', quality=90)
    except FalError:
        raise
    except (OSError, ValueError):
        raise FalError('콘티 이미지를 읽지 못했어요. PNG 또는 JPEG 콘티를 다시 만들어 주세요.', code='fal_input') from None
    data = buffer.getvalue()
    if len(data) > MAX_DATA_URI_BYTES:
        raise FalError('콘티 이미지가 전송 한도(2MB)를 넘어요. 더 단순한 콘티로 다시 만들어 주세요.', code='fal_input')
    return 'data:image/jpeg;base64,' + base64.b64encode(data).decode('ascii')


def build_payload(request, data_uri):
    if request['kind'] == 'minimax':
        return {'image_url': data_uri, 'prompt': request['prompt'], 'duration': float(request['duration']),
                'resolution': request['resolution'], 'prompt_expansion_mode': 'balanced'}
    return {'start_image_url': data_uri, 'prompt': request['prompt'], 'duration': str(request['duration']),
            'generate_audio': True}


class FalKeyStore:
    def __init__(self, data_root):
        self.directory = Path(data_root) / 'fal'
        self.secret_path = self.directory / 'key.dpapi'
        self.meta_path = self.directory / 'key.json'

    def status(self):
        if not self.secret_path.exists():
            return {'connected': False}
        meta = {}
        if self.meta_path.exists():
            try:
                meta = json.loads(self.meta_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                meta = {}
        return {'connected': True, 'last4': str(meta.get('last4', ''))[:4], 'savedAt': meta.get('savedAt')}

    def save(self, key):
        clean = validate_key(key)
        write_json_secret(self.secret_path, {'key': clean})
        atomic_json(self.meta_path, {'last4': clean[-4:], 'savedAt': now()})
        return self.status()

    def load(self):
        try:
            value = read_json_secret(self.secret_path)
        except SecretError as exc:
            raise FalError(str(exc), code='fal_key_unreadable') from None
        if not value or not isinstance(value.get('key'), str):
            raise FalError('fal.ai 연결이 필요해요. AI 연결에서 키를 넣어 주세요.', code='fal_not_connected')
        return value['key']

    def delete(self):
        self.secret_path.unlink(missing_ok=True)
        self.meta_path.unlink(missing_ok=True)
        return {'connected': False}


class FalVideoService:
    def __init__(self, data_root, transport=None, download=None, poll_seconds=POLL_SECONDS, deadline_seconds=POLL_DEADLINE_SECONDS):
        self.keys = FalKeyStore(data_root)
        self.transport = transport
        self.download = download
        self.poll_seconds = poll_seconds
        self.deadline_seconds = deadline_seconds
        self.lock = threading.RLock()

    def client(self):
        return FalClient(self.keys.load(), self.transport, self.download)

    def status(self, today=None):
        today = today or dt.date.today()
        models = []
        for key, spec in MODELS.items():
            rates = {res: usd_per_second(key, res, today) for res in RESOLUTIONS} if spec['kind'] == 'minimax' else {'*': usd_per_second(key, None, today)}
            models.append({'id': key, 'label': spec['label'], 'resolutions': list(RESOLUTIONS) if spec['kind'] == 'minimax' else [],
                           'ratePerSecond': rates})
        return {**self.keys.status(), 'models': models, 'durations': list(DURATIONS), 'priceAsOf': PRICE_AS_OF,
                'promoEnds': PROMO_UNTIL.isoformat(), 'unit': 'USD'}

    def check_key(self):
        verdict = self.client().check_key(MODELS['fast']['endpoint'])
        return {'verdict': verdict, 'checkedAt': now()}

    @staticmethod
    def _find(project, record_id):
        record = next((r for r in project.get('aiVideoGenerations', []) if r.get('id') == record_id), None)
        if record is None:
            raise Invalid('영상 요청 기록을 찾지 못했어요.')
        return record

    def record(self, store, project_id, record_id):
        return copy_record(self._find(store.get(project_id), record_id))

    def _update(self, store, project_id, record_id, **values):
        def apply(project):
            record = self._find(project, record_id)
            record.update(values)
            record['updatedAt'] = now()
        store.mutate(project_id, apply)
        return self.record(store, project_id, record_id)

    def prepare(self, store, project_id, data, today=None):
        return self.prepare_request(store, project_id, data, today)[0]

    def by_request_key(self, store, project_id, key):
        if not isinstance(key, str):
            return None
        record = next((r for r in store.get(project_id).get('aiVideoGenerations', []) if r.get('requestKey') == key), None)
        return copy_record(record) if record else None

    def prepare_request(self, store, project_id, data, today=None):
        """Validate and persist a pending record; returns (record, created). No network call happens here.

        A repeated request key returns the record it already made, so a retried request never makes a second one.
        A scene that still has a pending or uncertain request refuses a new one until that request is settled.
        """
        request = clean_request(data)
        if not self.keys.status()['connected']:
            raise FalError('fal.ai 연결이 필요해요. AI 연결에서 키를 넣어 주세요.', code='fal_not_connected')
        snapshot = store.get(project_id)
        scene = next((s for s in snapshot['scenes'] if s['id'] == request['sceneId']), None)
        if scene is None:
            raise Invalid('장면을 찾지 못했어요.')
        asset = next((a for a in snapshot['assets'] if a['id'] == request['imageAssetId']), None)
        if asset is None or asset.get('kind') != 'image':
            raise Invalid('콘티 이미지를 먼저 골라 주세요.')
        if request['boardId'] and not any(b['id'] == request['boardId'] and b['assetId'] == asset['id'] for b in scene.get('storyboards', [])):
            raise Invalid('선택한 콘티 후보를 찾지 못했어요. 장면을 다시 열어 주세요.')
        server_estimate = estimate_usd(request['model'], request['resolution'], request['duration'], today)
        if abs(server_estimate - request['estimatedUsd']) > 0.0005:
            raise Invalid(f'예상 금액이 바뀌었어요. 지금 약 ${server_estimate:.2f}입니다. 확인 후 다시 눌러 주세요.')
        record = {'id': uid(), 'state': 'preparing', 'model': request['model'], 'label': MODELS[request['model']]['label'],
                  'endpoint': MODELS[request['model']]['endpoint'], 'kind': request['kind'], 'sceneId': request['sceneId'],
                  'imageAssetId': request['imageAssetId'], 'boardId': request['boardId'], 'resolution': request['resolution'],
                  'durationSec': request['duration'], 'prompt': request['prompt'], 'estimatedUsd': server_estimate,
                  'priceAsOf': PRICE_AS_OF, 'requestId': None, 'statusUrl': None, 'responseUrl': None, 'cancelUrl': None,
                  'queuePosition': None, 'assetId': None, 'error': None, 'errorCode': None, 'jobId': None,
                  'requestKey': request['requestKey'], 'createdAt': now(), 'updatedAt': now()}
        outcome = {}

        def apply(project):
            records = project.setdefault('aiVideoGenerations', [])
            same = next((r for r in records if r.get('requestKey') == request['requestKey']), None)
            if same is not None:
                outcome.update(record=copy_record(same), created=False)
                return
            blocker = next((r for r in records if r.get('sceneId') == request['sceneId'] and r.get('state') in BLOCKING), None)
            if blocker is not None:
                raise Invalid('이 장면에 아직 확인되지 않은 영상 요청이 있어요. 결과 가져오기로 확인하거나, fal.ai 대시보드에서 접수 여부를 확인한 뒤 목록에서 지워 주세요.')
            records.append(record)
            outcome.update(record=copy_record(record), created=True)

        store.mutate(project_id, apply)
        return outcome['record'], outcome['created']

    def attach_job(self, store, project_id, record_id, job_id):
        return self._update(store, project_id, record_id, jobId=job_id)

    def run_generation(self, store, media, project_id, record_id, progress, cancel):
        record = self.record(store, project_id, record_id)
        if record['state'] != 'preparing':
            raise Invalid('이미 처리된 영상 요청이에요.')
        if cancel.is_set():
            self._update(store, project_id, record_id, state='cancelled', error='제출 전에 취소해 과금되지 않았어요.')
            raise RuntimeError('영상 생성을 취소했습니다.')
        progress(.05, '콘티 이미지를 전송용으로 바꾸는 중')
        try:
            client = self.client()
            path = store.resolve_asset(project_id, record['imageAssetId'])
            payload = build_payload({'kind': record['kind'], 'prompt': record['prompt'], 'duration': record['durationSec'],
                                     'resolution': record['resolution']}, image_data_uri(path, record['kind']))
        except FalError as exc:
            self._update(store, project_id, record_id, state='failed', error=str(exc), errorCode=exc.code)
            raise
        progress(.15, '영상 생성 요청을 보내는 중')
        if cancel.is_set():
            self._update(store, project_id, record_id, state='cancelled', error='제출 전에 취소해 과금되지 않았어요.')
            raise RuntimeError('영상 생성을 취소했습니다.')
        # From here fal may accept (and bill) the request: an app closed mid-POST comes back as uncertain.
        self._update(store, project_id, record_id, submittingAt=now())
        try:
            submitted = client.submit(record['endpoint'], payload)
        except FalError as exc:
            state = 'uncertain' if exc.uncertain else 'failed'
            detail = ' 자동으로 다시 보내지 않았어요. fal.ai 대시보드에서 접수 여부를 확인해 주세요.' if exc.uncertain else ''
            self._update(store, project_id, record_id, state=state, error=str(exc) + detail, errorCode=exc.code)
            raise
        # The request id and every queue URL are durable before the first poll.
        self._update(store, project_id, record_id, state='submitted', submittedAt=now(), queuePosition=submitted['queuePosition'],
                     requestId=submitted['requestId'], statusUrl=submitted['statusUrl'], responseUrl=submitted['responseUrl'],
                     cancelUrl=submitted['cancelUrl'])
        return self._collect(store, media, project_id, record_id, client, progress, cancel)

    def recover_interrupted(self, store, project_id, record_id):
        """Called at startup for a generation job the closed app interrupted. A request that was being sent may have
        been accepted (and billed): it becomes uncertain, so it counts toward spend and needs a dashboard check."""
        try:
            record = self.record(store, project_id, record_id)
        except (Invalid, KeyError, OSError):
            return
        if record.get('state') == 'preparing' and record.get('submittingAt'):
            self._update(store, project_id, record_id, state='uncertain', errorCode='fal_interrupted',
                         error='앱이 요청을 보내는 중에 닫혀 접수 여부를 알 수 없어요. fal.ai 대시보드에서 확인한 뒤 정해 주세요.')

    def resume(self, store, media, project_id, record_id, progress, cancel):
        record = self.record(store, project_id, record_id)
        if not record.get('requestId') or record['state'] not in RESUMABLE:
            raise Invalid('다시 가져올 수 있는 요청이 없어요. 새로 만들면 새 요청으로 과금됩니다.')
        return self._collect(store, media, project_id, record_id, self.client(), progress, cancel)

    def cancel_record(self, store, project_id, record_id):
        """Cancel without a live job (for example after an app restart). Never resubmits."""
        record = self.record(store, project_id, record_id)
        if record['state'] not in PENDING or record['state'] == 'preparing' or not record.get('cancelUrl'):
            raise Invalid('취소할 수 있는 진행 중 요청이 없어요.')
        answer = self._ask_cancel(self.client(), record)
        if answer == 'cancelled':
            return self._update(store, project_id, record_id, state='cancelled',
                                error='취소했어요. 아직 대기 중이던 요청이라 실행되지 않았어요.')
        if answer == 'completed':
            return self._update(store, project_id, record_id, state='submitted',
                                error='fal.ai에서 이미 완료돼 취소하지 못했어요. 결과 가져오기를 눌러 영상을 받아 주세요.')
        return self._update(store, project_id, record_id, state='uncertain',
                            error=ACCEPTED_CANCEL_MESSAGE if answer == 'requested' else UNCLEAR_CANCEL_MESSAGE)

    @staticmethod
    def _ask_cancel(client, record):
        """Classify fal's cancel answer. Only the documented 'OK' means the queued request will not run.

        fal's queue documentation (checked 2026-10-30): 200 {"status":"OK"} removed from the queue;
        400 {"status":"ALREADY_COMPLETED"}; 202 {"status":"CANCELLATION_REQUESTED"} may still complete;
        404 {"status":"NOT_FOUND"}. Anything else is unclear.
        """
        try:
            answer = client.cancel(record['cancelUrl'])
        except FalError:
            return 'unknown'
        code, word = answer['code'], answer['status']
        if code == 200 and word == 'OK':
            return 'cancelled'
        if code == 400 and word == 'ALREADY_COMPLETED':
            return 'completed'
        if code == 202 and word == 'CANCELLATION_REQUESTED':
            return 'requested'
        return 'unknown'

    def _pause(self, cancel, ignore_cancel):
        # A refused cancel leaves the event set; waiting on it would spin, so use a plain timer then.
        if ignore_cancel:
            time.sleep(self.poll_seconds)
        else:
            cancel.wait(self.poll_seconds)

    def dismiss(self, store, project_id, record_id, confirmed=False):
        record = self.record(store, project_id, record_id)
        if record['state'] not in DISMISSIBLE:
            raise Invalid('진행 중이거나 완료된 요청은 지울 수 없어요.')
        if needs_dashboard_check(record) and not confirmed:
            raise Invalid('목록에서 지우기 전에 fal.ai 대시보드에서 이 요청이 접수됐는지 확인해 주세요. 확인했다면 체크한 뒤 다시 눌러 주세요.')

        def apply(project):
            records = project.get('aiVideoGenerations', [])
            removed = next((r for r in records if r.get('id') == record_id), None)
            project['aiVideoGenerations'] = [r for r in records if r.get('id') != record_id]
            if removed and counts_toward_spend(removed):
                project.setdefault('aiVideoLedger', []).append({
                    'id': removed['id'], 'sceneId': removed.get('sceneId'), 'state': removed.get('state'),
                    'requestId': removed.get('requestId'), 'estimatedUsd': removed.get('estimatedUsd') or 0, 'dismissedAt': now()})

        store.mutate(project_id, apply)

    def _collect(self, store, media, project_id, record_id, client, progress, cancel):
        record = self.record(store, project_id, record_id)
        deadline = time.monotonic() + self.deadline_seconds
        transient = 0
        last_state = None
        ignore_cancel = False  # fal said the request already completed: keep polling to collect it
        while True:
            if cancel.is_set() and getattr(cancel, 'closing', False):
                # App shutdown: stop watching but leave the paid request alone for the next run.
                raise RuntimeError(DETACHED_MESSAGE)
            if cancel.is_set() and not ignore_cancel:
                answer = self._ask_cancel(client, record)
                if answer == 'cancelled':
                    self._update(store, project_id, record_id, state='cancelled',
                                 error='취소했어요. 아직 대기 중이던 요청이라 실행되지 않았어요.')
                    raise RuntimeError('영상 생성을 취소했습니다.')
                if answer == 'completed':
                    ignore_cancel = True
                else:
                    message = ACCEPTED_CANCEL_MESSAGE if answer == 'requested' else UNCLEAR_CANCEL_MESSAGE
                    self._update(store, project_id, record_id, state='uncertain', error=message)
                    raise RuntimeError(message)
            try:
                state = client.status(record['statusUrl'])
                transient = 0
            except FalError as exc:
                if exc.code == 'fal_not_found':
                    self._update(store, project_id, record_id, state='lost', error=str(exc), errorCode=exc.code)
                    raise
                if not exc.uncertain and exc.code not in ('fal_rate',):
                    raise
                transient += 1
                if transient > MAX_TRANSIENT:
                    raise RuntimeError('fal.ai 상태를 계속 확인하지 못했어요. 결과 가져오기로 다시 확인할 수 있어요.') from None
                self._pause(cancel, ignore_cancel)
                continue
            if state['status'] == 'COMPLETED':
                if state.get('error') or state.get('errorType'):
                    kind = str(state.get('errorType') or '')
                    message, code = ('안전 필터에서 차단됐어요. 장면 설명을 바꿔 다시 만들어 주세요.', 'fal_safety') if 'safety' in kind or 'content' in kind \
                        else ('fal.ai가 영상 생성을 끝내지 못했어요. 과금 여부는 fal.ai 대시보드에서 확인해 주세요.', 'fal_generation')
                    self._update(store, project_id, record_id, state='failed', error=message, errorCode=code)
                    raise FalError(message, code=code)
                try:
                    body = client.result(record['responseUrl'])
                except FalError as exc:
                    self._after_completion(store, project_id, record_id, exc)
                    raise
                video_url = (body.get('video') or {}).get('url') if isinstance(body.get('video'), dict) else None
                if not isinstance(video_url, str):
                    self._update(store, project_id, record_id, state='failed', error='결과 영상 주소를 받지 못했어요.', errorCode='fal_response')
                    raise FalError('결과 영상 주소를 받지 못했어요.', code='fal_response')
                progress(.85, '결과 영상을 프로젝트로 내려받는 중')
                try:
                    asset = self._import(store, media, project_id, record_id, client, video_url)
                except (FalError, Invalid, OSError) as exc:
                    self._after_completion(store, project_id, record_id, exc)
                    raise
                self._update(store, project_id, record_id, state='completed', assetId=asset['id'], completedAt=now(), error=None, errorCode=None)
                progress(1, 'AI 생성 영상을 저장했어요')
                return {'assetId': asset['id'], 'generationId': record_id}
            next_state = 'queued' if state['status'] == 'IN_QUEUE' else 'running'
            position = state.get('queuePosition')
            if next_state != last_state or position != record.get('queuePosition'):
                record = self._update(store, project_id, record_id, state=next_state, queuePosition=position)
                last_state = next_state
            message = f'대기 {position}번째' if next_state == 'queued' and position is not None else '영상을 만드는 중'
            progress(.3 if next_state == 'queued' else .6, message)
            if time.monotonic() > deadline:
                raise RuntimeError('아직 완료되지 않았어요. 결과 가져오기로 다시 확인할 수 있어요.')
            self._pause(cancel, ignore_cancel)

    def _after_completion(self, store, project_id, record_id, exc):
        """fal finished the (billed) video but AION could not take it home: the record must not stay 'running',
        which blocks the scene and cannot be dismissed."""
        if getattr(exc, 'code', None) == 'fal_not_found':
            self._update(store, project_id, record_id, state='lost', error=str(exc), errorCode=exc.code)
            return
        self._update(store, project_id, record_id, state='uncertain', errorCode=getattr(exc, 'code', None) or 'fal_collect',
                     error=f'{exc} fal.ai에서는 완료됐어요. 결과 가져오기로 다시 받거나, 대시보드에서 확인한 뒤 목록에서 지울 수 있어요.')

    def _import(self, store, media, project_id, record_id, client, url):
        record = self.record(store, project_id, record_id)
        work = store.project_dir(project_id) / 'work' / uid()
        work.mkdir(parents=True, exist_ok=True)
        try:
            target = work / f'ai-video-{record_id}.mp4'
            client.download(url, target)
            try:
                info = media.probe(target)
            except (RuntimeError, ValueError, OSError):
                info = {}
            if not info.get('width') or not info.get('height'):
                raise FalError('받은 영상을 확인하지 못했어요. 결과 가져오기로 다시 시도할 수 있어요.', code='fal_media')
            meta = {'source': 'ai-video', 'provider': 'fal', 'endpoint': record['endpoint'], 'prompt': record['prompt'],
                    'requestId': record['requestId'], 'estimatedUsd': record['estimatedUsd'], 'boardId': record.get('boardId'),
                    'generatedAt': now(), 'durationSec': record['durationSec'], 'resolution': record.get('resolution')}
            asset, _ = store.import_asset(project_id, target, meta)
        finally:
            # A failed or partial download (up to 512 MB) must not pile up: each retry makes a new folder.
            shutil.rmtree(work, ignore_errors=True)
        safe = {k: info[k] for k in ('duration', 'width', 'height', 'audioStreams', 'frameRate', 'videoCodec') if k in info}
        store.mutate(project_id, lambda p: next(a for a in p['assets'] if a['id'] == asset['id']).update(safe))
        return asset


def copy_record(record):
    return json.loads(json.dumps(record, ensure_ascii=False))
