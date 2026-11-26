import datetime as dt
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
from studio import fal
from studio.fal import FalError, FalVideoService, clean_request, estimate_usd, image_data_uri, usd_per_second
from studio.jobs import CancelSignal
from studio.store import DEFAULT_SCENE, ProjectStore, Invalid, uid

KEY = 'key_0123456789abcdefghijklmnop9876'
SUBMIT_BODY = {
    'request_id': 'req-1',
    'status_url': 'https://queue.fal.run/minimax/h3-max-turbo/requests/req-1/status',
    'response_url': 'https://queue.fal.run/minimax/h3-max-turbo/requests/req-1',
    'cancel_url': 'https://queue.fal.run/minimax/h3-max-turbo/requests/req-1/cancel',
    'queue_position': 0,
}
TODAY = dt.date(2026, 10, 30)


def jpeg_bytes(width=640, height=360):
    buffer = io.BytesIO()
    Image.new('RGB', (width, height), (30, 90, 160)).save(buffer, 'PNG')
    return buffer.getvalue()


class FakeFal:
    """Transport double. Records every call; never touches the network."""

    def __init__(self):
        self.calls = []
        self.submits = []
        self.statuses = []
        self.result = {'video': {'url': 'https://v3.fal.media/files/out.mp4'}}
        self.cancel_response = (200, {'status': 'OK'})
        self.before_status = None

    def __call__(self, method, url, headers, data):
        self.calls.append((method, url, headers.get('Authorization')))
        if method == 'POST':
            item = self.submits.pop(0) if self.submits else (200, json.dumps(SUBMIT_BODY).encode())
            if isinstance(item, Exception):
                raise item
            code, body = item
            return code, body if isinstance(body, bytes) else json.dumps(body).encode()
        if method == 'PUT':
            item = self.cancel_response
            if isinstance(item, Exception):
                raise item
            code, body = item
            return code, json.dumps(body).encode()
        if url.endswith('/status'):
            if self.before_status:
                self.before_status(url)
            item = self.statuses.pop(0) if self.statuses else {'status': 'COMPLETED'}
            if isinstance(item, tuple):
                return item
            return 200, json.dumps(item).encode()
        if isinstance(self.result, tuple):
            return self.result
        return 200, json.dumps(self.result).encode()

    def methods(self):
        return [c[0] for c in self.calls]


class FalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = ProjectStore(self.root / 'data')
        self.fake = FakeFal()
        self.downloads = []
        self.media = type('M', (), {})()
        self.media.probe = lambda path: {'width': 1280, 'height': 720, 'duration': 5.0, 'audioStreams': [], 'videoCodec': 'h264', 'frameRate': 30}
        self.patches = [patch('studio.secret_store.protect', side_effect=lambda b, *a: b),
                        patch('studio.secret_store.unprotect', side_effect=lambda b: b)]
        for p in self.patches:
            p.start()
        self.service = self.make_service()
        self.project = self.store.create('AI 영상 테스트', 'script')
        self.pid = self.project['id']
        self.image_path = self.root / 'board.png'
        self.image_path.write_bytes(jpeg_bytes())
        asset, _ = self.store.import_asset(self.pid, self.image_path)
        self.image_id = asset['id']
        self.scene_id = uid()
        scene = {**DEFAULT_SCENE, 'id': self.scene_id, 'title': '장면 1', 'imageAssetId': self.image_id,
                 'storyboards': [{'id': 'b1', 'assetId': self.image_id, 'prompt': 'p', 'provider': 'codex', 'createdAt': 'x'}]}
        self.store.mutate(self.pid, lambda p: p.update(scenes=[scene]))
        self.service.keys.save(KEY)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def make_service(self):
        return FalVideoService(self.root / 'app-data', transport=self.fake,
                               download=lambda url, dest: (self.downloads.append(url), Path(dest).write_bytes(b'mp4-bytes')),
                               poll_seconds=0, deadline_seconds=60)

    def request(self, **overrides):
        base = {'model': 'fast', 'resolution': '768P', 'durationSec': 5, 'prompt': '문을 열고 들어가는 장면',
                'estimatedUsd': 0.13, 'sceneId': self.scene_id, 'imageAssetId': self.image_id, 'requestKey': uid()}
        return {**base, **overrides}

    def prepare(self, **overrides):
        return self.service.prepare(self.store, self.pid, self.request(**overrides), today=TODAY)

    # ---- pricing and validation -------------------------------------------------------

    def test_price_depends_on_resolution_and_promo_date(self):
        self.assertAlmostEqual(usd_per_second('fast', '768P', TODAY), 0.026)
        self.assertAlmostEqual(usd_per_second('fast', '480P', TODAY), 0.01625)
        self.assertAlmostEqual(estimate_usd('fast', '768P', 5, TODAY), 0.13)
        after = dt.date(2026, 11, 1)
        self.assertAlmostEqual(usd_per_second('fast', '768P', after), 0.04)
        self.assertAlmostEqual(estimate_usd('quality', '1080P', 10, after), 1.6)
        self.assertAlmostEqual(estimate_usd('audio', None, 5, after), 0.7)

    def test_request_validation_rejects_unknown_model_duration_and_long_prompt(self):
        with self.assertRaises(Invalid):
            clean_request(self.request(model='text-to-video'))
        with self.assertRaises(Invalid):
            clean_request(self.request(durationSec=7))
        with self.assertRaises(Invalid):
            clean_request(self.request(prompt='x' * 2001))
        with self.assertRaises(Invalid):
            clean_request(self.request(resolution='4K'))

    def test_client_estimate_mismatch_is_rejected_before_any_record_exists(self):
        with self.assertRaisesRegex(Invalid, '금액이 바뀌었어요'):
            self.prepare(estimatedUsd=0.08)
        self.assertEqual(self.store.get(self.pid).get('aiVideoGenerations', []), [])

    def test_prepare_needs_a_connected_key_and_no_network(self):
        self.service.keys.delete()
        with self.assertRaises(FalError) as caught:
            self.prepare()
        self.assertEqual(caught.exception.code, 'fal_not_connected')
        self.assertEqual(self.fake.calls, [])

    def test_key_is_masked_in_status_and_must_be_clean(self):
        status = self.service.status(TODAY)
        self.assertTrue(status['connected'])
        self.assertEqual(status['last4'], KEY[-4:])
        self.assertNotIn(KEY, json.dumps(status))
        with self.assertRaises(Invalid):
            self.service.keys.save('short key')
        with self.assertRaises(Invalid):
            self.service.keys.save('key with spaces 0123456789012345')

    # ---- image conversion -------------------------------------------------------------

    def test_images_become_bounded_jpeg_data_uris(self):
        uri = image_data_uri(self.image_path, 'minimax')
        self.assertTrue(uri.startswith('data:image/jpeg;base64,'))
        big = self.root / 'big.png'
        big.write_bytes(jpeg_bytes(3000, 2000))
        decoded = Image.open(io.BytesIO(__import__('base64').b64decode(image_data_uri(big, 'minimax').split(',', 1)[1])))
        self.assertLessEqual(max(decoded.size), 1536)

    def test_kling_rejects_small_and_extreme_aspect_images_before_submit(self):
        small = self.root / 'small.png'
        small.write_bytes(jpeg_bytes(200, 200))
        with self.assertRaisesRegex(FalError, '300px'):
            image_data_uri(small, 'kling')
        wide = self.root / 'wide.png'
        wide.write_bytes(jpeg_bytes(3000, 400))
        with self.assertRaisesRegex(FalError, '0.4~2.5'):
            image_data_uri(wide, 'kling')

    # ---- full flow -------------------------------------------------------------------

    def test_submit_persists_request_before_first_poll_then_downloads_into_assets(self):
        record = self.prepare()
        seen_at_first_poll = []

        def check(url):
            stored = next(r for r in self.store.get(self.pid)['aiVideoGenerations'] if r['id'] == record['id'])
            seen_at_first_poll.append(stored['requestId'])

        self.fake.before_status = check
        self.fake.statuses = [{'status': 'IN_QUEUE', 'queue_position': 3}, {'status': 'IN_PROGRESS'}, {'status': 'COMPLETED'}]
        result = self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertEqual(self.fake.methods().count('POST'), 1)
        self.assertEqual(seen_at_first_poll[0], 'req-1')
        final = next(r for r in self.store.get(self.pid)['aiVideoGenerations'] if r['id'] == record['id'])
        self.assertEqual(final['state'], 'completed')
        asset = next(a for a in self.store.get(self.pid)['assets'] if a['id'] == result['assetId'])
        self.assertEqual(asset['source'], 'ai-video')
        self.assertEqual(asset['provider'], 'fal')
        self.assertEqual(asset['requestId'], 'req-1')
        self.assertEqual(asset['kind'], 'video')
        self.assertEqual(self.downloads, ['https://v3.fal.media/files/out.mp4'])
        self.assertEqual(asset['width'], 1280)

    def test_key_is_sent_only_to_queue_host_and_never_to_media_downloads(self):
        record = self.prepare()
        self.fake.statuses = [{'status': 'COMPLETED'}]
        self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        for method, url, auth in self.fake.calls:
            self.assertTrue(url.startswith('https://queue.fal.run/'))
        self.assertTrue(all(auth == 'Key ' + KEY for _, _, auth in self.fake.calls))
        self.assertFalse(any('fal.media' in url and auth for _, url, auth in self.fake.calls))

    def test_restart_resumes_with_saved_ids_and_never_resubmits(self):
        record = self.prepare()
        self.fake.statuses = [{'status': 'IN_PROGRESS'}, {'status': 'COMPLETED'}]
        # Simulate a crash right after the submit was persisted: a fresh service instance resumes.
        def crash(url):
            raise KeyboardInterrupt()
        self.fake.before_status = crash
        with self.assertRaises(KeyboardInterrupt):
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertEqual(self.fake.methods().count('POST'), 1)
        self.fake.before_status = None
        self.fake.calls.clear()
        restarted = self.make_service()
        restarted.resume(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertNotIn('POST', self.fake.methods())
        self.assertEqual(self.store.get(self.pid)['aiVideoGenerations'][0]['state'], 'completed')

    def test_uncertain_submit_blocks_automatic_resubmission(self):
        record = self.prepare()
        self.fake.submits = [urllib_error()]
        with self.assertRaises(FalError):
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        stored = self.store.get(self.pid)['aiVideoGenerations'][0]
        self.assertEqual(stored['state'], 'uncertain')
        self.assertIn('자동으로 다시 보내지 않았어요', stored['error'])
        with self.assertRaises(Invalid):
            self.service.resume(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertEqual(self.fake.methods().count('POST'), 1)

    def test_a_garbled_submit_answer_is_uncertain_not_a_crash(self):
        # http.client errors such as IncompleteRead are not OSError: they escaped and left the paid request 'preparing'.
        import http.client
        record = self.prepare()
        self.fake.submits = [http.client.IncompleteRead(b'{"request_id"')]
        with self.assertRaises(FalError) as caught:
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertTrue(caught.exception.uncertain)
        self.assertEqual(self.store.get(self.pid)['aiVideoGenerations'][0]['state'], 'uncertain')

    def generate(self, record, service=None):
        (service or self.service).run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())

    def stored(self):
        return self.store.get(self.pid)['aiVideoGenerations'][0]

    def test_5xx_on_submit_is_uncertain_and_blocks_a_second_paid_request(self):
        record = self.prepare(requestKey='key-5xx-0001')
        self.fake.submits = [(502, {'detail': 'bad gateway'})]
        with self.assertRaises(FalError) as caught:
            self.generate(record)
        self.assertTrue(caught.exception.uncertain)
        self.assertEqual(self.stored()['state'], 'uncertain')
        with self.assertRaises(Invalid):
            self.prepare(requestKey='key-5xx-0002')
        self.assertEqual(self.fake.methods().count('POST'), 1)

    def test_unreadable_or_incomplete_submit_answers_are_uncertain(self):
        for answer in ((200, b'not json'), (200, {'status_url': 'https://queue.fal.run/x/requests/r/status'})):
            with self.subTest(answer=answer):
                self.store.mutate(self.pid, lambda p: p.update(aiVideoGenerations=[]))
                record = self.prepare()
                self.fake.submits = [answer]
                with self.assertRaises(FalError) as caught:
                    self.generate(record)
                self.assertTrue(caught.exception.uncertain)
                self.assertEqual(self.stored()['state'], 'uncertain')

    def test_a_record_already_sent_is_never_sent_again(self):
        record = self.prepare()
        self.generate(record)
        with self.assertRaises(Invalid):
            self.generate(record)
        self.assertEqual(self.fake.methods().count('POST'), 1)

    def test_status_404_marks_the_record_lost(self):
        record = self.prepare()
        self.fake.statuses = [(404, b'{}')]
        with self.assertRaises(FalError):
            self.generate(record)
        self.assertEqual(self.stored()['state'], 'lost')

    def test_too_many_transient_status_errors_stop_but_stay_collectable(self):
        record = self.prepare()
        self.fake.statuses = [(503, b'{}')] * (fal.MAX_TRANSIENT + 1)
        with self.assertRaises(RuntimeError):
            self.generate(record)
        self.assertIn(self.stored()['state'], fal.RESUMABLE)
        self.assertEqual(self.fake.methods().count('POST'), 1)

    def test_a_failed_result_after_completion_is_uncertain_not_running_forever(self):
        # Adversarial review: the record stayed 'running' (blocking, not dismissible) and the scene was locked for good.
        record = self.prepare()
        self.fake.result = (500, b'{}')
        with self.assertRaises(FalError):
            self.generate(record)
        stored = self.stored()
        self.assertEqual((stored['state'], stored['requestId']), ('uncertain', SUBMIT_BODY['request_id']))
        self.assertTrue(fal.counts_toward_spend(stored))
        self.fake.result = {'video': {'url': 'https://v3.fal.media/files/out.mp4'}}
        self.service.resume(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertEqual(self.stored()['state'], 'completed')
        self.assertEqual(self.fake.methods().count('POST'), 1)

    def test_a_result_fal_no_longer_has_is_lost_and_dismissible(self):
        record = self.prepare()
        self.fake.result = (404, b'{}')
        with self.assertRaises(FalError):
            self.generate(record)
        self.assertEqual(self.stored()['state'], 'lost')
        self.service.dismiss(self.store, self.pid, record['id'], confirmed=True)
        self.assertEqual(self.store.get(self.pid)['aiVideoLedger'][0]['requestId'], SUBMIT_BODY['request_id'])

    def test_a_failed_download_leaves_no_partial_file_and_stays_collectable(self):
        def broken(url, dest):
            Path(dest).write_bytes(b'partial')
            raise FalError('x', code='fal_download', uncertain=True)
        service = FalVideoService(self.root / 'app-data', transport=self.fake, download=broken, poll_seconds=0, deadline_seconds=60)
        record = self.prepare()
        with self.assertRaises(FalError):
            self.generate(record, service)
        self.assertIn(self.stored()['state'], fal.RESUMABLE)
        self.assertEqual(list((self.store.project_dir(self.pid) / 'work').rglob('*.mp4')), [])
        self.service.resume(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertEqual(self.stored()['state'], 'completed')
        self.assertEqual(self.fake.methods().count('POST'), 1)

    def test_a_request_being_sent_when_the_app_closed_becomes_uncertain(self):
        record = self.prepare()
        self.service.recover_interrupted(self.store, self.pid, record['id'])
        self.assertEqual(self.stored()['state'], 'preparing')  # never sent: nothing to settle
        self.service._update(self.store, self.pid, record['id'], submittingAt='2026-11-26T00:00:00Z')
        self.assertTrue(fal.counts_toward_spend(self.stored()))
        self.service.recover_interrupted(self.store, self.pid, record['id'])
        stored = self.stored()
        self.assertEqual((stored['state'], stored['errorCode']), ('uncertain', 'fal_interrupted'))

    def test_accepted_or_completed_records_are_never_dismissed(self):
        record = self.prepare()
        for state in ('submitted', 'queued', 'running', 'completed'):
            with self.subTest(state):
                self.store.mutate(self.pid, lambda p, s=state: p['aiVideoGenerations'][0].update(state=s, requestId='req-1'))
                with self.assertRaisesRegex(Invalid, '진행 중이거나 완료된'):
                    self.service.dismiss(self.store, self.pid, record['id'], confirmed=True)

    def test_http_rejection_is_definite_failure_with_korean_code(self):
        record = self.prepare()
        self.fake.submits = [(401, {'detail': 'bad key'})]
        with self.assertRaises(FalError) as caught:
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertEqual(caught.exception.code, 'fal_auth')
        stored = self.store.get(self.pid)['aiVideoGenerations'][0]
        self.assertEqual(stored['state'], 'failed')
        self.assertNotIn(KEY, json.dumps(stored, ensure_ascii=False))

    def test_cancel_during_polling_calls_remote_cancel_and_marks_billing_warning(self):
        record = self.prepare()
        cancel = threading.Event()
        self.fake.statuses = [{'status': 'IN_QUEUE', 'queue_position': 1}]
        self.fake.before_status = lambda url: cancel.set()
        with self.assertRaises(RuntimeError):
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, cancel)
        self.assertIn('PUT', self.fake.methods())
        stored = self.store.get(self.pid)['aiVideoGenerations'][0]
        self.assertEqual(stored['state'], 'cancelled')
        self.assertIn('실행되지 않았어요', stored['error'])

    def test_cancel_before_submit_never_posts(self):
        record = self.prepare()
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(RuntimeError):
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, cancel)
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.store.get(self.pid)['aiVideoGenerations'][0]['state'], 'cancelled')

    def test_safety_block_is_reported_in_korean_without_billing_claim(self):
        record = self.prepare()
        self.fake.statuses = [{'status': 'COMPLETED', 'error': 'blocked', 'error_type': 'content_policy_violation'}]
        with self.assertRaises(FalError):
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        stored = self.store.get(self.pid)['aiVideoGenerations'][0]
        self.assertEqual(stored['errorCode'], 'fal_safety')
        self.assertIn('안전 필터', stored['error'])

    def test_unexpected_queue_host_in_submit_response_is_rejected(self):
        record = self.prepare()
        evil = dict(SUBMIT_BODY, status_url='https://evil.example/requests/req-1/status')
        self.fake.submits = [(200, evil)]
        with self.assertRaises(FalError) as caught:
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertEqual(caught.exception.code, 'fal_host')
        self.assertFalse(any('evil.example' in url for _, url, _ in self.fake.calls))

    def test_download_host_allowlist(self):
        self.assertTrue(fal._media_url_ok('https://v3.fal.media/files/a.mp4'))
        self.assertTrue(fal._media_url_ok('https://storage.googleapis.com/falserverless/example/out.mp4'))
        self.assertFalse(fal._media_url_ok('https://storage.googleapis.com/other/out.mp4'))
        self.assertFalse(fal._media_url_ok('http://v3.fal.media/files/a.mp4'))
        self.assertFalse(fal._media_url_ok('https://fal.media.evil.example/a.mp4'))

    def test_cancel_record_without_job_is_a_remote_cancel_not_a_resubmit(self):
        record = self.prepare()
        self.fake.submits = [(200, SUBMIT_BODY)]
        self.store.mutate(self.pid, lambda p: p['aiVideoGenerations'][0].update(
            state='submitted', requestId='req-1', statusUrl=SUBMIT_BODY['status_url'],
            responseUrl=SUBMIT_BODY['response_url'], cancelUrl=SUBMIT_BODY['cancel_url']))
        cancelled = self.service.cancel_record(self.store, self.pid, record['id'])
        self.assertEqual(cancelled['state'], 'cancelled')
        self.assertEqual(self.fake.methods(), ['PUT'])

    def test_a_preparing_record_needs_the_dashboard_check_before_dismissal(self):
        # The guard for accepted or completed records is in test_accepted_or_completed_records_are_never_dismissed.
        record = self.prepare()
        with self.assertRaises(Invalid):
            self.service.dismiss(self.store, self.pid, record['id'])
        self.store.mutate(self.pid, lambda p: p['aiVideoGenerations'][0].update(state='failed'))
        self.service.dismiss(self.store, self.pid, record['id'])
        self.assertEqual(self.store.get(self.pid)['aiVideoGenerations'], [])

    def test_key_check_is_a_status_probe_that_never_posts(self):
        probes = []

        def transport(method, url, headers, data):
            probes.append((method, url))
            return 404, b'{}'

        client = fal.FalClient(KEY, transport)
        self.assertEqual(client.check_key(fal.MODELS['fast']['endpoint']), 'accepted')
        self.assertEqual(probes[0][0], 'GET')
        self.assertIn('/minimax/h3-max-turbo/requests/', probes[0][1])
        self.assertEqual(fal.FalClient(KEY, lambda m, u, h, d: (401, b'{}')).check_key(fal.MODELS['fast']['endpoint']), 'rejected')

    # ---- stage 1: money safety (review C-01, C-02, C-03, C-05, C-06, C-08, C-09) -------------

    def test_app_shutdown_keeps_the_remote_request_and_never_cancels(self):
        record = self.prepare()
        cancel = CancelSignal()

        def shut_down_app(url):
            cancel.closing = True
            cancel.set()

        self.fake.before_status = shut_down_app
        self.fake.statuses = [{'status': 'IN_QUEUE', 'queue_position': 2}]
        with self.assertRaisesRegex(RuntimeError, '다음 실행'):
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, cancel)
        self.assertNotIn('PUT', self.fake.methods())
        stored = self.store.get(self.pid)['aiVideoGenerations'][0]
        self.assertEqual(stored['state'], 'queued')
        self.assertEqual(stored['requestId'], 'req-1')
        self.fake.before_status = None
        self.fake.calls.clear()
        self.fake.statuses = [{'status': 'COMPLETED'}]
        self.make_service().resume(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertNotIn('POST', self.fake.methods())
        self.assertNotIn('PUT', self.fake.methods())
        self.assertEqual(self.store.get(self.pid)['aiVideoGenerations'][0]['state'], 'completed')

    def test_cancel_answered_already_completed_collects_the_paid_result(self):
        record = self.prepare()
        cancel = threading.Event()
        pokes = []

        def cancel_on_first_poll(url):
            pokes.append(url)
            if len(pokes) == 1:
                cancel.set()

        self.fake.before_status = cancel_on_first_poll
        self.fake.cancel_response = (400, {'status': 'ALREADY_COMPLETED'})
        self.fake.statuses = [{'status': 'IN_QUEUE', 'queue_position': 1}, {'status': 'COMPLETED'}]
        self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, cancel)
        self.assertIn('PUT', self.fake.methods())
        stored = self.store.get(self.pid)['aiVideoGenerations'][0]
        self.assertEqual(stored['state'], 'completed')
        self.assertEqual(self.downloads, ['https://v3.fal.media/files/out.mp4'])

    def test_cancel_answered_in_progress_is_uncertain_not_cancelled_and_stays_resumable(self):
        record = self.prepare()
        cancel = threading.Event()
        self.fake.before_status = lambda url: cancel.set()
        self.fake.statuses = [{'status': 'IN_PROGRESS'}]
        self.fake.cancel_response = (202, {'status': 'CANCELLATION_REQUESTED'})
        with self.assertRaises(RuntimeError):
            self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, cancel)
        stored = self.store.get(self.pid)['aiVideoGenerations'][0]
        self.assertEqual(stored['state'], 'uncertain')
        self.assertEqual(stored['requestId'], 'req-1')
        self.assertIn('취소 신호', stored['error'])
        self.fake.before_status = None
        self.fake.calls.clear()
        self.fake.statuses = [{'status': 'COMPLETED'}]
        self.service.resume(self.store, self.media, self.pid, record['id'], lambda f, m: None, threading.Event())
        self.assertNotIn('POST', self.fake.methods())
        self.assertEqual(self.store.get(self.pid)['aiVideoGenerations'][0]['state'], 'completed')

    def test_unclear_cancel_answers_stay_uncertain_never_cancelled(self):
        cases = [('network', urllib_error()), ('not_found', (404, {'status': 'NOT_FOUND'})), ('server', (503, {'detail': 'x'}))]
        for label, answer in cases:
            with self.subTest(label):
                self.store.mutate(self.pid, lambda p: p.update(aiVideoGenerations=[]))
                self.fake.calls.clear()
                record = self.prepare()
                cancel = threading.Event()
                self.fake.before_status = lambda url, event=cancel: event.set()
                self.fake.statuses = [{'status': 'IN_QUEUE', 'queue_position': 1}]
                self.fake.cancel_response = answer
                with self.assertRaises(RuntimeError):
                    self.service.run_generation(self.store, self.media, self.pid, record['id'], lambda f, m: None, cancel)
                stored = self.store.get(self.pid)['aiVideoGenerations'][0]
                self.assertEqual(stored['state'], 'uncertain')
                self.assertIn('대시보드', stored['error'])
                self.assertEqual(stored['requestId'], 'req-1')

    def test_cancel_record_after_restart_reports_the_real_outcome(self):
        record = self.prepare()
        self.store.mutate(self.pid, lambda p: p['aiVideoGenerations'][0].update(
            state='running', requestId='req-1', statusUrl=SUBMIT_BODY['status_url'],
            responseUrl=SUBMIT_BODY['response_url'], cancelUrl=SUBMIT_BODY['cancel_url']))
        self.fake.cancel_response = (202, {'status': 'CANCELLATION_REQUESTED'})
        self.assertEqual(self.service.cancel_record(self.store, self.pid, record['id'])['state'], 'uncertain')
        self.store.mutate(self.pid, lambda p: p['aiVideoGenerations'][0].update(state='running'))
        self.fake.cancel_response = (400, {'status': 'ALREADY_COMPLETED'})
        after = self.service.cancel_record(self.store, self.pid, record['id'])
        self.assertEqual(after['state'], 'submitted')
        self.assertIn('결과 가져오기', after['error'])

    def test_same_request_key_returns_the_existing_record_without_a_second_post(self):
        first = self.prepare(requestKey='key-aaaaaaaa')
        again = self.prepare(requestKey='key-aaaaaaaa')
        self.assertEqual(first['id'], again['id'])
        self.assertEqual(len(self.store.get(self.pid)['aiVideoGenerations']), 1)

    def test_a_pending_or_uncertain_request_blocks_another_request_for_the_scene(self):
        self.prepare(requestKey='key-aaaaaaaa')
        with self.assertRaisesRegex(Invalid, '확인되지 않은'):
            self.prepare(requestKey='key-bbbbbbbb')
        self.store.mutate(self.pid, lambda p: p['aiVideoGenerations'][0].update(state='uncertain'))
        with self.assertRaisesRegex(Invalid, '확인되지 않은'):
            self.prepare(requestKey='key-cccccccc')
        self.store.mutate(self.pid, lambda p: p['aiVideoGenerations'][0].update(state='failed'))
        self.prepare(requestKey='key-dddddddd')

    def test_uncertain_record_needs_dashboard_confirmation_and_keeps_its_spend(self):
        record = self.prepare()
        self.store.mutate(self.pid, lambda p: p['aiVideoGenerations'][0].update(state='uncertain', requestId='req-1'))
        with self.assertRaisesRegex(Invalid, '대시보드'):
            self.service.dismiss(self.store, self.pid, record['id'])
        self.service.dismiss(self.store, self.pid, record['id'], confirmed=True)
        project = self.store.get(self.pid)
        self.assertEqual(project['aiVideoGenerations'], [])
        self.assertEqual(len(project['aiVideoLedger']), 1)
        self.assertAlmostEqual(project['aiVideoLedger'][0]['estimatedUsd'], 0.13)

    def test_preparing_record_can_be_cleared_only_after_the_dashboard_check(self):
        record = self.prepare()
        with self.assertRaisesRegex(Invalid, '대시보드'):
            self.service.dismiss(self.store, self.pid, record['id'])
        self.service.dismiss(self.store, self.pid, record['id'], confirmed=True)
        self.assertEqual(self.store.get(self.pid)['aiVideoGenerations'], [])

    def test_key_check_403_is_reported_apart_from_a_rejected_key(self):
        self.assertEqual(fal.FalClient(KEY, lambda m, u, h, d: (403, b'{}')).check_key(fal.MODELS['fast']['endpoint']), 'forbidden')
        self.assertEqual(fal.FalClient(KEY, lambda m, u, h, d: (401, b'{}')).check_key(fal.MODELS['fast']['endpoint']), 'rejected')


def urllib_error():
    import urllib.error
    return urllib.error.URLError('timed out')


class DownloadTest(unittest.TestCase):
    def test_a_download_cut_short_is_refused_not_accepted(self):
        # A connection closed early reads as a silent end of file; a truncated paid clip was marked completed.
        import http.server
        class Short(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', '100')
                self.end_headers()
                self.wfile.write(b'x' * 10)

            def log_message(self, *args):
                pass
        server = http.server.HTTPServer(('127.0.0.1', 0), Short)
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FalError) as caught:
                fal._download(f'http://127.0.0.1:{server.server_port}/clip.mp4', Path(folder) / 'clip.mp4', timeout=5)
        thread.join(5)
        server.server_close()
        self.assertTrue(caught.exception.uncertain)
        self.assertIn('끝까지', str(caught.exception))


class FalTlsTest(unittest.TestCase):
    def test_trusts_the_media_cdn_root_missing_from_this_windows_store(self):
        # fal result files (v3b.fal.media) chain to SSL.com TLS ECC Root CA 2022, which Python's view of the
        # Windows store lacked: every video/TTS download failed with CERTIFICATE_VERIFY_FAILED ('fal_download').
        names = {dict(x[0] for x in c['subject']).get('commonName') for c in fal.SSL_CONTEXT.get_ca_certs()}
        self.assertIn('SSL.com TLS ECC Root CA 2022', names)
        self.assertEqual(fal.SSL_CONTEXT.verify_mode, __import__('ssl').CERT_REQUIRED)
        self.assertTrue(fal.SSL_CONTEXT.check_hostname)


if __name__ == '__main__':
    unittest.main()
