import io
import json
import tempfile
import unittest
from pathlib import Path

from studio.store import ProjectStore, Conflict, Invalid


class StoreTests(unittest.TestCase):
    def setUp(self):
        (Path(__file__).resolve().parents[1] / '.runtime').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.runtime')
        self.store = ProjectStore(Path(self.temp.name))
        self.project = self.store.create('한 장면', 'script')

    def tearDown(self):
        self.temp.cleanup()

    def test_concurrent_edit_is_rejected_and_original_script_survives(self):
        first = self.store.get(self.project['id'])
        first['scenes'] = [{'id': 'scene-1', 'script': '', 'duration': 5, 'included': True}]
        saved = self.store.save(first['id'], first, first['revision'])
        with self.assertRaises(Conflict):
            self.store.save(first['id'], self.project, first['revision'])
        self.assertEqual(self.store.get(first['id'])['scenes'][0]['script'], '')
        self.assertGreater(saved['revision'], first['revision'])

    def test_assets_are_copied_and_cannot_be_repointed_by_project_save(self):
        original = Path(self.temp.name) / 'source.png'
        original.write_bytes(b'png source test')
        asset, project = self.store.import_asset(self.project['id'], original)
        original.write_bytes(b'changed source')
        self.assertEqual(self.store.resolve_asset(project['id'], asset['id']).read_bytes(), b'png source test')
        project['assets'][0]['relativePath'] = '../../source.png'
        saved = self.store.save(project['id'], project, project['revision'])
        self.assertNotIn('..', saved['assets'][0]['relativePath'])
        with self.assertRaises(Invalid):
            self.store.resolve_asset('../other', asset['id'])

    def test_incomplete_stream_is_not_added(self):
        with self.assertRaises(Invalid):
            self.store.add_stream(self.project['id'], 'bad.mp4', 'video', io.BytesIO(b'ab'), 30)
        self.assertEqual(self.store.get(self.project['id'])['assets'], [])

    def test_corrupt_current_recovers_previous_complete_revision(self):
        p = self.project.copy()
        p['title'] = 'second title'
        self.store.save(p['id'], p, p['revision'])
        path = self.store.project_dir(p['id']) / 'project.json'
        path.write_text('{broken', encoding='utf-8')
        recovered = self.store.get(p['id'])
        self.assertEqual(recovered['title'], '한 장면')
        self.assertTrue(recovered.get('recoveryNotice'))

    def test_missing_reference_and_nonfinite_duration_rejected(self):
        p = self.project.copy()
        p['scenes'] = [{'id': 's', 'duration': float('nan')}]
        with self.assertRaises(Invalid):
            self.store.save(p['id'], p, p['revision'])
        p['scenes'] = [{'id': 's', 'duration': 3, 'videoAssetId': 'missing'}]
        with self.assertRaises(Invalid):
            self.store.save(p['id'], p, p['revision'])

    def test_style_examples_are_reusable_across_projects_without_source_link(self):
        reference = self.store.add_style_reference('shot.png', io.BytesIO(b'reference'), 9)
        style = self.store.add_style('차분한 개발 과정', {'cutNotes': '실패와 성공을 같은 구도로 비교', 'referenceImages': [reference]})
        duplicate = self.store.add_style('비교 실험용 복사', style['style'])
        self.assertNotEqual(style['id'], duplicate['id'])
        self.assertEqual(self.store.resolve_style_reference(duplicate['style']['referenceImages'][0]['id']).read_bytes(), b'reference')


if __name__ == '__main__':
    unittest.main()
