"""Character lines (everyone but the creator) as fal text-to-speech, one paid request per line.

The amount is quoted from the published per-character price and must be confirmed as is. Each request is
saved before AION waits for it, so a lost connection is recovered by fetching that same request, never by
submitting (and paying) again.
"""
import math
import shutil
import time
import uuid
from decimal import Decimal

from .fal import FalError
from .store import Invalid, now
from .voice import voice_lines

MINIMAX = 'fal-ai/minimax/speech-2.8-hd'
ELEVEN = 'elevenlabs/tts/eleven-v4'
# USD per 1000 characters (fal pricing, checked 2026-11-01).
MODELS = {MINIMAX: {'name': 'MiniMax Speech 2.8 HD', 'usdPer1000': '0.10'},
          ELEVEN: {'name': 'ElevenLabs v4', 'usdPer1000': '0.08'}}
DEFAULT_MODEL = MINIMAX


def estimate(texts, model):
    """Price rounded up to a tenth of a cent, so the quote is never below the bill."""
    usd = Decimal(sum(len(t) for t in texts)) * Decimal(MODELS[model]['usdPer1000']) / 1000
    return float(Decimal(math.ceil(usd * 1000)) / 1000)


def payload(model, text, voice):
    if model == MINIMAX:
        return {'prompt': text, 'voice_setting': {'voice_id': voice}, 'language_boost': 'Korean', 'output_format': 'url'}
    return {'text': text, 'voice': voice, 'language_code': 'ko', 'output_format': 'mp3_44100_128'}


class TtsService:
    def __init__(self, studio, client=None, poll=1.5, deadline=300):
        self.studio = studio
        self.client = client or (lambda: studio.fal.client())
        self.poll, self.deadline = poll, deadline

    def _model(self):
        model = self.studio.settings.get('ttsModel') or DEFAULT_MODEL
        if model not in MODELS:
            raise Invalid('TTS 모델을 고급 설정에서 다시 골라 주세요.')
        return model

    def quote(self, project_id):
        project = self.studio.store.get(project_id)
        todo = [l for l in voice_lines(project) if not l['mine'] and not l['voice']]
        records = (((project.get('voice') or {}).get('lines')) or {}).values()
        voices = self.studio.settings.get('ttsVoices') or {}
        model = self._model()
        return {'keys': [l['key'] for l in todo], 'usd': estimate([l['text'] for l in todo], model), 'model': model,
                'modelName': MODELS[model]['name'], 'missingVoices': sorted({l['speaker'] for l in todo if not voices.get(l['speaker'])}),
                # Every paid request still owed a result, including lines rewritten since.
                'pending': sum(1 for r in records if r.get('source') == 'tts_pending'),
                # Sent, but fal's answer was lost: it may have been accepted (and billed).
                'uncertain': sum(1 for r in records if r.get('source') == 'tts_submitting')}

    def start(self, project_id, data):
        quote = self.quote(project_id)
        if quote['pending']:
            raise Invalid('결과를 기다리는 TTS가 있어요. [결과 가져오기]를 먼저 눌러 주세요.')
        if quote['uncertain']:
            raise Invalid('fal.ai에 접수됐는지 모르는 대사가 있어요. fal.ai 대시보드에서 확인한 뒤 [다시 만들어도 돼요]를 눌러 주세요.')
        if not quote['keys']:
            raise Invalid('TTS로 만들 캐릭터 대사가 없어요.')
        if quote['missingVoices']:
            raise Invalid(', '.join(quote['missingVoices']) + ' 목소리를 고급 설정에서 먼저 골라 주세요.')
        if data.get('confirmUsd') != quote['usd']:
            raise Invalid('금액이 바뀌었어요. 새 금액을 확인한 뒤 다시 눌러 주세요.')
        keys, model = quote['keys'], quote['model']
        voices = dict(self.studio.settings.get('ttsVoices') or {})

        def run(progress, cancel):
            client = self.client()
            for i, key in enumerate(keys):
                self.studio.check_cancel(cancel)
                line = next((l for l in voice_lines(self.studio.store.get(project_id)) if l['key'] == key), None)
                if not line:
                    continue  # rewritten while waiting; never pay for a line that no longer exists
                progress((i + .2) / len(keys), f'캐릭터 대사 {i + 1}/{len(keys)} 만드는 중')
                record = {'source': 'tts_submitting', 'speaker': line['speaker'], 'text': line['text'], 'model': model,
                          'voiceName': voices[line['speaker']], 'usd': estimate([line['text']], model), 'at': now()}
                # Marked before sending: if fal's answer is lost, the line is never quoted (and paid) again by itself.
                self._save(project_id, key, record)
                request = client.submit(model, payload(model, line['text'], voices[line['speaker']]))
                self._save(project_id, key, {**record, 'source': 'tts_pending', 'request': request})
                self._finish(project_id, key, client, cancel)
            return {'lines': len(keys)}

        return self.studio.jobs.submit('voice-tts', run, project_id, 'voice')

    def _save(self, project_id, key, record):
        self.studio.store.mutate(project_id, lambda p: p.setdefault('voice', {}).setdefault('lines', {}).update({key: record}))

    def release(self, project_id, data):
        """The user checked fal.ai and chose to make an uncertain line again (it may then be billed twice)."""
        key = data.get('key')

        def drop(project):
            lines = ((project.get('voice') or {}).get('lines')) or {}
            if (lines.get(key) or {}).get('source') != 'tts_submitting':
                raise Invalid('다시 만들 수 있는 대사가 아니에요.')
            del lines[key]
        return self.studio.store.mutate(project_id, drop)

    def fetch(self, project_id, data):
        """Collect results of requests already submitted, even for rewritten lines; nothing new is sent."""
        records = ((self.studio.store.get(project_id).get('voice') or {}).get('lines')) or {}
        pending = [key for key, record in records.items() if record.get('source') == 'tts_pending']
        if not pending:
            raise Invalid('가져올 TTS 결과가 없어요.')

        def run(progress, cancel):
            client = self.client()
            for i, key in enumerate(pending):
                progress((i + .2) / len(pending), f'TTS 결과 {i + 1}/{len(pending)} 가져오는 중')
                self._finish(project_id, key, client, cancel)
            return {'lines': len(pending)}

        return self.studio.jobs.submit('voice-tts-fetch', run, project_id, 'voice')

    def _finish(self, project_id, key, client, cancel):
        record = self.studio.store.get(project_id)['voice']['lines'][key]
        request = record['request']
        deadline = time.monotonic() + self.deadline
        while True:
            self.studio.check_cancel(cancel)
            state = client.status(request['statusUrl'])
            if state.get('status') == 'COMPLETED':
                break
            if state.get('status') not in ('IN_QUEUE', 'IN_PROGRESS'):
                raise FalError('TTS가 실패했어요: ' + str(state.get('error') or state.get('status')))
            if time.monotonic() > deadline:
                raise FalError('TTS가 오래 걸려요. 잠시 뒤 [결과 가져오기]를 눌러 주세요.', uncertain=True)
            time.sleep(self.poll)
        url = ((client.result(request['responseUrl']) or {}).get('audio') or {}).get('url')
        if not url:
            raise FalError('TTS 결과에 음성이 없어요.')
        work = self.studio.store.project_dir(project_id) / 'tmp' / uuid.uuid4().hex
        work.mkdir(parents=True)
        try:
            audio = work / 'tts.mp3'
            client.download(url, audio)
            self.studio.voice.attach(project_id, key, audio, 'tts', {
                'model': record['model'], 'voiceName': record['voiceName'], 'requestId': request['requestId'], 'usd': record['usd']},
                require_line=False)
        finally:
            shutil.rmtree(work, ignore_errors=True)
