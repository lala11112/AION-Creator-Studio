import unittest

from studio.production import build_board, process_running, readiness, scene_time

CUT = lambda source, i: {'id': f'c{i}', 'source': source, 'content': '화면', 'camera': None, 'effects': []}


def project(*scenes):
    return {'scenes': [{'id': f's{i}', 'title': f'장면 {i}', **scene} for i, scene in enumerate(scenes)]}


class ProductionTest(unittest.TestCase):
    def test_board_tasks_by_source(self):
        board = build_board(project({'script': '', 'cuts': [CUT('dev', 1), CUT('demo', 2), CUT('camera', 3),
                                                              CUT('screen', 4), CUT('manual', 5)]}))
        kinds = [t['kind'] for t in board['scenes'][0]['tasks']]
        self.assertEqual(kinds.count('implement'), 1)
        self.assertEqual(kinds.count('dev_record'), 1)
        self.assertEqual(kinds.count('capture'), 2)
        self.assertEqual(kinds.count('screen'), 1)
        self.assertEqual(kinds.count('manual'), 1)
        self.assertTrue(all(t['status'] == 'waiting' for t in board['scenes'][0]['tasks']))
        capture = next(t for t in board['scenes'][0]['tasks'] if t['kind'] == 'capture')
        self.assertEqual(capture['cutId'], 'c2')

    def test_record_lines_counted(self):
        script = '[하이작]\n가\n나\n\n[Codex]\n다\n[하이작]\n라'
        board = build_board(project({'script': script, 'cuts': [CUT('demo', 1)]}))
        tasks = board['scenes'][0]['tasks']
        record = [t for t in tasks if t['kind'] == 'record']
        tts = [t for t in tasks if t['kind'] == 'tts']
        self.assertEqual(len(record), 1)
        self.assertIn('3줄', record[0]['label'])
        self.assertEqual(len(tts), 1)
        self.assertIn('1줄', tts[0]['label'])
        self.assertEqual([t['kind'] for t in board['mine']], ['record'])

    def test_concept_cut_has_no_task(self):
        board = build_board(project({'script': '', 'cuts': [CUT('concept', 1)]}))
        self.assertEqual(board['scenes'][0]['tasks'], [])

    def test_manual_goes_to_mine(self):
        board = build_board(project({'script': '', 'cuts': [CUT('manual', 1)]}))
        self.assertEqual([t['kind'] for t in board['mine']], ['manual'])

    def test_process_running_reads_system_codepage(self):
        # tasklist prints in the console code page (cp949 here); a missing process must read as False, not crash.
        self.assertFalse(process_running('no-such-process-aion.exe'))
        self.assertTrue(process_running('python.exe') or process_running('pythonw.exe') or process_running('py.exe'))

    def test_readiness_messages(self):
        ok_context = {'game': {'path': 'C:/g', 'isGit': True, 'dirty': False}, 'warnings': []}
        ai_row = {'id': 'ai', 'ok': True, 'message': 'Claude Code가 준비돼 있어요.'}
        rows = readiness(ai_row, True, True, ok_context)
        # The AI that fixes the game (the AI choice's game part) is a row of its own, made by ai_router.readiness_row.
        self.assertEqual([(r['id'], r['ok']) for r in rows], [('unity', True), ('obs', True), ('ai', True), ('git', True)])
        dirty = {'game': {'path': 'C:/g', 'isGit': True, 'dirty': True}, 'warnings': []}
        git_row = readiness(ai_row, True, True, dirty)[3]
        self.assertFalse(git_row['ok'])
        self.assertIn('저장', git_row['message'])
        missing = {'game': {'path': '', 'isGit': False, 'dirty': None}, 'warnings': []}
        rows = readiness({'id': 'ai', 'ok': False, 'message': 'Claude Code를 설치하고 로그인해 주세요.'}, False, False, missing)
        self.assertTrue(all(not r['ok'] for r in rows))
        self.assertIn('Claude', rows[2]['message'])
        self.assertIn('게임 프로젝트', rows[3]['message'])
        self.assertIn('유니티', rows[0]['message'])
        self.assertIn('OBS', rows[1]['message'])

    def test_scene_time_needs_two_scenes(self):
        self.assertIsNone(scene_time([]))
        self.assertIsNone(scene_time([600]))

    def test_scene_time_low_high_and_median(self):
        self.assertEqual(scene_time([600, 480, 960]), {'low': 480, 'high': 960, 'typical': 600, 'count': 3})
        self.assertEqual(scene_time([480, 960]), {'low': 480, 'high': 960, 'typical': 720, 'count': 2})

    def test_scene_time_drops_one_shortest_and_longest_from_five(self):
        self.assertEqual(scene_time([100, 200, 300, 400, 5000]), {'low': 200, 'high': 400, 'typical': 300, 'count': 5})
        self.assertEqual(scene_time([300.4, 299.6, 301.2, 1, 9000]), {'low': 300, 'high': 301, 'typical': 300, 'count': 5})


if __name__ == '__main__':
    unittest.main()
