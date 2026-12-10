import io
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from studio import store as store_module
from studio.store import ProjectStore, Conflict, Invalid, atomic_json


class StoreTests(unittest.TestCase):
    def setUp(self):
        (Path(__file__).resolve().parents[1] / '.runtime').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.runtime')
        self.store = ProjectStore(Path(self.temp.name))
        self.project = self.store.create('한 장면', 'script')

    def tearDown(self):
        self.temp.cleanup()

    def test_a_file_someone_is_reading_is_written_a_moment_later(self):
        # Windows refuses to replace a file another program has open; the write waits instead of failing the job.
        path = Path(self.temp.name) / 'jobs-test' / 'one.json'
        atomic_json(path, {'progress': .1})
        real, refused = store_module.os.replace, []

        def busy(source, target):
            if len(refused) < 3:
                refused.append(target)
                raise PermissionError(5, '액세스가 거부되었습니다')
            return real(source, target)

        with mock.patch.object(store_module.os, 'replace', busy), mock.patch.object(store_module, 'REPLACE_PAUSE', 0):
            atomic_json(path, {'progress': .5})
        self.assertEqual((len(refused), json.loads(path.read_text(encoding='utf-8'))), (3, {'progress': .5}))
        with mock.patch.object(store_module.os, 'replace', side_effect=PermissionError(5, '액세스가 거부되었습니다')),                 mock.patch.object(store_module, 'REPLACE_PAUSE', 0), self.assertRaises(PermissionError):
            atomic_json(path, {'progress': .9})   # still refused after the wait: said, not swallowed
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), {'progress': .5})
        self.assertEqual([item.name for item in path.parent.iterdir()], ['one.json'])   # no temporary file left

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

    def test_fx_is_kept_when_the_screen_saves_the_project(self):
        record = {'cues': [{'kind': 'fade_in'}], 'fingerprint': 'a' * 40, 'ai': 'codex', 'pickedAt': '2026-12-07T03:00:00',
                  'lastError': None}
        project = self.store.mutate(self.project['id'], lambda p: p.update(fx=record))
        client = {k: v for k, v in project.items() if k != 'fx'}
        client['title'] = '고친 제목'
        saved = self.store.save(project['id'], client, project['revision'])
        self.assertEqual((saved['fx'], saved['title']), (record, '고친 제목'))
        forged = {**saved, 'fx': {'cues': [{'kind': 'fade_out'}], 'fingerprint': 'b' * 40}}
        saved = self.store.save(project['id'], forged, saved['revision'])
        self.assertEqual(saved['fx'], record)
        fresh = self.store.create('새 편', 'script')
        saved = self.store.save(fresh['id'], {**fresh, 'fx': record}, fresh['revision'])
        self.assertNotIn('fx', saved)  # a project without a record cannot be given one by the screen

    def test_register_export_merges_extra(self):
        exports = self.store.project_dir(self.project['id']) / 'exports'
        exports.mkdir(exist_ok=True)
        (exports / 'a.mp4').write_bytes(b'video')
        (exports / 'b.mp4').write_bytes(b'video')
        plain = self.store.register_export(self.project['id'], exports / 'a.mp4', 3.0, {}, 1)
        extra = {'fx': {'items': [{'at': .15, 'kind': 'sfx', 'label': '삑'}]}}
        with_fx = self.store.register_export(self.project['id'], exports / 'b.mp4', 3.0, {}, 1, extra=extra)
        stored = self.store.get(self.project['id'])['exports']
        self.assertEqual(set(stored[0]), {'id', 'name', 'relativePath', 'createdAt', 'duration', 'validation', 'sourceRevision',
                                          'size', 'aiVideoAssetIds', 'syntheticMedia'})
        self.assertEqual(stored[0], plain)
        self.assertEqual(stored[1]['fx'], extra['fx'])
        self.assertEqual(stored[1], with_fx)

    def test_style_examples_are_reusable_across_projects_without_source_link(self):
        reference = self.store.add_style_reference('shot.png', io.BytesIO(b'reference'), 9)
        style = self.store.add_style('차분한 개발 과정', {'cutNotes': '실패와 성공을 같은 구도로 비교', 'referenceImages': [reference]})
        duplicate = self.store.add_style('비교 실험용 복사', style['style'])
        self.assertNotEqual(style['id'], duplicate['id'])
        self.assertEqual(self.store.resolve_style_reference(duplicate['style']['referenceImages'][0]['id']).read_bytes(), b'reference')


if __name__ == '__main__':
    unittest.main()
