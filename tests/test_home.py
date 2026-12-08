"""The home screen's engine side: its light state reply, connecting a game, and the clip the home TV plays."""
import json
import os
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

from studio.home import HomeTools, local_dir, pick_demo, recorded_demo_menus, series_name
from studio.pygame_game import game_folder
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True, 'capabilities': {'planning': True}}


class FakeMedia:
    ffmpeg = __file__
    config = {}

    def probe(self, path):
        return {'duration': 4.0, 'width': 1280, 'height': 720, 'audioStreams': []}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test transport'}


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ai = FakeAI()
        self.studio = Studio(self.root / 'data', ai=self.ai, media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)

    def unity_game(self, name, settings='productName: Game', nested=False, package=True):
        """A folder that looks like a Unity project (under <name>/Game when nested); returns the folder to connect."""
        folder = self.root / name
        unity = folder / 'Game' if nested else folder
        (unity / 'Assets').mkdir(parents=True)
        (unity / 'ProjectSettings').mkdir()
        (unity / 'ProjectSettings' / 'ProjectSettings.asset').write_text(settings, encoding='utf-8')
        if package:
            (unity / 'Packages' / 'com.haijak.aion-capture').mkdir(parents=True)
            (unity / 'Packages' / 'com.haijak.aion-capture' / 'package.json').write_text('{"version": "0.2.0"}', encoding='utf-8')
        return folder


class HomeStateTest(Base):
    def test_state_without_series(self):
        state = self.studio.home.state()
        self.assertEqual((state['series']['items'], state['projects'], state['game']), ([], [], None))

    def test_state_of_game_series(self):
        sid = self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(self.unity_game('G'))})['id']
        pid = self.studio.new_project('새 편', 'script')['id']
        state = self.studio.home.state()
        self.assertEqual(state['game'], {'seriesId': sid, 'kind': 'unity', 'folderOk': True, 'packageOk': True, 'clip': None,
                                         'job': None})
        self.assertEqual([p['id'] for p in state['projects']], [pid])

    def test_state_without_capture_package(self):
        self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(self.unity_game('G', package=False))})
        game = self.studio.home.state()['game']
        self.assertEqual((game['folderOk'], game['packageOk']), (True, False))

    def test_a_game_the_unity_cli_can_drive_needs_no_capture_package(self):
        folder = self.unity_game('G', package=False)
        (folder / 'Packages').mkdir()
        (folder / 'Packages' / 'manifest.json').write_text('{"dependencies": {"com.unity.pipeline": "1.0.1"}}', encoding='utf-8')
        self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(folder)})
        with patch('studio.capture.unity_drive.unity_exe', return_value=Path('C:/u/unity.exe')):
            self.assertTrue(self.studio.home.state()['game']['packageOk'])
        with patch('studio.capture.unity_drive.unity_exe', return_value=None):
            self.assertFalse(self.studio.home.state()['game']['packageOk'])

    def test_state_of_plain_series(self):
        self.studio.series.create({'name': '수업 기록'})
        self.assertIsNone(self.studio.home.state()['game'])

    def test_state_does_no_slow_work(self):
        self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(self.unity_game('G'))})
        self.studio.new_project('새 편', 'script')
        slow = lambda *a, **k: self.fail('홈 응답이 느린 일을 불렀다')
        self.ai.status = self.studio.fal_status = self.studio.episode.context = slow
        self.studio.home.state()

    def test_missing_or_network_game_folder(self):                 # Review Focus 1
        sid = self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(self.root / 'gone')})['id']
        self.assertEqual(self.studio.home.state()['game'],
                         {'seriesId': sid, 'kind': 'unity', 'folderOk': False, 'packageOk': False, 'clip': None, 'job': None})
        # A network path is refused by its spelling alone: opening \\host makes Windows sign in to that host.
        with patch.object(Path, 'is_dir', side_effect=AssertionError('네트워크 경로를 열어 봤다')):
            self.assertFalse(local_dir(r'\\server\share\game'))
            self.assertFalse(local_dir('//server/share/game'))
        # Only those two spellings are a network path: one leading backslash is a folder on this PC's own drive.
        with patch.object(Path, 'is_dir', return_value=True):
            self.assertTrue(local_dir(r'\rooted\folder'))


class ConnectTest(Base):
    def test_connect_creates_game_series(self):
        game = self.unity_game('MyGame', settings='productName: Haijak Soulslike')
        state = self.studio.home.connect({'path': str(game)})
        series = state['series']['items'][0]
        self.assertTrue(state['created'])
        self.assertEqual((series['name'], series['description'], series['gameProjectPath']),
                         ('Haijak Soulslike', '게임을 만드는 과정을 한 편씩 영상으로 남겨요.', str(game)))
        self.assertEqual((state['series']['activeId'], state['game']['seriesId']), (series['id'], series['id']))

    def test_connect_same_folder_twice_keeps_one_series(self):
        repo = self.unity_game('Repo', nested=True)                 # Repo/Game/Assets
        first = self.studio.home.connect({'path': str(repo)})
        self.studio.series.create({'name': '다른 시리즈'})           # 다른 시리즈가 켜진다
        again = self.studio.home.connect({'path': str(repo / 'Game')})
        self.assertFalse(again['created'])
        self.assertEqual(len(again['series']['items']), 2)
        self.assertEqual(again['series']['activeId'], first['series']['activeId'])

    def test_connect_rejects_non_unity_folder(self):
        (self.root / 'photos').mkdir()
        for path in (str(self.root / 'photos'), str(self.root / 'missing')):
            with self.assertRaisesRegex(Invalid, '유니티 게임 폴더가 아니에요. Assets 폴더가 있는 곳을 골라 주세요.'):
                self.studio.home.connect({'path': path})
        with self.assertRaises(Invalid):
            self.studio.home.connect({'path': r'\\server\share\game'})
        for data in ({}, {'path': None}, {'path': 7}, None):
            with self.assertRaises(Invalid, msg=data):
                self.studio.home.connect(data)
        self.assertEqual(self.studio.series.state()['items'], [])

    def test_series_name_rules(self):                               # Review Focus 4
        cases = [('productName: Haijak Soulslike', set(), 'Haijak Soulslike'),
                 ('PlayerSettings:\n  companyName: Haijak\n  productName: HaijakSoulslikeHome\n  defaultCursor: {fileID: 0}', set(),
                  'HaijakSoulslikeHome'),
                 ('productName: "\\uB538\\uAE4D \\uAC8C\\uC784"', set(), '딸깍 게임'),
                 ('productName: "\\uD83D"', set(), 'Folder'),             # half an emoji: nothing left to show
                 ("productName: 'My Game'", set(), 'My Game'),
                 ('productName: ', set(), 'Folder'),
                 ('companyName: Haijak', set(), 'Folder'),
                 ('productName: ' + 'A' * 50, set(), 'A' * 40),
                 ('productName: ' + 'A' * 50, {'A' * 40}, 'A' * 38 + ' 2'),
                 ('productName: Duel', {'Duel', 'Duel 2'}, 'Duel 3')]
        for i, (line, taken, expected) in enumerate(cases):
            game = self.unity_game(f'{i}/Folder', settings=line)
            self.assertEqual(series_name(game, taken), expected, line)


class ClipTest(Base):
    def setUp(self):
        super().setUp()
        self.game = self.unity_game('G')
        self.sid = self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(self.game)})['id']
        self.requests = []
        self.ok = True                      # False: the capture fails and leaves a half-written file behind
        self.open = True                    # False: Unity does not have this game open
        self.gate = None                    # an Event here holds the capture until it is set
        self.result_extra = {'uiHidden': True}
        self.studio.home.tools = HomeTools(submit_capture=self.submit, wait=self.wait, editor_open=lambda game: self.open)

    def submit(self, game, request):
        self.requests.append(request)
        return f'cap-{len(self.requests)}'

    def wait(self, game, request_id, timeout=120, cancel=None, poll=.5):
        if self.gate:
            self.gate.wait(5)
        output = self.requests[int(request_id.split('-')[1]) - 1]['output']
        Path(output).write_bytes(b'clip' if self.ok else b'cl')
        return {'id': request_id, 'ok': self.ok, 'output': output, 'error': None if self.ok else '녹화가 멈췄어요.',
                **self.result_extra}

    def done(self, job, status='succeeded'):
        for _ in range(500):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], status, state)
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    @contextmanager
    def broken(self, case):
        """Break one thing a capture needs, and put it back afterwards."""
        package = self.game / 'Packages' / 'com.haijak.aion-capture' / 'package.json'
        release = threading.Event()
        if case == 'package':
            package.rename(package.with_name('away.json'))
        elif case == 'closed':
            self.open = False
        elif case == 'busy':                # another capture or build is driving the game
            other = self.studio.jobs.submit('footage-capture', lambda progress, cancel: release.wait(5), 'p1', 'game')
        elif case == 'gone':
            self.game.rename(self.root / 'away')
        try:
            yield
        finally:
            if case == 'package':
                package.with_name('away.json').rename(package)
            elif case == 'closed':
                self.open = True
            elif case == 'busy':
                release.set()
                self.done(other)
            elif case == 'gone':
                (self.root / 'away').rename(self.game)

    @contextmanager
    def locked(self, path):
        """Another program holds the file open, as the home TV does while it plays: Windows then refuses to delete it."""
        with path.open('rb'):
            yield

    def record_demos(self, demos, series_id=None):
        """An episode whose scene builds left these (finishedAt, demoMenu) records, stored oldest first."""
        pid = self.studio.new_project('편', 'script', series_id or self.sid)['id']
        scenes = {f's{i}': {'status': 'done', 'demoMenu': menu, 'finishedAt': at} for i, (at, menu) in enumerate(reversed(demos))}
        self.studio.store.mutate(pid, lambda p: p.update(production={'scenes': scenes}))

    def write_cs(self, text, name='Demos.cs'):
        folder = self.game / 'Assets' / 'Editor'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding='utf-8')

    def test_clip_request_and_state(self):
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        request = self.requests[0]
        self.assertEqual({k: request[k] for k in ('scene', 'camera', 'seconds', 'demoMenu', 'hideUi')},
                         {'scene': '', 'camera': 'game', 'seconds': 8, 'demoMenu': '', 'hideUi': True})
        self.assertEqual(Path(request['output']).parent, self.studio.root / 'home' / self.sid)
        clip = self.studio.home.state()['game']['clip']
        self.assertTrue(clip['url'].startswith(f'/api/series/{self.sid}/home-clip?v='))
        self.assertEqual((clip['uiHidden'], clip['demoMenu']), (True, ''))
        self.assertTrue(clip['capturedAt'])
        self.assertTrue(self.studio.home.clip_path(self.sid).is_file())

    def test_clip_refused_before_start(self):
        cases = [('package', '이 게임에는 아직 촬영 도구가 없어요'), ('closed', '유니티에서 게임을 열어 주세요'),
                 ('busy', '지금은 다른 촬영 중이에요'), ('gone', '게임 폴더를 찾지 못했어요')]
        for case, message in cases:
            with self.subTest(case), self.broken(case):
                with self.assertRaisesRegex(Invalid, message):
                    self.studio.home.start_clip({'seriesId': self.sid})
        with self.assertRaises(Invalid):
            self.studio.home.start_clip({'seriesId': 'nobody'})
        self.assertEqual(self.requests, [])

    def test_refusals_come_in_a_fixed_order(self):
        order = [('gone', '게임 폴더를 찾지 못했어요'), ('package', '이 게임에는 아직 촬영 도구가 없어요'),
                 ('closed', '유니티에서 게임을 열어 주세요'), ('busy', '지금은 다른 촬영 중이에요')]
        for first in range(len(order)):
            with self.subTest(order[first][0]), ExitStack() as stack:
                for case, _ in reversed(order[first:]):         # 'gone' last: it moves the folder the package sits in
                    stack.enter_context(self.broken(case))
                with self.assertRaisesRegex(Invalid, order[first][1]):
                    self.studio.home.start_clip({'seriesId': self.sid})

    def test_failed_capture_keeps_previous_clip(self):
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        before = self.studio.home.state()['game']['clip']
        self.ok = False
        failed = self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'], 'failed')
        self.assertEqual(failed['error'], '녹화가 멈췄어요.')
        self.assertEqual(self.studio.home.state()['game']['clip'], before)
        self.assertEqual(len(list((self.studio.root / 'home' / self.sid).glob('clip-*.mp4'))), 1)
        self.assertTrue(self.studio.home.clip_path(self.sid).is_file())

    def test_failed_capture_says_why(self):
        """The TV shows an error's first sentence, so Unity's reason comes first; the plain sentence is for no reason."""
        reason = '유니티에 저장하지 않은 씬 변경이 있어 촬영을 멈췄어요. 저장한 뒤 다시 요청해 주세요.'
        self.ok = False
        for error, expected in ((reason, reason), (None, '내 게임을 찍지 못했어요.'), ('', '내 게임을 찍지 못했어요.')):
            self.result_extra = {'error': error}
            failed = self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'], 'failed')
            self.assertEqual(failed['error'], expected)
        self.studio.home.tools.wait = lambda *a, **k: {'ok': True}     # Unity says done, but no file is there
        failed = self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'], 'failed')
        self.assertEqual(failed['error'], '내 게임을 찍지 못했어요.')

    def test_locked_old_clip_does_not_fail_swap(self):             # Review Focus 3
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        old = self.studio.home.clip_path(self.sid)
        with self.locked(old):
            self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
            if os.name == 'nt':
                self.assertTrue(old.is_file())                      # the lock was real: the old file could not go
        self.assertNotEqual(self.studio.home.clip_path(self.sid), old)
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        self.assertEqual(len(list((self.studio.root / 'home' / self.sid).glob('clip-*.mp4'))), 1)   # cleared once it is free

    def test_adopt_hangs_a_copy_and_clears_the_clip_before(self):
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        source = self.root / 'scene.mp4'
        source.write_bytes(b'scene clip')
        self.assertIs(self.studio.home.adopt(self.sid, str(source), '하이작/첫 결투/자동 시연/기둥'), True)
        clip = self.studio.home.state()['game']['clip']
        self.assertEqual((clip['uiHidden'], clip['demoMenu']), (True, '하이작/첫 결투/자동 시연/기둥'))
        self.assertTrue(clip['capturedAt'])
        self.assertEqual(self.studio.home.clip_path(self.sid).read_bytes(), b'scene clip')
        self.assertTrue(source.is_file())                                           # a copy: the episode keeps its file
        self.assertEqual(len(list((self.studio.root / 'home' / self.sid).glob('clip-*.mp4'))), 1)
        self.assertEqual(len(self.requests), 1)                                     # nothing new is filmed

    def test_adopt_never_raises_and_keeps_the_clip_before(self):
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        before = self.studio.home.state()['game']['clip']
        for source in (str(self.root / 'nothing.mp4'), str(self.root), None, 7):
            self.assertIs(self.studio.home.adopt(self.sid, source), False, source)
        self.assertIs(self.studio.home.adopt('../outside', str(self.studio.home.clip_path(self.sid))), False)
        source = self.root / 'scene.mp4'
        source.write_bytes(b'scene clip')
        with patch('studio.home.atomic_json', side_effect=OSError('disk full')):    # copied, but its record cannot be written
            self.assertIs(self.studio.home.adopt(self.sid, str(source)), False)
        self.assertEqual(self.studio.home.state()['game']['clip'], before)
        self.assertEqual(len(list((self.studio.root / 'home' / self.sid).glob('clip-*.mp4'))), 1)
        self.assertFalse((self.studio.root / 'outside').exists())

    def test_adopt_then_next_demo_goes_on_from_the_adopted_one(self):
        self.write_cs('[MenuItem("하이작/첫 결투/자동 시연/공격만 하기")] static void A() {}\n'
                      '[MenuItem("하이작/첫 결투/자동 시연/막기만 하기")] static void B() {}')
        self.record_demos([('2026-11-02T16:20:00', '하이작/첫 결투/자동 시연/막기만 하기'),
                           ('2026-11-02T16:08:00', '하이작/첫 결투/자동 시연/공격만 하기')])
        source = self.root / 'scene.mp4'
        source.write_bytes(b'scene clip')
        self.assertIs(self.studio.home.adopt(self.sid, str(source), '하이작/첫 결투/자동 시연/막기만 하기'), True)
        self.done(self.studio.home.start_clip({'seriesId': self.sid, 'next': True})['job'])
        self.assertEqual(self.requests[-1]['demoMenu'], '하이작/첫 결투/자동 시연/공격만 하기')

    def test_demo_menus_newest_existing_first(self):               # Review Focus 5
        self.record_demos([('2026-11-02T16:30:00', '하이작/없어진 시연'), ('2026-11-02T16:20:00', 'Tools/Quit'),
                           ('2026-11-02T16:08:00', '하이작/첫 결투/자동 시연/공격만 하기'),
                           ('2026-11-02T16:01:00', '하이작/첫 결투/자동 시연/회피 후 반격')])
        other = self.studio.series.create({'name': '다른 시리즈'})['id']
        self.studio.series.activate(self.sid)
        self.record_demos([('2026-11-03T09:00:00', '하이작/첫 결투/자동 시연/회피 후 반격')], other)   # 다른 시리즈의 기록은 쓰지 않는다
        self.write_cs('[MenuItem("Tools/Quit")] [MenuItem("하이작/첫 결투/자동 시연/공격만 하기")] '
                      '[MenuItem("하이작/첫 결투/자동 시연/회피 후 반격")]')
        self.write_cs('[MenuItem("하이작/없어진 시연")]', 'Demos.cs.bak')                               # .cs 파일만 본다
        for data, expected in (({}, '공격만 하기'), ({'next': True}, '회피 후 반격'), ({'next': True}, '공격만 하기'),
                               ({}, '공격만 하기')):
            self.done(self.studio.home.start_clip({'seriesId': self.sid, **data})['job'])
            self.assertTrue(self.requests[-1]['demoMenu'].endswith(expected), self.requests[-1]['demoMenu'])

    def test_recorded_menus_keep_only_what_a_capture_accepts(self):
        menus = ['하이작/가', 7, None, 'Tools/Quit', '하이작/' + 'x' * 120, '하이작/줄\n바꿈', '하이작/나', '하이작/가']
        scenes = {str(i): {'demoMenu': menu, 'finishedAt': f'2026-11-0{i + 1}'} for i, menu in enumerate(menus)}
        episode = {'production': {'scenes': scenes}}
        self.assertEqual(recorded_demo_menus([episode, {}]), ['하이작/가', '하이작/나'])

    def test_pick_demo(self):
        self.assertEqual([pick_demo([], 'x', True), pick_demo(['a', 'b'], '', False), pick_demo(['a', 'b'], 'a', True),
                          pick_demo(['a', 'b'], 'b', True), pick_demo(['a', 'b'], 'gone', True)], ['', 'a', 'b', 'a', 'a'])

    def test_state_follows_running_job_and_never_starts_one(self):   # Review Focus 2
        self.studio.home.state()
        self.assertEqual(self.requests, [])
        self.gate = threading.Event()
        job = self.studio.home.start_clip({'seriesId': self.sid})['job']
        self.assertEqual(self.studio.home.state()['game']['job']['id'], job['id'])
        self.gate.set()
        self.done(job)
        self.assertIsNone(self.studio.home.state()['game']['job'])
        self.assertEqual(len(self.requests), 1)

    def test_clip_record_cannot_point_outside_its_folder(self):
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        folder = self.studio.root / 'home' / self.sid
        (self.root / 'secret.mp4').write_bytes(b'x')
        for name in ('../../../secret.mp4', str(self.root / 'secret.mp4'), 'clip.json', 7):
            (folder / 'clip.json').write_text(json.dumps({'file': name}), encoding='utf-8')
            self.assertIsNone(self.studio.home.state()['game']['clip'], name)
            with self.assertRaises(Invalid, msg=name):
                self.studio.home.clip_path(self.sid)

    def test_after_footage_does_nothing_without_a_game(self):
        said = []
        plain = self.studio.series.create({'name': '수업 기록'})['id']
        for project in ({'seriesId': plain}, {'seriesId': 'nobody'}):
            self.studio.home.after_footage(project, lambda fraction, message: said.append(message), threading.Event())
        with self.broken('gone'):
            self.studio.home.after_footage({'seriesId': self.sid}, lambda fraction, message: said.append(message), threading.Event())
        self.assertEqual((said, self.requests), ([], []))
        self.assertFalse((self.studio.root / 'home').exists())

    def test_old_package_result_still_shows(self):
        self.result_extra = {}                                     # uiHidden이 없는 결과
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        self.assertIs(self.studio.home.state()['game']['clip']['uiHidden'], False)

    def test_unity_home_unchanged(self):
        """A Unity series' home only gains its kind; the clip still goes through Unity and never through the runner."""
        self.studio.home.tools.film = lambda *a, **k: self.fail('유니티 시리즈가 러너로 찍었다')
        self.studio.home.tools.play = lambda *a, **k: self.fail('유니티 시리즈가 해보기 창을 열었다')
        self.assertEqual(self.studio.home.state()['game'],
                         {'seriesId': self.sid, 'kind': 'unity', 'folderOk': True, 'packageOk': True, 'clip': None, 'job': None})
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        self.assertEqual(len(self.requests), 1)
        with self.assertRaises(Invalid):
            self.studio.home.play(self.sid, {})


class FakeWindow:
    """A play window that stays open until closed."""
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code


class PythonHomeTest(Base):
    def setUp(self):
        super().setUp()
        self.sid = self.studio.series.create({'name': '점프 게임', 'gameKind': 'python'})['id']
        self.folder = game_folder(self.studio.root, self.sid)
        self.films, self.plays, self.ok = [], [], True
        never = lambda *a, **k: self.fail('파이썬 시리즈가 유니티를 불렀다')
        self.studio.home.tools = HomeTools(submit_capture=never, wait=never, editor_open=never, film=self.film, play=self.play)

    def film(self, folder, output, ffmpeg, scene=None, seconds=8, seed=0, cancel=None):
        self.films.append({'folder': Path(folder), 'ffmpeg': ffmpeg, 'scene': scene, 'seconds': seconds, 'seed': seed})
        if not self.ok:
            return {'ok': False, 'error': 'crashed', 'output': ''}
        Path(output).write_bytes(b'py clip')
        return {'ok': True, 'output': str(output), 'frames': 480}

    def play(self, folder, scene=None, seed=0):
        self.plays.append({'folder': Path(folder), 'scene': scene, 'seed': seed})
        return FakeWindow()

    def make_game(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / 'game.py').write_text('TITLE = "점프"\n', encoding='utf-8')

    def done(self, job, status='succeeded'):
        return ClipTest.done(self, job, status)

    def test_python_home_state(self):
        expected = {'seriesId': self.sid, 'kind': 'python', 'hasGame': False, 'folderOk': True, 'packageOk': True,
                    'clip': None, 'job': None}
        self.assertEqual(self.studio.home.state()['game'], expected)
        self.make_game()
        self.assertEqual(self.studio.home.state()['game'], {**expected, 'hasGame': True})

    def test_python_clip_needs_a_game(self):
        with self.assertRaisesRegex(Invalid, '아직 만든 게임이 없어요'):
            self.studio.home.start_clip({'seriesId': self.sid})
        self.make_game()
        release = threading.Event()
        other = self.studio.jobs.submit('production-start', lambda progress, cancel: release.wait(5), 'p1', 'game')
        try:
            with self.assertRaisesRegex(Invalid, '지금은 다른 촬영 중이에요'):
                self.studio.home.start_clip({'seriesId': self.sid})
        finally:
            release.set()
            self.done(other)
        self.assertEqual(self.films, [])

    def test_python_clip_films_with_runner(self):
        self.make_game()
        self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'])
        self.assertEqual(self.films, [{'folder': self.folder, 'ffmpeg': self.studio.media.ffmpeg, 'scene': None, 'seconds': 8,
                                       'seed': 0}])
        clip = self.studio.home.state()['game']['clip']
        self.assertEqual((clip['uiHidden'], clip['demoMenu']), (False, ''))
        self.assertEqual(self.studio.home.clip_path(self.sid).read_bytes(), b'py clip')
        self.ok = False
        failed = self.done(self.studio.home.start_clip({'seriesId': self.sid})['job'], 'failed')
        self.assertEqual(failed['error'], '내 게임을 찍지 못했어요.')
        self.assertEqual(self.studio.home.clip_path(self.sid).read_bytes(), b'py clip')      # the clip before stays

    def test_play_refuses_without_game_and_twice(self):
        with self.assertRaisesRegex(Invalid, '아직 만든 게임이 없어요'):
            self.studio.home.play(self.sid, {})
        self.make_game()
        self.assertEqual(self.studio.home.play(self.sid, {}), {'ok': True})
        with self.assertRaisesRegex(Invalid, '게임 창이 이미 열려 있어요'):
            self.studio.home.play(self.sid, {})
        self.studio.home.window.code = 0                                    # the player closed the window
        self.assertEqual(self.studio.home.play(self.sid, {}), {'ok': True})
        self.assertEqual(self.plays, [{'folder': self.folder, 'scene': None, 'seed': 0}] * 2)
        plain = self.studio.series.create({'name': '수업 기록'})['id']
        for series_id in (plain, 'nobody'):
            with self.assertRaises(Invalid, msg=series_id):
                self.studio.home.play(series_id, {})
        self.assertEqual(len(self.plays), 2)

    def test_play_passes_scene_payload(self):
        self.make_game()
        pid = self.studio.new_project('편', 'script', self.sid)['id']
        scenes = [{**DEFAULT_SCENE, 'id': 's1', 'title': '시작', 'cuts': []},
                  {**DEFAULT_SCENE, 'id': 's2', 'title': '점프', 'cuts': [{'id': 'c1', 'source': 'demo', 'content': '높이 뛴다'}]}]
        self.studio.store.mutate(pid, lambda p: p.update(scenes=scenes, production={'scenes': {'s2': {'demoSeconds': 12}}}))
        self.studio.home.play(self.sid, {'projectId': pid, 'sceneId': 's2'})
        self.assertEqual(self.plays[-1]['scene'], {'number': 2, 'title': '점프', 'show': '높이 뛴다', 'seconds': 12})
        self.assertEqual(self.plays[-1]['seed'], 2)                          # the seed the scene was filmed with
        self.studio.home.window.code = 0
        other = self.studio.series.create({'name': '다른 게임', 'gameKind': 'python'})['id']
        stranger = self.studio.new_project('남의 편', 'script', other)['id']
        for data in ({'projectId': pid, 'sceneId': 'gone'}, {'projectId': stranger, 'sceneId': 's1'}):
            with self.assertRaises(Invalid, msg=data):
                self.studio.home.play(self.sid, data)
        self.assertEqual(len(self.plays), 1)


if __name__ == '__main__':
    unittest.main()
