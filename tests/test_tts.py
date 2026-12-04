import copy
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from studio.fal import FalError
from studio.media import MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid
from studio.tts import TtsService, estimate, payload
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

    def test_settings_hold_model_and_character_voices(self):
        saved = self.studio.set_settings({'provider': 'codex', 'ttsModel': ELEVEN, 'ttsVoices': {'Claude': 'Brian'}})
        self.assertEqual((saved['ttsModel'], saved['ttsVoices']), (ELEVEN, {'Claude': 'Brian'}))
        for bad in ({'ttsModel': 'fal-ai/unknown'}, {'ttsVoices': 'Brian'}, {'ttsVoices': {'Claude': ''}}):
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
