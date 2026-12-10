"""Character lines (everyone but the creator) as fal text-to-speech, one paid request per line. The creator's own
lines join only when asked for (an episode with nothing to record); a take already on a line is never replaced.

The amount is quoted from the published per-character price and must be confirmed as is. Each request is
saved before AION waits for it, so a lost connection is recovered by fetching that same request, never by
submitting (and paying) again.
"""
import math
import shutil
import time
import uuid
from decimal import Decimal

from . import pcvoice
from .episode import refuse_while_drafting
from .fal import FalError
from .spoken import spoken
from .store import Invalid, now
from .voice import voice_lines

MINIMAX = 'fal-ai/minimax/speech-2.8-hd'
ELEVEN = 'elevenlabs/tts/eleven-v4'
# Free and offline: Windows' own Korean voice reads the lines on this PC; fal is never reached.
PC_VOICE = 'pc-voice'
# USD per 1000 characters (fal pricing, checked 2026-11-01).
MODELS = {MINIMAX: {'name': 'MiniMax Speech 2.8 HD', 'usdPer1000': '0.10'},
          ELEVEN: {'name': 'ElevenLabs v4', 'usdPer1000': '0.08'},
          PC_VOICE: {'name': 'PC 목소리 (무료)', 'usdPer1000': '0', 'local': True}}
NO_KOREAN_VOICE = '이 PC에 한국어 목소리가 없어요. Windows 설정의 음성에서 한국어를 더해 주세요.'
DEFAULT_MODEL = MINIMAX
# fal answered for good without usable audio (failed, lost, empty or unreadable result). The request may have
# been billed, so the line is never quoted again by itself: the user releases it to make it again.
FAILED = 'tts_failed'
# Records the user must look at before the line can be made again.
ATTENTION = ('tts_submitting', FAILED)


def estimate(texts, model):
    """Price rounded up to a tenth of a cent, so the quote is never below the bill. The voice is sent the line as
    it is said (spoken.py), so that is what is counted."""
    usd = Decimal(sum(len(spoken(t)) for t in texts)) * Decimal(MODELS[model]['usdPer1000']) / 1000
    return float(Decimal(math.ceil(usd * 1000)) / 1000)


def payload(model, text, voice):
    text = spoken(text)   # '3D' is read '쓰리디'; the captions keep the line as written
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

    def quote(self, project_id, mine=False):
        project = self.studio.store.get(project_id)
        todo = [l for l in voice_lines(project, self.studio.creator_of(project)) if (mine or not l['mine']) and not l['voice']]
        stored = ((project.get('voice') or {}).get('lines')) or {}
        records = stored.values()
        voices = self.studio.settings.get('ttsVoices') or {}
        model = self._model()
        local = bool(MODELS[model].get('local'))
        extra = {}
        if local:  # no key, no voice names: only Windows' Korean voice is needed
            ready = bool(pcvoice.korean_voice())
            extra = {'localReady': ready, 'localProblem': '' if ready else NO_KOREAN_VOICE}
        return {'keys': [l['key'] for l in todo], 'usd': estimate([l['text'] for l in todo], model), 'model': model, 'local': local,
                'modelName': MODELS[model]['name'],
                'missingVoices': [] if local else sorted({l['speaker'] for l in todo if not voices.get(l['speaker'])}),
                'falConnected': bool(self.studio.fal.keys.status().get('connected')),
                # Every paid request still owed a result, including lines rewritten since.
                'pending': sum(1 for r in records if r.get('source') == 'tts_pending'),
                # Sent, but fal's answer was lost: it may have been accepted (and billed).
                'uncertain': sum(1 for r in records if r.get('source') == 'tts_submitting'),
                'failed': sum(1 for r in records if r.get('source') == FAILED),
                # Listed from the stored records, so a line rewritten since can still be released.
                'attention': [{'key': key, 'speaker': r.get('speaker', ''), 'text': r.get('text', ''), 'state': r['source'],
                               'error': r.get('error')} for key, r in stored.items() if r.get('source') in ATTENTION], **extra}

    def start(self, project_id, data):
        refuse_while_drafting(self.studio.jobs, project_id)
        mine = data.get('mine') is True
        quote = self.quote(project_id, mine)
        if quote['local'] and not quote['localReady']:
            raise Invalid(quote['localProblem'])
        if quote['pending']:
            raise Invalid('결과를 기다리는 TTS가 있어요. [결과 가져오기]를 먼저 눌러 주세요.')
        if quote['uncertain']:
            raise Invalid('fal.ai에 접수됐는지 모르는 대사가 있어요. fal.ai 대시보드에서 확인한 뒤 [다시 만들어도 돼요]를 눌러 주세요.')
        if not quote['keys']:
            raise Invalid('TTS로 만들 대사가 없어요.' if mine else 'TTS로 만들 캐릭터 대사가 없어요.')
        if quote['missingVoices']:
            raise Invalid(', '.join(quote['missingVoices']) + ' 목소리를 고급 설정에서 먼저 골라 주세요.')
        if data.get('confirmUsd') != quote['usd']:
            raise Invalid('금액이 바뀌었어요. 새 금액을 확인한 뒤 다시 눌러 주세요.')
        if quote['local']:
            return self._start_local(project_id, quote['keys'])
        keys, model = quote['keys'], quote['model']
        voices = dict(self.studio.settings.get('ttsVoices') or {})

        def run(progress, cancel):
            client = self.client()
            for i, key in enumerate(keys):
                self.studio.check_cancel(cancel)
                current = self.studio.store.get(project_id)
                line = next((l for l in voice_lines(current, self.studio.creator_of(current)) if l['key'] == key), None)
                if not line:
                    continue  # rewritten while waiting; never pay for a line that no longer exists
                progress((i + .2) / len(keys), f'{"대사" if mine else "캐릭터 대사"} {i + 1}/{len(keys)} 만드는 중')
                record = {'source': 'tts_submitting', 'speaker': line['speaker'], 'text': line['text'], 'model': model,
                          'voiceName': voices[line['speaker']], 'usd': estimate([line['text']], model), 'at': now()}
                # Marked before sending: if fal's answer is lost, the line is never quoted (and paid) again by itself.
                self._save(project_id, key, record)
                try:
                    request = client.submit(model, payload(model, line['text'], voices[line['speaker']]))
                except FalError as exc:
                    if exc.uncertain:
                        raise  # stays 'tts_submitting': fal may have accepted (and billed) it
                    # fal refused it, so nothing was queued or billed: the line is simply not made yet.
                    self._drop(project_id, key)
                    raise FalError(submit_message(exc, line['speaker'], voices[line['speaker']], MODELS[model]['name']),
                                   code=exc.code) from None
                self._save(project_id, key, {**record, 'source': 'tts_pending', 'request': request})
                self._finish(project_id, key, client, cancel)
            return {'lines': len(keys)}

        # exclusive: a fetch running beside it could attach the same paid line twice.
        return self.studio.jobs.submit('voice-tts', run, project_id, 'voice', exclusive=True)

    def _start_local(self, project_id, keys):
        """Free lines with the PC voice. A failed line keeps no record (it was not paid), so pressing again makes
        only the lines still without a voice. The fal client is never created."""
        def run(progress, cancel):
            voice = pcvoice.korean_voice()
            for i, key in enumerate(keys):
                self.studio.check_cancel(cancel)
                current = self.studio.store.get(project_id)
                line = next((l for l in voice_lines(current, self.studio.creator_of(current)) if l['key'] == key), None)
                if not line or line['voice']:
                    continue  # rewritten, or given a voice meanwhile
                progress(i / len(keys), f'PC 목소리로 읽는 중 {i + 1}/{len(keys)}')
                work = self.studio.store.project_dir(project_id) / 'tmp' / uuid.uuid4().hex
                work.mkdir(parents=True)
                try:
                    wav = work / 'pc-voice.wav'
                    try:
                        pcvoice.synthesize(spoken(line['text']), wav, voice)
                        self.studio.voice.attach(project_id, key, wav, 'tts', {'model': PC_VOICE, 'voiceName': voice, 'usd': 0})
                    except Invalid:  # made, but unreadable or too short
                        raise pcvoice.PcVoiceError(pcvoice.FAILED) from None
                finally:
                    shutil.rmtree(work, ignore_errors=True)
            return {'lines': len(keys)}

        return self.studio.jobs.submit('voice-tts', run, project_id, 'voice', exclusive=True)

    def _save(self, project_id, key, record):
        self.studio.store.mutate(project_id, lambda p: p.setdefault('voice', {}).setdefault('lines', {}).update({key: record}))

    def _drop(self, project_id, key):
        self.studio.store.mutate(project_id, lambda p: (((p.get('voice') or {}).get('lines')) or {}).pop(key, None))

    def _fail(self, project_id, key, message, code=None):
        """Keep the paid request on record as failed, so the line is never quoted (and paid) again by itself."""
        def apply(project):
            lines = ((project.get('voice') or {}).get('lines')) or {}
            if (lines.get(key) or {}).get('source') == 'tts_pending':
                lines[key] = {**lines[key], 'source': FAILED, 'error': message, 'errorCode': code, 'failedAt': now()}
        self.studio.store.mutate(project_id, apply)
        return FalError(message, code=code)

    def release(self, project_id, data):
        """The user checked fal.ai and chose to make an uncertain or failed line again (it may then be billed twice)."""
        key = data.get('key')

        def drop(project):
            lines = ((project.get('voice') or {}).get('lines')) or {}
            if (lines.get(key) or {}).get('source') not in ATTENTION:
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
            problems = []
            for i, key in enumerate(pending):
                progress((i + .2) / len(pending), f'TTS 결과 {i + 1}/{len(pending)} 가져오는 중')
                try:
                    self._finish(project_id, key, client, cancel)
                except FalError as exc:  # one line's problem must not strand the other paid results
                    problems.append(str(exc))
            if problems:
                raise FalError(f'{len(problems)}줄은 가져오지 못했어요. {problems[0]}')
            return {'lines': len(pending)}

        return self.studio.jobs.submit('voice-tts-fetch', run, project_id, 'voice', exclusive=True)

    def _finish(self, project_id, key, client, cancel):
        """Wait for one submitted line and attach its audio. A definite failure is recorded as failed; anything
        that may still succeed later (network, timeout, a key problem) keeps the line pending for [결과 가져오기]."""
        record = self.studio.store.get(project_id)['voice']['lines'][key]
        request = record['request']
        deadline = time.monotonic() + self.deadline
        try:
            while True:
                self.studio.check_cancel(cancel)
                state = client.status(request['statusUrl'])
                if state.get('status') == 'COMPLETED':
                    if state.get('error') or state.get('errorType'):
                        raise self._fail(project_id, key, 'fal.ai가 이 대사의 TTS를 끝내지 못했어요: '
                                         + str(state.get('error') or state.get('errorType')), 'fal_generation')
                    break
                if state.get('status') not in ('IN_QUEUE', 'IN_PROGRESS'):
                    raise self._fail(project_id, key, 'TTS가 실패했어요: ' + str(state.get('error') or state.get('status')), 'fal_generation')
                if time.monotonic() > deadline:
                    raise FalError('TTS가 오래 걸려요. 잠시 뒤 [결과 가져오기]를 눌러 주세요.', uncertain=True)
                time.sleep(self.poll)
            url = ((client.result(request['responseUrl']) or {}).get('audio') or {}).get('url')
        except FalError as exc:
            if exc.code == 'fal_not_found':  # fal no longer knows this request: it can never be collected
                raise self._fail(project_id, key, str(exc), exc.code) from None
            raise
        if not url:
            raise self._fail(project_id, key, 'TTS 결과에 음성이 없어요.', 'fal_response')
        work = self.studio.store.project_dir(project_id) / 'tmp' / uuid.uuid4().hex
        work.mkdir(parents=True)
        try:
            audio = work / 'tts.mp3'
            client.download(url, audio)
            try:
                self.studio.voice.attach(project_id, key, audio, 'tts', {
                    'model': record['model'], 'voiceName': record['voiceName'], 'requestId': request['requestId'], 'usd': record['usd']},
                    require_line=False)
            except Invalid as exc:  # audio arrived but cannot be used (unreadable, too short)
                raise self._fail(project_id, key, 'TTS 음성을 쓸 수 없어요: ' + str(exc), 'fal_media') from None
        finally:
            shutil.rmtree(work, ignore_errors=True)


def submit_message(exc, speaker, voice, model_name):
    """fal refused a TTS request: say what to fix in TTS terms (the shared 422 text talks about storyboard images)."""
    if exc.code == 'fal_input':
        return (f"{speaker} 목소리 '{voice}'를 {model_name}에서 쓸 수 없거나 대사를 받지 못했어요. "
                '고급 설정에서 이 모델의 목소리 이름을 확인해 주세요. 결제되지 않았어요.')
    return str(exc) + ' 결제되지 않았어요.'
