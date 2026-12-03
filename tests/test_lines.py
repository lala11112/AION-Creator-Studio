import copy
import tempfile
import threading
import unittest
from pathlib import Path

from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid
from studio.voice import line_key, voice_lines

S1 = '[하이작]\n기둥 뒤는 안전하겠죠\n이번엔 진짜예요\n[Claude]\n기둥을 세웠어요'
ME, AI = '하이작', 'Claude'


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False}


def scene(sid, script):
    return {**copy.deepcopy(DEFAULT_SCENE), 'id': sid, 'title': sid, 'script': script, 'cuts': []}


class LineEditTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.studio = Studio(Path(self.temp.name) / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.pid = self.studio.new_project('편', 'script')['id']
        self.write(S1)

    def write(self, script, second='[하이작]\n끝'):
        self.studio.store.mutate(self.pid, lambda p: p.update(scenes=[scene('s1', script), scene('s2', second)]))

    def project(self):
        return self.studio.store.get(self.pid)

    def script(self, sid='s1'):
        return next(s['script'] for s in self.project()['scenes'] if s['id'] == sid)

    def spoken(self, sid='s1'):
        return [(line['speaker'], line['text']) for line in voice_lines(self.project()) if line['sceneId'] == sid]

    def takes(self, sid='s1'):
        """The take each line of the scene shows, in order (None: no voice)."""
        return [(line['voice'] or {}).get('take') for line in voice_lines(self.project()) if line['sceneId'] == sid]

    def give(self, key, take, source='recording'):
        self.studio.store.mutate(self.pid, lambda p: p.setdefault('voice', {}).setdefault('lines', {}).update(
            {key: {'source': source, 'take': take}}))

    def edit(self, **data):
        return self.studio.lines.edit(self.pid, data)

    def key(self, text, occurrence=0, speaker=ME, sid='s1'):
        return line_key(sid, speaker, text, occurrence)

    # ---- the three jobs ------------------------------------------------------------------------------------

    def test_change_rewrites_one_line(self):
        result = self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='기둥 뒤는 안전할까요')
        self.assertEqual(self.script(), '[하이작]\n기둥 뒤는 안전할까요\n이번엔 진짜예요\n[Claude]\n기둥을 세웠어요')
        self.assertEqual(result['key'], self.key('기둥 뒤는 안전할까요'))
        self.assertEqual(result['project']['scenes'][0]['script'], self.script())
        self.assertEqual(result['lines'], voice_lines(self.project()))      # the screen redraws from the engine's own list
        self.assertEqual(result['lines'][0]['key'], result['key'])

    def test_remove_takes_one_line_out(self):
        result = self.edit(op='remove', key=self.key('이번엔 진짜예요'))
        self.assertEqual(self.script(), '[하이작]\n기둥 뒤는 안전하겠죠\n[Claude]\n기둥을 세웠어요')
        self.assertIsNone(result['key'])

    def test_insert_under_the_same_speaker(self):
        result = self.edit(op='insert', sceneId='s1', after=self.key('기둥 뒤는 안전하겠죠'), speaker=ME, text='아마도요')
        self.assertEqual(self.script(), '[하이작]\n기둥 뒤는 안전하겠죠\n아마도요\n이번엔 진짜예요\n[Claude]\n기둥을 세웠어요')
        self.assertEqual(result['key'], self.key('아마도요'))

    def test_insert_between_another_speakers_lines(self):
        self.edit(op='insert', sceneId='s1', after=self.key('기둥 뒤는 안전하겠죠'), speaker=AI, text='글쎄요')
        self.assertEqual(self.script(),
                         '[하이작]\n기둥 뒤는 안전하겠죠\n[Claude]\n글쎄요\n[하이작]\n이번엔 진짜예요\n[Claude]\n기둥을 세웠어요')
        self.assertEqual(self.spoken(), [(ME, '기둥 뒤는 안전하겠죠'), (AI, '글쎄요'), (ME, '이번엔 진짜예요'), (AI, '기둥을 세웠어요')])

    def test_insert_before_the_same_speakers_header_goes_under_it(self):
        self.edit(op='insert', sceneId='s1', after=self.key('이번엔 진짜예요'), speaker=AI, text='글쎄요')
        self.assertEqual(self.script(), '[하이작]\n기둥 뒤는 안전하겠죠\n이번엔 진짜예요\n[Claude]\n글쎄요\n기둥을 세웠어요')

    def test_insert_after_the_last_line_as_another_speaker(self):
        self.edit(op='insert', sceneId='s1', after=self.key('기둥을 세웠어요', speaker=AI), speaker=ME, text='좋아요')
        self.assertEqual(self.script(), S1 + '\n[하이작]\n좋아요')

    def test_insert_at_the_start_of_a_scene(self):
        result = self.edit(op='insert', sceneId='s1', after=None, speaker=ME, text='자 시작합니다')
        self.assertEqual(self.script(), '[하이작]\n자 시작합니다\n기둥 뒤는 안전하겠죠\n이번엔 진짜예요\n[Claude]\n기둥을 세웠어요')
        self.assertEqual(result['key'], self.key('자 시작합니다'))
        self.edit(op='insert', sceneId='s2', after=None, speaker=AI, text='준비됐어요')
        self.assertEqual(self.script('s2'), '[Claude]\n준비됐어요\n[하이작]\n끝')

    def test_insert_into_a_scene_without_lines(self):
        self.write(S1, second='')
        self.edit(op='insert', sceneId='s2', after=None, speaker=ME, text='첫 줄')
        self.assertEqual(self.script('s2'), '[하이작]\n첫 줄')

    # ---- what is refused -----------------------------------------------------------------------------------

    def test_bad_text_is_refused(self):
        for text in ('', '   ', '한 줄\n두 줄', '[하이작]', ' [Claude] ', '가' * 501, None, 7):
            with self.subTest(text=text):
                with self.assertRaises(Invalid):
                    self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text=text)
                with self.assertRaises(Invalid):
                    self.edit(op='insert', sceneId='s1', after=None, speaker=ME, text=text)
        self.assertEqual(self.script(), S1)
        self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='가' * 500)     # the engine's own limit (design 10.31)
        self.assertEqual(self.spoken()[0], (ME, '가' * 500))

    def test_last_line_of_a_scene_stays(self):
        with self.assertRaisesRegex(Invalid, '한 줄은'):
            self.edit(op='remove', key=self.key('끝', sid='s2'))
        self.assertEqual(self.script('s2'), '[하이작]\n끝')

    def test_a_speaker_with_no_lines_left_loses_its_header(self):
        self.edit(op='remove', key=self.key('기둥을 세웠어요', speaker=AI))
        self.assertEqual(self.script(), '[하이작]\n기둥 뒤는 안전하겠죠\n이번엔 진짜예요')

    def test_speaker_must_look_like_a_name_and_keys_must_exist(self):
        for speaker in ('', '  ', '이름]', '[이름', '두\n줄', '가' * 21, None):
            with self.subTest(speaker=speaker), self.assertRaises(Invalid):
                self.edit(op='insert', sceneId='s1', after=None, speaker=speaker, text='대사')
        with self.assertRaises(Invalid):
            self.edit(op='change', key='nope', text='대사')
        with self.assertRaises(Invalid):
            self.edit(op='remove', key=self.key('끝', sid='s1'))                       # a key of another scene's text
        with self.assertRaises(Invalid):
            self.edit(op='insert', sceneId='s1', after='nope', speaker=ME, text='대사')
        with self.assertRaises(Invalid):
            self.edit(op='insert', sceneId='s1', after=self.key('끝', sid='s2'), speaker=ME, text='대사')   # another scene's line
        with self.assertRaises(Invalid):
            self.edit(op='insert', sceneId='none', after=None, speaker=ME, text='대사')
        with self.assertRaises(Invalid):
            self.edit(op='shuffle', key=self.key('끝', sid='s2'))
        with self.assertRaises(Invalid):
            self.studio.lines.edit(self.pid, ['change'])
        self.assertEqual((self.script(), self.script('s2')), (S1, '[하이작]\n끝'))

    def test_refused_while_voice_or_draft_work_runs(self):
        for kind, resource in (('voice-tts', 'voice'), ('voice-tts-fetch', 'voice'), ('episode-draft', 'episode')):
            with self.subTest(kind=kind):
                started, release = threading.Event(), threading.Event()
                self.studio.jobs.submit(kind, lambda progress, cancel: (started.set(), release.wait(10)) and None, self.pid, resource)
                try:
                    self.assertTrue(started.wait(5))
                    with self.assertRaises(Invalid):
                        self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='다른 말')
                finally:
                    release.set()
                for _ in range(100):
                    if not self.studio.jobs.active_in_project(self.pid):
                        break
                    threading.Event().wait(.05)
        self.assertEqual(self.script(), S1)

    def test_other_work_does_not_block_an_edit(self):
        started, release = threading.Event(), threading.Event()
        self.studio.jobs.submit('production-start', lambda progress, cancel: (started.set(), release.wait(10)) and None, self.pid, 'game')
        try:
            self.assertTrue(started.wait(5))
            self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='다른 말')    # the game AI may be working (design 7.7)
        finally:
            release.set()
        self.assertEqual(self.spoken()[0], (ME, '다른 말'))

    # ---- what stays ----------------------------------------------------------------------------------------

    def test_confirmation_survives_and_unconfirmed_episodes_work(self):
        self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='확정 전에도 돼요')
        self.assertIsNone(self.project()['episode']['confirmedAt'])
        self.studio.store.mutate(self.pid, lambda p: p['episode'].update(confirmedAt='2026-12-04T00:00:00+09:00'))
        self.edit(op='remove', key=self.key('이번엔 진짜예요'))
        self.edit(op='insert', sceneId='s1', after=None, speaker=ME, text='확정 뒤에도 돼요')
        self.assertEqual(self.project()['episode']['confirmedAt'], '2026-12-04T00:00:00+09:00')

    def test_untouched_text_stays_as_written(self):
        odd = '메모 한 줄\n\n[하이작]\n  기둥 뒤는 안전하겠죠  \n\n이번엔 진짜예요\n\n[Claude]\n기둥을 세웠어요\n'
        self.write(odd)
        self.edit(op='change', key=self.key('이번엔 진짜예요'), text='이번엔 정말이에요')
        self.assertEqual(self.script(), odd.replace('이번엔 진짜예요', '이번엔 정말이에요'))
        self.write('[하이작]\r\n가\r\n나')
        self.edit(op='change', key=self.key('나'), text='다')
        self.assertEqual(self.script(), '[하이작]\r\n가\r\n다')
        self.edit(op='insert', sceneId='s1', after=self.key('가'), speaker=ME, text='라')
        self.assertEqual(self.script(), '[하이작]\r\n가\r\n라\r\n다')
        self.edit(op='remove', key=self.key('다'))
        self.assertEqual(self.script(), '[하이작]\r\n가\r\n라')

    def test_other_lines_keep_their_voices(self):
        self.give(self.key('기둥 뒤는 안전하겠죠'), 'a')
        self.give(self.key('이번엔 진짜예요'), 'b')
        self.give(self.key('기둥을 세웠어요', speaker=AI), 'c', source='tts')
        self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='기둥 뒤는 안전할까요')
        self.assertEqual(self.takes(), [None, 'b', 'c'])
        self.edit(op='insert', sceneId='s1', after=None, speaker=ME, text='새 줄')
        self.assertEqual(self.takes(), [None, None, 'b', 'c'])
        self.edit(op='remove', key=self.key('새 줄'))
        self.assertEqual(self.takes(), [None, 'b', 'c'])

    # ---- voices of repeated lines ("which repeat" shifts) ----------------------------------------------------

    def test_insert_and_remove_keep_the_voice_of_a_later_duplicate(self):
        self.write('[하이작]\n네\n좋아요\n네')
        self.give(self.key('네', 0), 'a')
        self.give(self.key('네', 1), 'b', source='tts_pending')     # paid for and waiting for its result
        self.give(self.key('좋아요'), 'c', source='tts_failed')
        self.edit(op='insert', sceneId='s1', after=None, speaker=ME, text='네')
        self.assertEqual(self.takes(), [None, 'a', 'c', 'b'])
        self.assertEqual(self.project()['voice']['lines'][self.key('네', 2)]['source'], 'tts_pending')
        self.edit(op='remove', key=self.key('네', 0))
        self.assertEqual(self.takes(), ['a', 'c', 'b'])
        self.assertEqual(len(self.project()['voice']['lines']), 3)

    def test_change_rekeys_later_duplicate(self):
        self.write('[하이작]\n네\n네')
        self.give(self.key('네', 0), 'a')
        self.give(self.key('네', 1), 'b')
        self.edit(op='change', key=self.key('네', 0), text='아니요')
        self.assertEqual(self.spoken(), [(ME, '아니요'), (ME, '네')])
        self.assertEqual(self.takes(), [None, 'b'])

    def test_change_then_undo_restores_both_takes(self):
        self.write('[하이작]\n네\n네')
        self.give(self.key('네', 0), 'a')
        self.give(self.key('네', 1), 'b')
        changed = self.edit(op='change', key=self.key('네', 0), text='아니요')
        self.edit(op='change', key=changed['key'], text='네')
        self.assertEqual(self.takes(), ['a', 'b'])

    def test_change_into_a_text_that_is_already_there(self):
        self.write('[하이작]\n네\n좋아요')
        self.give(self.key('네'), 'a')
        self.give(self.key('좋아요'), 'c')
        changed = self.edit(op='change', key=self.key('네'), text='좋아요')      # now the first of two "좋아요"
        self.assertEqual(self.takes(), [None, 'c'])
        self.assertEqual(changed['key'], self.key('좋아요', 0))
        self.edit(op='change', key=changed['key'], text='네')
        self.assertEqual(self.takes(), ['a', 'c'])

    def test_remove_then_undo_restores_the_removed_take(self):
        self.write('[하이작]\n네\n네')
        self.give(self.key('네', 0), 'a')
        self.give(self.key('네', 1), 'b')
        self.edit(op='remove', key=self.key('네', 0))
        self.assertEqual(self.takes(), ['b'])
        self.edit(op='insert', sceneId='s1', after=None, speaker=ME, text='네')
        self.assertEqual(self.takes(), ['a', 'b'])
        self.edit(op='remove', key=self.key('네', 1))
        self.assertEqual(self.takes(), ['a'])
        self.edit(op='insert', sceneId='s1', after=self.key('네', 0), speaker=ME, text='네')
        self.assertEqual(self.takes(), ['a', 'b'])

    def test_undo_of_a_speakers_only_line_works(self):
        self.give(self.key('기둥을 세웠어요', speaker=AI), 'c', source='tts')
        self.edit(op='remove', key=self.key('기둥을 세웠어요', speaker=AI))
        self.assertNotIn(AI, [speaker for speaker, _ in self.spoken()])
        self.edit(op='insert', sceneId='s1', after=self.key('이번엔 진짜예요'), speaker=AI, text='기둥을 세웠어요')
        self.assertEqual(self.script(), S1)
        self.assertEqual(self.takes(), [None, None, 'c'])

    def test_undo_of_an_insert_between_speakers_restores_the_script(self):
        added = self.edit(op='insert', sceneId='s1', after=self.key('기둥 뒤는 안전하겠죠'), speaker=AI, text='글쎄요')
        self.edit(op='remove', key=added['key'])
        self.assertEqual(self.script(), S1)

    # ---- the "lines were edited" mark (design 10.30) ---------------------------------------------------------

    def test_edit_marks_lines_edited(self):
        self.assertFalse(self.project()['episode'].get('linesEditedAt'))
        same = self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='기둥 뒤는 안전하겠죠')
        self.assertEqual(same['key'], self.key('기둥 뒤는 안전하겠죠'))
        self.assertEqual(same['lines'], voice_lines(self.project()))
        self.assertFalse(self.project()['episode'].get('linesEditedAt'))                 # nothing changed, nothing to lose
        self.edit(op='change', key=self.key('기둥 뒤는 안전하겠죠'), text='기둥 뒤는 안전할까요')
        self.assertTrue(self.project()['episode']['linesEditedAt'])

    def test_saving_changed_scenes_marks_lines_edited(self):
        project = self.project()
        saved = self.studio.store.save(self.pid, project, project['revision'])            # nothing changed
        self.assertFalse(saved['episode'].get('linesEditedAt'))
        saved['scenes'][0]['script'] = S1 + '\n한 줄 더'
        saved = self.studio.store.save(self.pid, saved, saved['revision'])                # the detail editor's save
        self.assertTrue(saved['episode']['linesEditedAt'])


if __name__ == '__main__':
    unittest.main()
