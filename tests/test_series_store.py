import json
import tempfile
import unittest
from pathlib import Path

from studio.series_store import GAME_KINDS, LEGACY_NAME, SeriesStore, game_kind
from studio.store import Invalid


class SeriesStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_fresh_install_starts_without_series(self):
        store = SeriesStore(self.root)
        self.assertEqual(store.state(), {'activeId': None, 'defaultId': None, 'items': []})
        self.assertIsNone(store.active())
        self.assertIsNone(store.of_project({'id': 'p'}))

    def test_earlier_game_settings_become_the_game_series(self):
        store = SeriesStore(self.root, {'gameProjectPath': 'C:/Haijak/Game', 'styleDocPath': 'C:/style.md',
                                        'mediaRoot': 'D:/Media', 'obsScene': 'AION 개발 녹화', 'provider': 'codex'})
        series = store.active()
        self.assertEqual(series['name'], LEGACY_NAME)
        self.assertEqual((series['gameProjectPath'], series['styleDocPath'], series['mediaRoot'], series['obsScene']),
                         ('C:/Haijak/Game', 'C:/style.md', 'D:/Media', 'AION 개발 녹화'))
        self.assertEqual(series['creatorName'], '하이작')
        # Episodes from before series (no seriesId) belong to it.
        self.assertEqual(store.of_project({'id': 'old'})['id'], series['id'])

    def test_earlier_episodes_alone_also_make_the_game_series(self):
        store = SeriesStore(self.root, {}, has_projects=lambda: True)
        self.assertEqual(store.active()['name'], LEGACY_NAME)

    def test_migration_runs_once(self):
        SeriesStore(self.root, {'gameProjectPath': 'C:/g'})
        again = SeriesStore(self.root, {'gameProjectPath': 'C:/other'})
        self.assertEqual(len(again.state()['items']), 1)
        self.assertEqual(again.active()['gameProjectPath'], 'C:/g')

    def test_create_update_and_activate(self):
        store = SeriesStore(self.root)
        first = store.create({'name': ' 수업 기록 ', 'description': '다른 PC에서 녹화한 수업', 'materialsPath': str(self.root)})
        self.assertEqual(first['name'], '수업 기록')
        self.assertEqual(first['creatorName'], '하이작')
        self.assertEqual(store.state()['defaultId'], first['id'])
        second = store.create({'name': '브이로그', 'creatorName': '민지'})
        self.assertEqual(store.active()['id'], second['id'])  # a new series becomes the one in use
        self.assertEqual(store.state()['defaultId'], first['id'])
        updated = store.update(first['id'], {'description': '바뀐 설명', 'gameProjectPath': ''})
        self.assertEqual((updated['description'], updated['createdAt']), ('바뀐 설명', first['createdAt']))
        self.assertEqual(store.activate(first['id'])['activeId'], first['id'])
        self.assertEqual(store.of_project({'seriesId': second['id']})['creatorName'], '민지')
        with self.assertRaises(Invalid):
            store.activate('nope')

    def test_rejects_bad_values(self):
        store = SeriesStore(self.root)
        store.create({'name': '하나'})
        bad = [{'name': ''}, {'name': '가' * 41}, {'name': '둘', 'creatorName': '[나]'},
               {'name': '둘', 'materialsPath': r'\\nas\share\자료'}, {'name': '둘', 'materialsPath': 'relative/folder'},
               {'name': '둘', 'description': 3}, {'name': '하나'}, 'not a dict']
        for values in bad:
            with self.assertRaises(Invalid, msg=values):
                store.create(values)
        self.assertEqual(len(store.state()['items']), 1)

    def test_game_kind_reads_old_series(self):
        self.assertEqual(game_kind({'name': '옛', 'gameProjectPath': 'C:/Haijak/Game'}), 'unity')
        self.assertEqual(game_kind({'name': '옛', 'gameProjectPath': ''}), '')
        self.assertEqual(game_kind({'name': '옛'}), '')
        self.assertEqual(game_kind(None), '')
        store = SeriesStore(self.root)
        series = store.create({'name': '점프', 'gameKind': 'python'})
        self.assertEqual(game_kind(store.get(series['id'])), 'python')
        self.assertEqual(GAME_KINDS, ('', 'python', 'unity'))

    def test_python_clears_unity_fields(self):
        store = SeriesStore(self.root, {'gameProjectPath': 'C:/Haijak/Game', 'obsScene': 'AION 개발 녹화'})
        series = store.active()
        updated = store.update(series['id'], {'gameKind': 'python'})
        self.assertEqual((updated['gameKind'], updated['gameProjectPath'], updated['obsScene']), ('python', '', ''))
        self.assertEqual(updated['styleDocPath'], series['styleDocPath'])
        self.assertEqual(game_kind(updated), 'python')
        made = store.create({'name': '새 게임', 'gameKind': 'python', 'gameProjectPath': 'C:/g', 'obsScene': 'x'})
        self.assertEqual((made['gameProjectPath'], made['obsScene']), ('', ''))
        back = store.update(made['id'], {'gameKind': 'unity', 'gameProjectPath': 'C:/g'})
        self.assertEqual(game_kind(back), 'unity')

    def test_bad_game_kind_refused(self):
        store = SeriesStore(self.root)
        for kind in ('godot', 3, None, 'Python'):
            with self.assertRaises(Invalid, msg=kind) as caught:
                store.create({'name': '이상한', 'gameKind': kind})
            self.assertEqual(str(caught.exception), '시리즈 종류를 확인해 주세요.')
        self.assertEqual(store.state()['items'], [])

    def test_a_damaged_file_is_kept_aside(self):
        store = SeriesStore(self.root)
        store.create({'name': '하나'})
        (self.root / 'series.json').write_text('{broken', encoding='utf-8')
        self.assertEqual(store.state()['items'], [])
        self.assertEqual(len(list(self.root.glob('series-damaged-*.json'))), 1)
        store.create({'name': '다시'})
        self.assertEqual(json.loads((self.root / 'series.json').read_text(encoding='utf-8'))['items'][0]['name'], '다시')


if __name__ == '__main__':
    unittest.main()
