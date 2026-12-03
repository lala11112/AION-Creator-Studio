"""The home screen's engine side: its light state reply, connecting a game, and the clip the home TV plays."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.home import local_dir, series_name
from studio.server import Studio
from studio.store import Invalid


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
        self.assertEqual(state['game'], {'seriesId': sid, 'folderOk': True, 'packageOk': True, 'clip': None, 'job': None})
        self.assertEqual([p['id'] for p in state['projects']], [pid])

    def test_state_without_capture_package(self):
        self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(self.unity_game('G', package=False))})
        game = self.studio.home.state()['game']
        self.assertEqual((game['folderOk'], game['packageOk']), (True, False))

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
                         {'seriesId': sid, 'folderOk': False, 'packageOk': False, 'clip': None, 'job': None})
        # A network path is refused by its spelling alone: opening \host makes Windows sign in to that host.
        with patch.object(Path, 'is_dir', side_effect=AssertionError('네트워크 경로를 열어 봤다')):
            self.assertFalse(local_dir(r'\server\share\game'))
            self.assertFalse(local_dir('//server/share/game'))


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
            self.studio.home.connect({'path': r'\server\share\game'})
        for data in ({}, {'path': None}, {'path': 7}, None):
            with self.assertRaises(Invalid, msg=data):
                self.studio.home.connect(data)
        self.assertEqual(self.studio.series.state()['items'], [])

    def test_series_name_rules(self):                               # Review Focus 4
        cases = [('productName: Haijak Soulslike', set(), 'Haijak Soulslike'),
                 ('PlayerSettings:\n  companyName: Haijak\n  productName: HaijakSoulslikeHome\n  defaultCursor: {fileID: 0}', set(),
                  'HaijakSoulslikeHome'),
                 ('productName: "\uB538\uAE4D \uAC8C\uC784"', set(), '딸깍 게임'),
                 ("productName: 'My Game'", set(), 'My Game'),
                 ('productName: ', set(), 'Folder'),
                 ('companyName: Haijak', set(), 'Folder'),
                 ('productName: ' + 'A' * 50, set(), 'A' * 40),
                 ('productName: ' + 'A' * 50, {'A' * 40}, 'A' * 38 + ' 2'),
                 ('productName: Duel', {'Duel', 'Duel 2'}, 'Duel 3')]
        for i, (line, taken, expected) in enumerate(cases):
            game = self.unity_game(f'{i}/Folder', settings=line)
            self.assertEqual(series_name(game, taken), expected, line)


if __name__ == '__main__':
    unittest.main()
