import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from studio import ai_router, unity_cli
from studio.server import Studio
from studio.store import Invalid

try:
    from ai_fixture import FakeAI
except ImportError:  # run as tests.test_unity_cli
    from tests.ai_fixture import FakeAI


class FakeCodex:
    provider = 'codex'

    def status(self):
        return {'available': True, 'capabilities': {'planning': True}}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False}


READ = {'versions': ['6000.4.0f1', '6000.3.22f1'],
        'templates': {'6000.4.0f1': [('com.unity.template.3d', '3D'), ('com.unity.template.2d', '2D')],
                      '6000.3.22f1': [('com.unity.template.hdrp-blank', '3D HDRP'), ('com.unity.template.urp-blank', '3D URP'),
                                      ('com.unity.template.universal-2d', 'Universal 2D'), ('com.example.mine', 'My Starter')]}}


class Runner:
    """unity_cli.RUNNER: the Unity CLI is never started. A create makes the folder a Unity project has, unless `broken`."""

    def __init__(self, read=READ):
        self.read, self.made, self.broken, self.hold = read, [], False, None

    def options(self):
        return self.read

    def create(self, target, version, template, progress, cancel):
        self.made.append((str(target), version, template))
        progress(.5, '만드는 중')
        (target / 'Library').mkdir(parents=True)
        if self.hold is not None:
            self.hold.wait(5)
        if cancel.is_set():
            raise Invalid(unity_cli.STOPPED)
        if self.broken:
            return
        (target / 'Assets').mkdir()
        (target / 'ProjectSettings').mkdir()


class Proc:
    """A Popen stand-in that ends after `polls` looks: never a real Unity CLI in tests."""

    def __init__(self, polls=1, code=0):
        self.polls, self.returncode, self.code, self.pid = polls, None, code, 0

    def poll(self):
        self.polls -= 1
        if self.polls < 0:
            self.returncode = self.code
        return self.returncode


class UnityCliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        ai_router.FAKE = FakeAI()
        self.addCleanup(setattr, ai_router, 'FAKE', None)
        self.runner = Runner()
        unity_cli.RUNNER = self.runner
        self.addCleanup(setattr, unity_cli, 'RUNNER', None)
        unity_cli._FOLDER_FLAG.clear()
        self.addCleanup(unity_cli._FOLDER_FLAG.clear)
        self.studio = Studio(self.root / 'data', ai=FakeCodex(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.games = self.root / 'games'

    def ask(self, **more):
        return {'name': '달빛 점프', 'version': '6000.3.22f1', 'template': 'com.unity.template.universal-2d',
                'folder': str(self.games), **more}

    def wait(self, job):
        for _ in range(400):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                return state
            time.sleep(.02)
        self.fail('the job did not end')

    # ---- what the screen offers ----

    def test_without_the_unity_cli_nothing_is_offered(self):
        self.runner.read = None
        self.assertEqual(unity_cli.state(self.studio), {'available': False})
        offered = unity_cli.options(self.studio)
        self.assertEqual((offered['available'], offered['versions'], offered['message']), (False, [], unity_cli.NO_CLI))
        with self.assertRaisesRegex(Invalid, '유니티 CLI를 찾지 못했어요'):
            unity_cli.create(self.studio, self.ask())

    def test_a_stand_in_ai_never_reaches_the_real_cli(self):
        unity_cli.RUNNER = None   # the practice server before its own stand-in is set
        with mock.patch.object(unity_cli, 'unity_exe', side_effect=AssertionError('looked for the real CLI')):
            self.assertEqual(unity_cli.state(self.studio), {'available': False})
            self.assertFalse(unity_cli.options(self.studio)['available'])

    def test_the_versions_newest_first_each_with_its_starter_projects(self):
        offered = unity_cli.options(self.studio)
        self.assertEqual((unity_cli.state(self.studio), offered['available'], offered['message']), ({'available': True}, True, ''))
        self.assertEqual([(v['version'], v['label']) for v in offered['versions']],
                         [('6000.4.0f1', 'Unity 6.4'), ('6000.3.22f1', 'Unity 6.3')])
        # 2D, 3D and 3D 고화질 first whatever order Unity listed them in; a template of the user's own keeps its name
        self.assertEqual([(t['id'], t['label'], t['unity']) for t in offered['versions'][1]['templates']],
                         [('com.unity.template.universal-2d', '2D', 'Universal 2D'), ('com.unity.template.urp-blank', '3D', '3D URP'),
                          ('com.unity.template.hdrp-blank', '3D 고화질', '3D HDRP'), ('com.example.mine', 'My Starter', 'My Starter')])
        self.assertEqual([t['label'] for t in offered['versions'][0]['templates']], ['2D', '3D'])
        self.assertTrue(all(t['note'] for t in offered['versions'][0]['templates']))

    def test_an_editor_with_no_installed_template_is_left_out(self):
        self.runner.read = {'versions': ['6000.4.0f1', '2022.3.10f1'], 'templates': {'2022.3.10f1': [('com.unity.template.3d', '3D')]}}
        offered = unity_cli.options(self.studio)
        self.assertEqual([(v['version'], v['label']) for v in offered['versions']], [('2022.3.10f1', 'Unity 2022.3')])
        self.runner.read = {'versions': [], 'templates': {}}
        offered = unity_cli.options(self.studio)
        self.assertEqual((offered['available'], offered['versions'], offered['message']), (True, [], unity_cli.NO_EDITOR))

    def test_version_order_and_labels(self):
        versions = ['2022.3.10f1', '6000.3.9f1', '6000.4.0f1', '6000.3.22f1', '6000.4.0b2']
        self.assertEqual(sorted(versions, key=unity_cli.version_key, reverse=True)[:3], ['6000.4.0f1', '6000.4.0b2', '6000.3.22f1'])
        self.assertEqual([unity_cli.version_label(v) for v in ('6000.0.26f1', '2021.3.5f1', 'odd')], ['Unity 6.0', 'Unity 2021.3', 'Unity'])

    def test_the_folder_offered_is_the_one_used_last_time(self):
        fallback = str(Path.home() / 'Documents' / 'UnityProjects')
        self.assertEqual(unity_cli.options(self.studio)['folder'], fallback)
        self.wait(unity_cli.create(self.studio, self.ask())['job'])
        self.assertEqual(unity_cli.options(self.studio)['folder'], str(self.games))
        # a folder that is gone, or a network share, is not offered again
        (self.studio.root / 'unity-create.json').write_text(json.dumps({'folder': str(self.root / 'gone')}), encoding='utf-8')
        self.assertEqual(unity_cli.options(self.studio)['folder'], fallback)
        (self.studio.root / 'unity-create.json').write_text(json.dumps({'folder': '\\\\host\\share'}), encoding='utf-8')
        self.assertEqual(unity_cli.options(self.studio)['folder'], fallback)

    # ---- the name and the place ----

    def test_a_name_that_cannot_be_a_folder_is_refused(self):
        self.assertEqual(unity_cli.clean_name('  달빛 점프 2  '), '달빛 점프 2')
        self.assertEqual(unity_cli.clean_name('My.Game_v2'), 'My.Game_v2')
        for name, message in ((None, unity_cli.NAME_EMPTY), ('   ', unity_cli.NAME_EMPTY), ('가' * 61, unity_cli.NAME_LONG),
                              ('a/b', unity_cli.NAME_CHARS), ('a\\b', unity_cli.NAME_CHARS), ('what?', unity_cli.NAME_CHARS),
                              ('a\nb', unity_cli.NAME_CHARS), ('..', unity_cli.NAME_EDGE), ('-rf', unity_cli.NAME_EDGE),
                              ('--open', unity_cli.NAME_EDGE), ('game.', unity_cli.NAME_EDGE), ('con', unity_cli.NAME_RESERVED),
                              ('LPT1.game', unity_cli.NAME_RESERVED)):
            with self.subTest(name=name), self.assertRaises(Invalid) as raised:
                unity_cli.clean_name(name)
            self.assertEqual(str(raised.exception), message)

    def test_the_place_is_a_full_path_on_this_pc(self):
        self.assertEqual(unity_cli.clean_folder(f'  {self.games}  '), self.games)   # it may not exist yet
        for path in (None, '', 'games', '\\\\host\\share\\games', '//host/share', 'C:games', 'C:\\a\\b?c', '\\games'):
            with self.subTest(path=path), self.assertRaises(Invalid) as raised:
                unity_cli.clean_folder(path)
            self.assertEqual(str(raised.exception), unity_cli.FOLDER_BAD)
        note = self.root / 'note.txt'
        note.write_text('x', encoding='utf-8')
        with self.assertRaisesRegex(Invalid, '폴더가 아니에요'):
            unity_cli.clean_folder(str(note))

    def test_only_what_was_offered_can_be_asked_for(self):
        for more in ({'version': '2019.4.1f1'}, {'version': None}, {'template': 'com.unity.template.3d'}, {'template': '--open'},
                     {'version': '6000.4.0f1', 'template': 'com.unity.template.universal-2d'}):
            with self.subTest(more=more), self.assertRaises(Invalid) as raised:
                unity_cli.create(self.studio, self.ask(**more))
            self.assertEqual(str(raised.exception), unity_cli.PICK_AGAIN)
        self.assertEqual(self.runner.made, [])
        self.assertFalse(self.games.exists())

    def test_a_name_already_there_is_refused_before_anything_starts(self):
        (self.games / '달빛 점프').mkdir(parents=True)
        (self.games / '달빛 점프' / 'mine.txt').write_text('keep', encoding='utf-8')
        with self.assertRaisesRegex(Invalid, '같은 이름의 폴더가 이미 있어요'):
            unity_cli.create(self.studio, self.ask())
        self.assertEqual(self.runner.made, [])
        self.assertEqual((self.games / '달빛 점프' / 'mine.txt').read_text(encoding='utf-8'), 'keep')

    # ---- making it ----

    def test_the_new_project_becomes_the_series_in_use(self):
        done = self.wait(unity_cli.create(self.studio, self.ask(name=' 달빛 점프 '))['job'])
        target = self.games / '달빛 점프'
        self.assertEqual(done['status'], 'succeeded', done)
        self.assertEqual(self.runner.made, [(str(target), '6000.3.22f1', 'com.unity.template.universal-2d')])
        active = self.studio.series.active()
        self.assertEqual((active['name'], active['gameProjectPath'], done['result']), ('달빛 점프', str(target), {'path': str(target), 'seriesId': active['id']}))
        self.assertEqual(self.studio.home.state()['game']['seriesId'], active['id'])

    def test_a_project_that_was_not_made_leaves_no_folder_and_no_series(self):
        self.runner.broken = True
        done = self.wait(unity_cli.create(self.studio, self.ask())['job'])
        self.assertEqual((done['status'], done['error']), ('failed', unity_cli.FAILED))
        self.assertFalse((self.games / '달빛 점프').exists())   # the half-made folder is gone: the same name works again
        self.assertTrue(self.games.is_dir())
        self.assertEqual(self.studio.series.state()['items'], [])
        self.runner.broken = False
        self.assertEqual(self.wait(unity_cli.create(self.studio, self.ask())['job'])['status'], 'succeeded')

    def test_one_at_a_time_and_stopping_cleans_up(self):
        self.runner.hold = threading.Event()
        job = unity_cli.create(self.studio, self.ask())['job']
        with self.assertRaisesRegex(Invalid, '만드는 중이에요'):
            unity_cli.create(self.studio, self.ask(name='두 번째'))
        self.studio.jobs.cancel(job['id'])
        self.runner.hold.set()
        done = self.wait(job)
        self.assertIn(done['status'], ('cancelled', 'failed'))
        self.assertFalse((self.games / '달빛 점프').exists())
        self.assertEqual(self.studio.series.state()['items'], [])

    # ---- the real command (never run here) ----

    def test_the_command_is_fixed_and_makes_no_cloud_project(self):
        command = unity_cli.create_command(Path('C:/u/unity.exe'), '달빛 점프', '6000.3.22f1', 'com.unity.template.universal-2d', Path('D:/games'))
        self.assertEqual(command, [str(Path('C:/u/unity.exe')), 'projects', 'create', '달빛 점프', '--output-dir', str(Path('D:/games')),
                                   '--editor-version', '6000.3.22f1', '--template', 'com.unity.template.universal-2d', '--no-cloud', '--json'])
        self.assertTrue(all(flag not in command for flag in ('--open', '--install-editor', '--vcs', '--cloud', '--bare')))
        older = unity_cli.create_command(Path('C:/u/unity.exe'), '달빛 점프', '6000.3.22f1', 'com.unity.template.universal-2d', Path('D:/games'), '--path')
        self.assertEqual((older[4], older[:4], older[5:]), ('--path', command[:4], command[5:]))
        env = unity_cli._env()
        self.assertEqual((env['UNITY_NON_INTERACTIVE'], env['UNITY_NO_CLOUD'], env['UNITY_NO_BANNER']), ('1', '1', '1'))

    def test_the_folder_option_is_read_from_the_clis_own_help_once(self):
        asked = []

        def helps(text):
            def run(args, **kwargs):
                asked.append(args)
                return mock.Mock(stdout=text)
            return run
        new, old = Path('C:/new/unity.exe'), Path('C:/old/unity.exe')
        self.assertEqual(unity_cli.folder_flag(new, run=helps(b'  --output-dir <dir>  Parent folder\n  --path <dir>  (deprecated)')), '--output-dir')
        self.assertEqual(unity_cli.folder_flag(old, run=helps(b'  --path <dir>  Parent folder')), '--path')
        self.assertEqual(asked, [[str(new), 'projects', 'create', '--help'], [str(old), 'projects', 'create', '--help']])
        self.assertEqual(unity_cli.folder_flag(new, run=helps(b'')), '--output-dir')   # remembered: not asked again
        self.assertEqual(len(asked), 2)

        def gone(args, **kwargs):
            raise OSError('no such program')
        other = Path('C:/other/unity.exe')
        self.assertEqual(unity_cli.folder_flag(other, run=gone), '--path')
        # A look that failed is not remembered: the next project asks again.
        self.assertEqual(unity_cli.folder_flag(other, run=helps(b'--output-dir')), '--output-dir')

    def test_a_project_without_unitys_pipeline_package_is_given_it(self):
        target = self.root / 'game'
        (target / 'Packages').mkdir(parents=True)
        manifest = target / 'Packages' / 'manifest.json'
        manifest.write_text('{"dependencies": {"com.unity.ugui": "2.0.0"}}', encoding='utf-8')
        ran = []

        def install(args, **kwargs):
            ran.append(args)
            manifest.write_text('{"dependencies": {"com.unity.ugui": "2.0.0", "com.unity.pipeline": "1.0.1"}}', encoding='utf-8')
        self.assertFalse(unity_cli.has_pipeline(target))
        self.assertTrue(unity_cli.ensure_pipeline(Path('C:/u/unity.exe'), target, run=install))
        # --no-skill: only the project is touched, never an AI client's own folders.
        self.assertEqual(ran, [[str(Path('C:/u/unity.exe')), 'pipeline', 'install', '--project-path', str(target), '--no-skill', '--json']])
        # Already there (as the CLI's own create leaves it): nothing is run.
        self.assertTrue(unity_cli.ensure_pipeline(Path('C:/u/unity.exe'), target, run=install))
        self.assertEqual(len(ran), 1)

    def test_a_pipeline_install_that_fails_does_not_fail_the_project(self):
        target = self.root / 'game'
        (target / 'Packages').mkdir(parents=True)
        (target / 'Packages' / 'manifest.json').write_text('{"dependencies": {}}', encoding='utf-8')

        def broken(args, **kwargs):
            raise OSError('no such program')
        self.assertFalse(unity_cli.ensure_pipeline(Path('C:/u/unity.exe'), target, run=broken))
        self.assertFalse(unity_cli.ensure_pipeline(Path('C:/u/unity.exe'), target, run=lambda args, **kwargs: None))
        self.assertFalse(unity_cli.has_pipeline(self.root / 'nowhere'))

    def test_the_cli_is_found_on_the_path_or_where_its_installer_puts_it(self):
        self.assertEqual(unity_cli.unity_exe({}, which=lambda name: 'C:/bin/unity.exe'), Path('C:/bin/unity.exe'))
        self.assertIsNone(unity_cli.unity_exe({}, which=lambda name: None))
        local = self.root / 'local'
        self.assertIsNone(unity_cli.unity_exe({'LOCALAPPDATA': str(local)}, which=lambda name: None))
        (local / 'Unity' / 'bin').mkdir(parents=True)
        (local / 'Unity' / 'bin' / 'unity.exe').write_bytes(b'')
        self.assertEqual(unity_cli.unity_exe({'LOCALAPPDATA': str(local)}, which=lambda name: None), local / 'Unity' / 'bin' / 'unity.exe')

    def test_the_clis_own_error_is_passed_on(self):
        data, said = unity_cli._answer(json.dumps({'success': False, 'data': None, 'errors': [{'code': 'X', 'message': ' 에디터가 없습니다. '}]}))
        self.assertEqual((data, said), (None, '에디터가 없습니다.'))
        self.assertEqual(unity_cli._answer(json.dumps({'success': True, 'data': {'items': []}, 'errors': []})), ({'items': []}, ''))
        self.assertEqual(unity_cli._answer('not json'), (None, ''))
        self.assertEqual(unity_cli._answer('[1]'), (None, ''))

    def test_running_the_cli_waits_for_it_and_reads_its_refusal(self):
        unity_cli.RUNNER = None
        ai_router.FAKE = None
        started = []

        def popen(args, **kwargs):
            started.append((args, kwargs['cwd']))
            kwargs['stdout'].write(json.dumps({'success': False, 'errors': [{'message': '라이선스를 확인하세요'}]}).encode('utf-8'))
            return Proc(polls=2, code=1)
        said = []
        prepared = []
        with mock.patch.object(unity_cli, 'unity_exe', return_value=Path('C:/u/unity.exe')), \
                mock.patch.object(unity_cli, 'folder_flag', lambda exe: '--output-dir'), \
                mock.patch.object(unity_cli, 'ensure_pipeline', lambda exe, target: prepared.append(target)), \
                mock.patch.object(unity_cli.subprocess, 'Popen', popen), mock.patch.object(unity_cli, '_stop_tree', lambda process: None), \
                mock.patch.object(unity_cli.time, 'sleep', lambda seconds: None):
            with self.assertRaises(Invalid) as raised:
                unity_cli._run_cli(self.studio, '달빛 점프', '6000.3.22f1', 'com.unity.template.2d', self.root, lambda f, m: said.append((f, m)), threading.Event())
        self.assertEqual(str(raised.exception), f'{unity_cli.FAILED} 라이선스를 확인하세요')
        self.assertEqual((started[0][0][:6], started[0][1]),
                         ([str(Path('C:/u/unity.exe')), 'projects', 'create', '달빛 점프', '--output-dir', str(self.root)], str(self.root)))
        self.assertTrue(said and all(.1 <= f <= .9 and '달빛 점프' in m for f, m in said))
        self.assertEqual(prepared, [])   # a project that was not made is not prepared

    def test_a_project_that_was_made_is_prepared_for_the_ai(self):
        unity_cli.RUNNER = None
        ai_router.FAKE = None

        def popen(args, **kwargs):
            kwargs['stdout'].write(json.dumps({'success': True, 'data': {}, 'errors': []}).encode('utf-8'))
            return Proc(polls=1, code=0)
        said, prepared = [], []
        with mock.patch.object(unity_cli, 'unity_exe', return_value=Path('C:/u/unity.exe')), \
                mock.patch.object(unity_cli, 'folder_flag', lambda exe: '--path'), \
                mock.patch.object(unity_cli, 'ensure_pipeline', lambda exe, target: prepared.append((exe, target))), \
                mock.patch.object(unity_cli.unity_project, 'prepare', lambda target, name, **more: prepared.append((target, name, more))), \
                mock.patch.dict(unity_cli._CACHE, {'value': {'versions': [], 'templates': {}, 'editors': {'6000.3.22f1': 'D:/Unity/Editor/Unity.exe'}}}), \
                mock.patch.object(unity_cli.subprocess, 'Popen', popen), mock.patch.object(unity_cli, '_stop_tree', lambda process: None), \
                mock.patch.object(unity_cli.time, 'sleep', lambda seconds: None):
            unity_cli._run_cli(self.studio, '달빛 점프', '6000.3.22f1', 'com.unity.template.2d', self.root, lambda f, m: said.append((f, m)), threading.Event())
        # Unity's own package first, then what the flow needs (unity_project.py), told which Editor made the project.
        self.assertEqual(prepared, [(Path('C:/u/unity.exe'), self.root / '달빛 점프'),
                                    (self.root / '달빛 점프', '달빛 점프', {'editor': 'D:/Unity/Editor/Unity.exe', 'made': '유니티 6000.3.22f1'})])
        self.assertEqual(said[-1][0], .92)

    def test_the_listing_reads_only_installed_editors_and_ready_templates(self):
        asked = []
        here = self.root / 'Unity.exe'
        here.write_bytes(b'')

        def ask(exe, *args):
            asked.append(args)
            if args[0] == 'editors':
                return {'items': [{'version': '6000.3.22f1'}, {'version': '6000.4.0f1', 'location': str(here)},
                                  {'version': '6000.5.0f1', 'location': str(self.root / 'unplugged' / 'Unity.exe')},
                                  {'version': 'nonsense; rm'}, 'odd']}
            return {'items': [{'name': 'com.unity.template.3d', 'displayName': '3D', 'status': 'ready'},
                              {'name': 'com.unity.template.vr', 'displayName': 'VR', 'status': 'downloadable'}]}
        with mock.patch.object(unity_cli, '_ask', ask):
            read = unity_cli._read(Path('unity.exe'))
        self.assertEqual(read['versions'], ['6000.4.0f1', '6000.3.22f1'])
        # 6000.5.0f1 is listed by the Hub but its drive is not connected: making a project with it could only fail.
        self.assertEqual(read['editors'], {'6000.4.0f1': str(here), '6000.3.22f1': ''})
        self.assertEqual(read['templates'], {v: [('com.unity.template.3d', '3D')] for v in read['versions']})
        self.assertIn(('editors', '-i'), asked)
        self.assertIn(('templates', '-i', '--editor-version', '6000.4.0f1', '--brief'), asked)


if __name__ == '__main__':
    unittest.main()
