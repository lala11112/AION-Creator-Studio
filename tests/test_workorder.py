import unittest

from studio.workorder import work_order

SCENE = {'id': 's1', 'title': '기둥 너머의 공격', 'script': '[하이작]\n기둥 뒤에 숨으면 안전하겠죠?\n[Claude]\n기둥을 세웠어요',
         'mainFun': 'laugh', 'techniques': [],
         'cuts': [{'id': 'c1', 'source': 'dev', 'content': '기둥 두 개를 배치하는 과정', 'camera': None, 'effects': []},
                  {'id': 'c2', 'source': 'demo', 'content': '기둥 너머로 파수꾼 공격이 들어옴', 'camera': 'game', 'effects': ['줌']}]}
PROJECT = {'id': 'p1', 'title': '편', 'episode': {'topic': {'title': '거의 이겼는데, 공격력 999'}}, 'scenes': [SCENE]}
CONTEXT = {'game': {'path': 'C:/game', 'status': '# 현재 상태\n첫 결투 구현 완료' + '가' * 5000,
                    'recentCommits': ['abc first duel'], 'dirty': False, 'isGit': True}, 'style': '', 'warnings': []}


class WorkOrderTest(unittest.TestCase):
    def test_contains_scene_cuts_and_status(self):
        text = work_order(PROJECT, SCENE, CONTEXT)
        for part in ('기둥 너머의 공격', '기둥 뒤에 숨으면 안전하겠죠?', '기둥 두 개를 배치하는 과정',
                     '기둥 너머로 파수꾼 공격이 들어옴', '개발 과정', '자동 시연', '첫 결투 구현 완료', 'abc first duel',
                     '거의 이겼는데, 공격력 999'):
            self.assertIn(part, text)
        self.assertLess(text.count('가'), 3100)

    def test_rules_and_result_contract(self):
        text = work_order(PROJECT, SCENE, CONTEXT)
        for rule in ('unityMCP', 'git commit', 'OBS', 'EditMode', 'PlayMode', '하이작/', '"demoMenu"', '"changed"',
                     '"summary"', '바꾸지 않'):
            self.assertIn(rule, text)
        # The summary is shown on the Korean preview card (the confirmation run answered in English).
        self.assertIn('"summary": "무엇을 바꿨는지 한국어로', text)

    def test_rules_keep_the_point_in_the_game_picture(self):
        # Clips are filmed without the game's text (8.5): a demo that explains itself with a text panel shows nothing.
        text = work_order(PROJECT, SCENE, CONTEXT)
        for rule in ('설명 글자판을 새로 그리지 않는다', '글자가 아니라 게임 화면에서 보여야 한다', '원래 있는 UI는 그대로 둔다'):
            self.assertIn(rule, text)

    def test_rules_keep_the_demo_moving_for_the_whole_clip(self):
        # Real run 2026-12-04: a demo that stopped itself at 2.4 s left 5.6 s of a still picture in the clip.
        text = work_order(PROJECT, SCENE, CONTEXT)
        for rule in ('8초 동안 찍는다', '내내 움직임이 이어져야 한다', '멈춰 세우지 않는다', '처음부터 되풀이한다'):
            self.assertIn(rule, text)

    def test_the_demo_is_asked_to_fill_the_length_that_will_be_filmed(self):
        # Real run 2026-12-04: the lines of a scene ran 15 s, so its 8 s clip played twice in the finished video.
        text = work_order(PROJECT, SCENE, CONTEXT, seconds=17)
        self.assertIn('AION이 그 시연을 17초 동안 찍는다. 17초 내내 움직임이 이어져야 한다.', text)
        self.assertNotIn('8초', text)

    def test_the_demo_is_asked_to_fill_the_length_in_one_pass(self):
        # The demos of the real run filled their 8 s by starting over (BeginSwingDemo after 8 swings): filmed longer,
        # such a demo shows the same action twice, which is the repeat the longer clip is there to remove.
        text = work_order(PROJECT, SCENE, CONTEXT, seconds=17)
        for rule in ('시연 한 바퀴가 17초를 채우게 만든다', '같은 동작을 처음부터 다시 돌려서 시간을 채우지 않는다',
                     '그래도 일찍 끝나면 멈추지 말고 처음부터 되풀이한다'):
            self.assertIn(rule, text)

    def test_the_demo_is_not_filled_by_standing_and_waiting(self):
        # Real check 2026-12-04 (evening): told not to start over, the demo did its rolls in 8 s and then stood for 8 s
        # while the dust faded; the last 2 s of the 16 s clip were a still picture. A rule that only forbids leaves
        # the agent without a way to fill the time, so the same line says what to show instead.
        text = work_order(PROJECT, SCENE, CONTEXT, seconds=16)
        for rule in ('서서 기다리는 것으로 시간을 채우지 않는다', '시간이 남으면 장면의 핵심을 다른 방향이나 다른 상황에서 더 보여 준다'):
            self.assertIn(rule, text)

    def test_how_to_use_unitys_own_server_is_added_only_for_that_server(self):
        for text in (work_order(PROJECT, SCENE, CONTEXT), work_order(PROJECT, SCENE, CONTEXT, mcp='coplay')):
            self.assertNotIn('유니티 공식 MCP', text)
        text = work_order(PROJECT, SCENE, CONTEXT, mcp='unity')
        for said in ('unityMCP 쓰는 법 (유니티 공식 MCP)', '{"command": "명령 이름", "args": {…}}', 'editor status', 'script recompile_status',
                     'test run', 'job_wait', 'capture game_view', 'editor save_all', 'blocked_by_dialog'):
            self.assertIn(said, text)
        # The contract stays the last thing the agent reads.
        self.assertLess(text.index('유니티 공식 MCP'), text.index('마지막 줄에는 JSON 한 줄만'))
        self.assertNotIn('console clear', text)

    def test_the_order_names_the_game_it_is_for(self):
        first = work_order(PROJECT, SCENE, CONTEXT)
        self.assertTrue(first.startswith('하이작 소울라이크 게임에 영상 한 장면에 필요한 것을 구현한다.'))
        for said in ('유니티 프로젝트는 Game/ 폴더다.', '없으면 `하이작/` 아래에 새로 만든다.', '"demoMenu": "하이작/…" 또는 null'):
            self.assertIn(said, first)
        own = work_order(PROJECT, SCENE, CONTEXT, title='달빛 점프', prefix='딸깍/', folder='')
        self.assertTrue(own.startswith('«달빛 점프» 게임에 영상 한 장면에 필요한 것을 구현한다.'))
        for said in ('유니티 프로젝트는 저장소의 맨 위 폴더다.', '없으면 `딸깍/` 아래에 새로 만든다.', '"demoMenu": "딸깍/…" 또는 null'):
            self.assertIn(said, own)
        self.assertNotIn('하이작/', own)
        self.assertNotIn('소울라이크', own)
        self.assertNotIn('@PREFIX@', own)

    def test_note_and_failure_only_when_given(self):
        plain = work_order(PROJECT, SCENE, CONTEXT)
        self.assertNotIn('다시 만들기 요청', plain)
        self.assertNotIn('지난 시도의 테스트 실패', plain)
        again = work_order(PROJECT, SCENE, CONTEXT, note='기둥을 더 굵게', failure='ArenaIntegrationTests.PillarBlocks: expected 1 hit')
        self.assertIn('다시 만들기 요청', again)
        self.assertIn('기둥을 더 굵게', again)
        self.assertIn('지난 시도의 테스트 실패', again)
        self.assertIn('PillarBlocks', again)


if __name__ == '__main__':
    unittest.main()
