import copy
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from studio import pcvoice
from studio.fal import FalError
from studio.media import MediaEngine
from studio.pcvoice import PcVoiceError
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid
from studio.spoken import spoken
from studio.tts import PC_VOICE, TtsService, estimate, payload
from studio.voice import voice_lines

FFMPEG = Path(shutil.which('ffmpeg') or r'C:\ffmpeg\bin\ffmpeg.exe')
MINIMAX = 'fal-ai/minimax/speech-2.8-hd'
ELEVEN = 'elevenlabs/tts/eleven-v4'


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeYouTube:
    def status(self):
        return {'connected': False}


class FakeFal:
    """fal queue stand-in: submit → status → result → download (writes a real short audio file)."""

    def __init__(self, root, fail_status=0):
        self.root, self.fail_status = root, fail_status
        self.submitted, self.downloads = [], 0

    def submit(self, endpoint, body):
        self.submitted.append((endpoint, body))
        n = len(self.submitted)
        return {'requestId': f'req-{n}', 'statusUrl': f'https://queue.fal.run/x/requests/req-{n}/status',
                'responseUrl': f'https://queue.fal.run/x/requests/req-{n}', 'cancelUrl': f'https://queue.fal.run/x/requests/req-{n}/cancel',
                'queuePosition': 0}

    def status(self, url):
        if self.fail_status:
            self.fail_status -= 1
            raise FalError('fal.ai에 연결하지 못했어요.', code='fal_network', uncertain=True)
        return {'status': 'COMPLETED'}

    def result(self, url):
        return {'audio': {'url': 'https://v3.fal.media/files/tts.mp3'}, 'duration_ms': 1100}

    def download(self, url, destination):
        self.downloads += 1
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=330:sample_rate=44100:duration=1.1',
                        str(destination)], check=True, capture_output=True)


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class TtsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.studio = Studio(root / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.studio.settings.update(ttsModel=MINIMAX, ttsVoices={'Claude': 'Casual_Guy'})
        self.pid = self.studio.new_project('편', 'script')['id']
        script = '[하이작]\n기둥 뒤는 안전하겠죠\n[Claude]\n기둥을 세웠어요\n그런데 기둥이 투명해요'
        self.studio.store.mutate(self.pid, lambda p: p.update(scenes=[{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'script': script, 'cuts': []}]))
        self.fal = FakeFal(root)
        self.service = TtsService(self.studio, client=lambda: self.fal, poll=.01)

    def run_job(self, job):
        for _ in range(500):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def test_estimate_rounds_up_per_model_rate(self):
        self.assertEqual(estimate(['가' * 1000], MINIMAX), .1)
        self.assertEqual(estimate(['가' * 1000], ELEVEN), .08)
        self.assertEqual(estimate(['기둥을 세웠어요'], MINIMAX), .001)
        self.assertEqual(payload(MINIMAX, '안녕', 'Casual_Guy')['language_boost'], 'Korean')
        self.assertEqual(payload(ELEVEN, '안녕', 'Brian')['language_code'], 'ko')

    def test_the_voice_is_sent_the_line_as_it_is_said(self):
        line = '저는 3D 모델링을 못 해요. 그래서 fal.ai에 맡겼어요.'
        said = '저는 쓰리디 모델링을 못 해요. 그래서 팔 에이아이에 맡겼어요.'
        self.assertEqual(spoken(line), said)
        self.assertEqual(payload(ELEVEN, line, 'Brian')['text'], said)
        self.assertEqual(payload(MINIMAX, line, 'Casual_Guy')['prompt'], said)
        self.assertEqual(estimate([line], ELEVEN), estimate([said], ELEVEN))   # the quote counts what is sent
        for written, read in (('HP가 0이에요', '에이치피가 0이에요'), ('NPC와 FPS', '엔피씨와 에프피에스'), ('AI가 UI를 고쳐요', '에이아이가 유아이를 고쳐요'),
                              ('Claude Code와 Unity', '클로드 코드와 유니티'), ('Sword slashes PRO', 'Sword slashes 프로'),
                              ('2D에서 3D로', '투디에서 쓰리디로')):
            self.assertEqual(spoken(written), read)
        for same in ('기둥을 세웠어요', 'WIN! MAX 콤보', 'MY SKY', 'email을 보내요', 'detail', 'MAIN', ''):
            self.assertEqual(spoken(same), same)

    def test_settings_hold_model_and_character_voices(self):
        saved = self.studio.set_settings({'provider': 'codex', 'ttsModel': ELEVEN, 'ttsVoices': {'Claude': 'Brian'}})
        self.assertEqual((saved['ttsModel'], saved['ttsVoices']), (ELEVEN, {'Claude': 'Brian'}))
        for bad in ({'ttsModel': 'fal-ai/unknown'}, {'ttsVoices': 'Brian'}, {'ttsVoices': {'Claude': ''}},
                    {'imageModel': 'fal-ai/unknown'}, {'imageModel': 7}):
            with self.assertRaises(Invalid, msg=bad):
                self.studio.set_settings({'provider': 'codex', **bad})
        self.assertTrue(hasattr(self.studio, 'tts'))

    def test_quote_lists_only_character_lines(self):
        quote = self.service.quote(self.pid)
        self.assertEqual(len(quote['keys']), 2)
        self.assertEqual(quote['usd'], estimate(['기둥을 세웠어요', '그런데 기둥이 투명해요'], MINIMAX))
        self.assertEqual(quote['missingVoices'], [])

    def test_my_lines_join_the_quote_only_when_asked(self):
        # Asked 2026-12-04: an episode with nothing to record. My own lines go to TTS only when I say so.
        self.assertEqual(len(self.service.quote(self.pid)['keys']), 2)
        quote = self.service.quote(self.pid, mine=True)
        self.assertEqual(len(quote['keys']), 3)
        self.assertEqual(quote['usd'], estimate(['기둥 뒤는 안전하겠죠', '기둥을 세웠어요', '그런데 기둥이 투명해요'], MINIMAX))
        self.assertEqual(quote['missingVoices'], ['하이작'])  # my voice is picked like any other speaker's

    def test_my_lines_are_made_with_my_voice_when_asked(self):
        self.studio.settings.update(ttsVoices={'Claude': 'Casual_Guy', '하이작': 'Lively_Girl'})
        usd = self.service.quote(self.pid, mine=True)['usd']
        with self.assertRaises(Invalid):  # a yes to the amount of every line is not a yes to the other speakers alone
            self.service.start(self.pid, {'confirmUsd': usd})
        self.assertEqual(self.fal.submitted, [])
        state = self.run_job(self.service.start(self.pid, {'confirmUsd': usd, 'mine': True}))
        self.assertEqual(state['status'], 'succeeded', state)
        self.assertEqual([(body['prompt'], body['voice_setting']['voice_id']) for _, body in self.fal.submitted],
                         [('기둥 뒤는 안전하겠죠', 'Lively_Girl'), ('기둥을 세웠어요', 'Casual_Guy'), ('그런데 기둥이 투명해요', 'Casual_Guy')])
        mine = [l for l in voice_lines(self.studio.store.get(self.pid)) if l['mine']][0]
        self.assertEqual(mine['voice']['source'], 'tts')
        self.assertEqual(self.service.quote(self.pid, mine=True)['keys'], [])

    def test_a_take_of_mine_is_never_made_again_by_tts(self):
        key = [l for l in voice_lines(self.studio.store.get(self.pid)) if l['mine']][0]['key']
        take = Path(self.temp.name) / 'take.mp3'
        self.fal.download('', take)
        self.studio.voice.attach(self.pid, key, take, 'record')
        quote = self.service.quote(self.pid, mine=True)
        self.assertEqual(len(quote['keys']), 2)
        self.assertNotIn(key, quote['keys'])
        self.assertEqual(quote['missingVoices'], [])  # nothing of mine is left to make, so my voice is not asked for

    def test_nothing_is_paid_while_a_draft_is_on_its_way(self):
        import threading
        gate = threading.Event()
        self.addCleanup(gate.set)
        draft = self.studio.jobs.submit('episode-draft', lambda progress, cancel: gate.wait(5), self.pid, 'episode')
        with self.assertRaises(Invalid) as caught:
            self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']})
        self.assertIn('줄거리를 받는 중', str(caught.exception))
        self.assertEqual(self.fal.submitted, [])
        gate.set()
        self.run_job(draft)

    def test_confirmed_amount_must_match_and_voices_must_exist(self):
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {'confirmUsd': 999})
        self.studio.settings['ttsVoices'] = {}
        with self.assertRaises(Invalid) as caught:
            self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']})
        self.assertIn('Claude', str(caught.exception))
        self.assertEqual(self.fal.submitted, [])

    def test_generates_each_line_once(self):
        state = self.run_job(self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']}))
        self.assertEqual(state['status'], 'succeeded', state)
        self.assertEqual(len(self.fal.submitted), 2)
        endpoint, body = self.fal.submitted[0]
        self.assertEqual((endpoint, body['prompt'], body['voice_setting']['voice_id']), (MINIMAX, '기둥을 세웠어요', 'Casual_Guy'))
        lines = [l for l in voice_lines(self.studio.store.get(self.pid)) if not l['mine']]
        self.assertTrue(all(l['voice']['source'] == 'tts' and l['voice']['assetId'] for l in lines))
        self.assertEqual(lines[0]['voice']['requestId'], 'req-1')
        self.assertEqual(self.service.quote(self.pid)['keys'], [])

    def test_a_second_start_while_one_runs_is_refused(self):
        # Review finding 1 (ruling): the job manager allows one voice-tts job per project at a time.
        import threading
        gate = threading.Event()
        original = self.fal.submit
        def slow(endpoint, body):
            gate.wait(5)
            return original(endpoint, body)
        self.fal.submit = slow
        usd = self.service.quote(self.pid)['usd']
        job = self.service.start(self.pid, {'confirmUsd': usd})
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {'confirmUsd': usd})
        gate.set()
        self.assertEqual(self.run_job(job)['status'], 'succeeded')
        self.assertEqual(len(self.fal.submitted), 2)

    def test_uncertain_submit_is_never_offered_for_payment_again(self):
        # Review finding: fal accepted the request but its answer was lost; the line was quoted again.
        def lost(endpoint, body):
            self.fal.submitted.append((endpoint, body))
            raise FalError('fal.ai에 연결하지 못했어요.', code='fal_network', uncertain=True)
        self.fal.submit = lost
        usd = self.service.quote(self.pid)['usd']
        self.assertEqual(self.run_job(self.service.start(self.pid, {'confirmUsd': usd}))['status'], 'failed')
        quote = self.service.quote(self.pid)
        self.assertEqual((len(quote['keys']), quote['uncertain']), (1, 1))  # the second line was never tried
        with self.assertRaises(Invalid) as caught:
            self.service.start(self.pid, {'confirmUsd': quote['usd']})
        self.assertIn('확인', str(caught.exception))
        key = next(l['key'] for l in voice_lines(self.studio.store.get(self.pid)) if l['voice'] and l['voice']['source'] == 'tts_submitting')
        self.service.release(self.pid, {'key': key})  # the user checked fal and chose to make it again
        self.assertEqual(self.service.quote(self.pid)['uncertain'], 0)

    def test_paid_result_is_kept_when_the_line_was_rewritten(self):
        # Review finding: editing a pending line made its paid result unreachable.
        self.fal.fail_status = 1
        self.run_job(self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']}))
        old_key = next(l['key'] for l in voice_lines(self.studio.store.get(self.pid)) if l['voice'])
        self.studio.store.mutate(self.pid, lambda p: p['scenes'][0].update(script=p['scenes'][0]['script'].replace('기둥을 세웠어요', '기둥을 두 개 세웠어요')))
        self.assertEqual(self.service.quote(self.pid)['pending'], 1)
        self.assertEqual(self.run_job(self.service.fetch(self.pid, {}))['status'], 'succeeded')
        kept = self.studio.store.get(self.pid)['voice']['lines'][old_key]
        self.assertEqual((kept['source'], kept['requestId']), ('tts', 'req-1'))
        self.assertTrue(kept['assetId'])
        self.assertEqual(len(self.fal.submitted), 1)

    def character_keys(self):
        return [l['key'] for l in voice_lines(self.studio.store.get(self.pid)) if not l['mine']]

    def pending_both(self):
        """Both character lines submitted earlier and still owed a result (as after a closed app)."""
        lines = [l for l in voice_lines(self.studio.store.get(self.pid)) if not l['mine']]

        def apply(p):
            stored = p.setdefault('voice', {}).setdefault('lines', {})
            for n, l in enumerate(lines, 1):
                stored[l['key']] = {'source': 'tts_pending', 'speaker': l['speaker'], 'text': l['text'], 'model': MINIMAX,
                                    'voiceName': 'Casual_Guy', 'usd': .001, 'at': 'x',
                                    'request': {'requestId': f'req-{n}', 'statusUrl': f'https://queue.fal.run/x/requests/req-{n}/status',
                                                'responseUrl': f'https://queue.fal.run/x/requests/req-{n}'}}
        self.studio.store.mutate(self.pid, apply)
        return [l['key'] for l in lines]

    def test_a_refused_submit_is_not_left_as_possibly_billed(self):
        # Red team: a 422 for a voice name the model lacks was kept as 'tts_submitting' and blocked TTS for good.
        def refused(endpoint, body):
            raise FalError('입력 조건(이미지 크기·비율 등)이 맞지 않아요. 콘티 이미지를 바꿔 보세요.', code='fal_input')
        self.fal.submit = refused
        usd = self.service.quote(self.pid)['usd']
        state = self.run_job(self.service.start(self.pid, {'confirmUsd': usd}))
        self.assertEqual(state['status'], 'failed')
        self.assertIn("Claude 목소리 'Casual_Guy'", state['error'])
        self.assertIn('결제되지 않았어요', state['error'])
        self.assertNotIn('콘티', state['error'])
        quote = self.service.quote(self.pid)
        self.assertEqual((quote['uncertain'], quote['failed'], len(quote['keys'])), (0, 0, 2))
        self.fal.submit = FakeFal(None).submit
        self.service.start(self.pid, {'confirmUsd': quote['usd']})  # not blocked: nothing waits on fal

    def test_a_failed_generation_is_recorded_and_can_be_made_again(self):
        self.fal.status = lambda url: {'status': 'FAILED', 'error': 'moderation'}
        state = self.run_job(self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']}))
        self.assertEqual(state['status'], 'failed')
        first = self.character_keys()[0]
        record = self.studio.store.get(self.pid)['voice']['lines'][first]
        self.assertEqual((record['source'], record['request']['requestId']), ('tts_failed', 'req-1'))
        self.assertIn('moderation', record['error'])
        quote = self.service.quote(self.pid)
        self.assertEqual((quote['pending'], quote['uncertain'], quote['failed']), (0, 0, 1))
        self.assertEqual([a['key'] for a in quote['attention']], [first])
        self.assertEqual(len(quote['keys']), 1)  # the failed line is never quoted (and paid) again by itself
        self.service.release(self.pid, {'key': first})
        self.assertEqual(len(self.service.quote(self.pid)['keys']), 2)
        self.assertEqual(len(self.fal.submitted), 1)

    def test_fetch_keeps_going_past_a_line_that_failed_for_good(self):
        first, second = self.pending_both()
        original = self.fal.result
        self.fal.result = lambda url: {} if url.endswith('req-1') else original(url)
        state = self.run_job(self.service.fetch(self.pid, {}))
        self.assertEqual(state['status'], 'failed')
        self.assertIn('1줄은 가져오지 못했어요', state['error'])
        lines = self.studio.store.get(self.pid)['voice']['lines']
        self.assertEqual((lines[first]['source'], lines[second]['source']), ('tts_failed', 'tts'))
        quote = self.service.quote(self.pid)
        self.assertEqual((quote['pending'], quote['failed']), (0, 1))
        self.assertEqual(self.fal.submitted, [])  # collecting never submits

    def test_a_lost_request_is_failed_not_fetched_forever(self):
        self.pending_both()
        def gone(url):
            raise FalError('fal.ai에서 요청을 찾지 못했어요.', code='fal_not_found')
        self.fal.status = gone
        state = self.run_job(self.service.fetch(self.pid, {}))
        self.assertEqual(state['status'], 'failed')
        self.assertIn('2줄은 가져오지 못했어요', state['error'])
        self.assertEqual(self.service.quote(self.pid)['failed'], 2)

    def test_an_uncertain_line_rewritten_since_can_still_be_released(self):
        # The release buttons used to come from the current script, so a rewritten uncertain line blocked TTS for good.
        def lost(endpoint, body):
            raise FalError('fal.ai에 연결하지 못했어요.', code='fal_network', uncertain=True)
        self.fal.submit = lost
        self.run_job(self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']}))
        old = self.character_keys()[0]
        self.studio.store.mutate(self.pid, lambda p: p['scenes'][0].update(script=p['scenes'][0]['script'].replace('기둥을 세웠어요', '기둥을 두 개 세웠어요')))
        self.assertNotIn(old, self.character_keys())
        quote = self.service.quote(self.pid)
        self.assertEqual([(a['key'], a['state']) for a in quote['attention']], [(old, 'tts_submitting')])
        self.service.release(self.pid, {'key': old})
        self.assertEqual(self.service.quote(self.pid)['uncertain'], 0)

    def use_pc_voice(self, voice='Microsoft Heami Desktop', fail_on=()):
        """PC voice with the Windows side faked: no PowerShell runs and nothing is spoken."""
        self.studio.settings.update(ttsModel=PC_VOICE, ttsVoices={})
        self.spoken = []

        def synthesize(text, out_wav, name, **kwargs):
            self.spoken.append((text, name))
            if text in fail_on:
                raise PcVoiceError('PC 목소리를 만들지 못했어요.')
            self.fal.download('', out_wav)
        for name, fake in (('korean_voice', lambda **kwargs: voice), ('synthesize', synthesize)):
            patcher = mock.patch.object(pcvoice, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

        def paid_client():
            raise AssertionError('the paid TTS sender was reached')
        self.service = TtsService(self.studio, client=paid_client, poll=.01)
        self.studio.fal.keys.status = lambda: {'connected': False}

    def test_pc_voice_quote_is_free_and_needs_no_key(self):
        self.use_pc_voice()
        quote = self.service.quote(self.pid)
        self.assertEqual((quote['usd'], quote['model'], quote['modelName']), (0.0, PC_VOICE, 'PC 목소리 (무료)'))
        self.assertIsInstance(quote['usd'], float)
        self.assertEqual((quote['local'], quote['localReady'], quote['localProblem']), (True, True, ''))
        self.assertEqual((quote['missingVoices'], quote['falConnected'], len(quote['keys'])), ([], False, 2))

    def test_paid_quote_says_not_local(self):
        quote = self.service.quote(self.pid)
        self.assertIs(quote['local'], False)
        self.assertNotIn('localReady', quote)
        self.assertNotIn('localProblem', quote)

    def test_settings_keep_the_pc_voice(self):
        self.assertEqual(self.studio.set_settings({'provider': 'codex', 'ttsModel': PC_VOICE})['ttsModel'], PC_VOICE)

    def test_pc_voice_start_never_calls_fal(self):
        self.use_pc_voice()
        messages = []
        original = self.studio.jobs.submit

        def watched(kind, run, *args, **kwargs):
            return original(kind, lambda progress, cancel: run(lambda f, m: (messages.append(m), progress(f, m)), cancel), *args, **kwargs)
        self.studio.jobs.submit = watched
        state = self.run_job(self.service.start(self.pid, {'confirmUsd': 0.0}))
        self.assertEqual(state['status'], 'succeeded', state)
        self.assertEqual((self.fal.submitted, self.fal.downloads), ([], 2))  # downloads = the two fake WAVs, never fal
        self.assertEqual(self.spoken, [('기둥을 세웠어요', 'Microsoft Heami Desktop'), ('그런데 기둥이 투명해요', 'Microsoft Heami Desktop')])
        self.assertEqual(messages, ['PC 목소리로 읽는 중 1/2', 'PC 목소리로 읽는 중 2/2'])
        lines = [l for l in voice_lines(self.studio.store.get(self.pid)) if not l['mine']]
        for line in lines:
            voice = line['voice']
            self.assertEqual((voice['source'], voice['model'], voice['usd']), ('tts', PC_VOICE, 0))
            self.assertNotIn('requestId', voice)
            self.assertTrue(self.studio.store.resolve_asset(self.pid, voice['assetId']).is_file())
        self.assertEqual(self.service.quote(self.pid)['keys'], [])

    def test_pc_voice_keeps_the_amount_check(self):
        self.use_pc_voice()
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {})
        self.assertEqual(self.spoken, [])

    def test_pc_voice_failure_leaves_line_plain(self):
        # Review 5: a failed line never becomes a paid state ("may be billed"), the made line stays, fal is never called.
        self.use_pc_voice(fail_on=('그런데 기둥이 투명해요',))
        state = self.run_job(self.service.start(self.pid, {'confirmUsd': 0.0}))
        self.assertEqual(state['status'], 'failed')
        self.assertEqual(state['error'], 'PC 목소리를 만들지 못했어요.')
        first, second = self.character_keys()
        stored = self.studio.store.get(self.pid)['voice']['lines']
        self.assertEqual(stored[first]['source'], 'tts')
        self.assertNotIn(second, stored)
        quote = self.service.quote(self.pid)
        self.assertEqual((quote['keys'], quote['pending'], quote['uncertain'], quote['failed']), ([second], 0, 0, 0))
        self.use_pc_voice()
        self.assertEqual(self.run_job(self.service.start(self.pid, {'confirmUsd': 0.0}))['status'], 'succeeded')
        self.assertEqual(self.spoken, [('그런데 기둥이 투명해요', 'Microsoft Heami Desktop')])  # only the line left
        self.assertEqual(self.fal.submitted, [])

    def test_pc_voice_cancel_keeps_made_lines(self):
        import threading
        self.use_pc_voice()
        gate, started = threading.Event(), threading.Event()
        self.addCleanup(gate.set)
        made = pcvoice.synthesize

        def slow(text, out_wav, name, **kwargs):
            made(text, out_wav, name)
            if len(self.spoken) == 1:
                started.set()
                gate.wait(5)
        patcher = mock.patch.object(pcvoice, 'synthesize', slow)
        patcher.start()
        self.addCleanup(patcher.stop)
        job = self.service.start(self.pid, {'confirmUsd': 0.0})
        self.assertTrue(started.wait(5))
        self.studio.jobs.cancel(job['id'])
        gate.set()
        self.assertIn(self.run_job(job)['status'], ('cancelled', 'failed'))
        first, second = self.character_keys()
        stored = self.studio.store.get(self.pid)['voice']['lines']
        self.assertEqual((stored[first]['source'], second in stored), ('tts', False))
        self.assertEqual(len(self.spoken), 1)

    def test_pc_voice_without_korean_voice(self):
        self.use_pc_voice(voice=None)
        quote = self.service.quote(self.pid)
        problem = '이 PC에 한국어 목소리가 없어요. Windows 설정의 음성에서 한국어를 더해 주세요.'
        self.assertEqual((quote['local'], quote['localReady'], quote['localProblem']), (True, False, problem))
        with self.assertRaises(Invalid) as caught:
            self.service.start(self.pid, {'confirmUsd': 0.0})
        self.assertEqual(str(caught.exception), problem)
        self.assertEqual(self.spoken, [])

    def test_lost_connection_is_recovered_without_resubmitting(self):
        self.fal.fail_status = 1
        state = self.run_job(self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']}))
        self.assertEqual(state['status'], 'failed')
        self.assertEqual(len(self.fal.submitted), 1)
        pending = [l for l in voice_lines(self.studio.store.get(self.pid)) if not l['mine']][0]['voice']
        self.assertEqual((pending['source'], pending['request']['requestId']), ('tts_pending', 'req-1'))
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {'confirmUsd': self.service.quote(self.pid)['usd']})  # fetch first
        state = self.run_job(self.service.fetch(self.pid, {}))
        self.assertEqual(state['status'], 'succeeded', state)
        self.assertEqual(len(self.fal.submitted), 1)  # never paid twice
        line = [l for l in voice_lines(self.studio.store.get(self.pid)) if not l['mine']][0]['voice']
        self.assertEqual((line['source'], line['requestId']), ('tts', 'req-1'))


if __name__ == '__main__':
    unittest.main()
