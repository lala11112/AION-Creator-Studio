import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studio import unity_project
from studio.gamegit import head, is_clean
from studio.store import Invalid


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, encoding='utf-8',
                          check=True).stdout.strip()


class UnityProjectTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / '달빛 점프'
        (self.game / 'Packages').mkdir(parents=True)
        (self.game / 'Assets').mkdir()
        (self.game / 'ProjectSettings').mkdir()
        (self.game / 'Library').mkdir()
        (self.game / 'Library' / 'cache.bin').write_bytes(b'x' * 10)
        self.manifest = self.game / 'Packages' / 'manifest.json'
        self.manifest.write_text(json.dumps({'dependencies': {'com.unity.inputsystem': '1.20.0', 'com.unity.pipeline': '1.0.1'}}),
                                 encoding='utf-8')
        # This PC's own git settings are never read or needed: a beginner's git knows no name.
        empty = self.root / 'no-git-config'
        empty.write_text('', encoding='utf-8')
        patched = mock.patch.dict(os.environ, {'GIT_CONFIG_GLOBAL': str(empty), 'GIT_CONFIG_NOSYSTEM': '1'})
        patched.start()
        self.addCleanup(patched.stop)

    def editor(self, version='5.1.7'):
        """A stand-in Editor folder that carries a Recorder inside itself, as a real one does."""
        listed = self.root / 'Unity' / 'Editor' / 'Data' / 'Resources' / 'PackageManager' / 'Editor' / 'manifest.json'
        listed.parent.mkdir(parents=True, exist_ok=True)
        packages = {'com.unity.recorder': {'version': version, 'mustBeBundled': True}} if version else {}
        listed.write_text(json.dumps({'packages': packages}), encoding='utf-8')
        return self.root / 'Unity' / 'Editor' / 'Unity.exe'

    # ---- packages ----

    def test_the_recorder_version_is_the_one_the_editor_carries(self):
        self.assertEqual(unity_project.recorder_version(self.editor()), '5.1.7')
        self.assertIsNone(unity_project.recorder_version(self.editor(version=None)))
        self.assertIsNone(unity_project.recorder_version(self.root / 'nowhere' / 'Unity.exe'))

    def test_recorder_is_listed_once_and_the_other_packages_stay(self):
        self.assertTrue(unity_project.add_recorder(self.game, self.editor()))
        wanted = json.loads(self.manifest.read_text(encoding='utf-8'))['dependencies']
        self.assertEqual(wanted, {'com.unity.inputsystem': '1.20.0', 'com.unity.pipeline': '1.0.1', 'com.unity.recorder': '5.1.7'})
        before = self.manifest.read_text(encoding='utf-8')
        self.assertTrue(unity_project.add_recorder(self.game, self.editor(version='9.9.9')))   # already listed: left as it is
        self.assertEqual(self.manifest.read_text(encoding='utf-8'), before)
        self.assertTrue(unity_project.has_package(self.game, 'com.unity.recorder'))

    def test_recorder_is_not_listed_without_an_editor_that_carries_it(self):
        self.assertFalse(unity_project.add_recorder(self.game, None))
        self.assertFalse(unity_project.add_recorder(self.game, self.editor(version=None)))
        self.assertFalse(unity_project.add_recorder(self.root / 'nowhere', self.editor()))
        self.assertNotIn('recorder', self.manifest.read_text(encoding='utf-8'))

    # ---- code, tests and notes ----

    def test_the_project_gets_code_and_test_folders_and_notes(self):
        written = unity_project.scaffold(self.game, '달빛 점프', made='유니티 6000.3.22f1')
        self.assertEqual(set(written), {'.gitignore', 'ttalkkak-pd.json', 'AGENTS.md', 'Docs/PROJECT_STATUS.md',
                                        'Assets/Scripts/Game.asmdef', 'Assets/Scripts/GameInfo.cs',
                                        'Assets/Tests/EditMode/Tests.EditMode.asmdef', 'Assets/Tests/EditMode/EditModeSmokeTests.cs',
                                        'Assets/Tests/PlayMode/Tests.PlayMode.asmdef', 'Assets/Tests/PlayMode/PlayModeSmokeTests.cs'})
        game = json.loads((self.game / 'Assets/Scripts/Game.asmdef').read_text(encoding='utf-8'))
        # Only assemblies of packages the project has: here the input system, not the UI or the camera package.
        self.assertEqual((game['name'], game['references'], game['autoReferenced']), ('Game', ['Unity.InputSystem'], True))
        edit = json.loads((self.game / 'Assets/Tests/EditMode/Tests.EditMode.asmdef').read_text(encoding='utf-8'))
        play = json.loads((self.game / 'Assets/Tests/PlayMode/Tests.PlayMode.asmdef').read_text(encoding='utf-8'))
        self.assertEqual((edit['includePlatforms'], play['includePlatforms']), (['Editor'], []))
        for tests in (edit, play):
            self.assertIn('Game', tests['references'])
            self.assertEqual((tests['precompiledReferences'], tests['defineConstraints'], tests['overrideReferences']),
                             (['nunit.framework.dll'], ['UNITY_INCLUDE_TESTS'], True))
        self.assertIn('public const string Title = "달빛 점프";', (self.game / 'Assets/Scripts/GameInfo.cs').read_text(encoding='utf-8'))
        notes = (self.game / 'AGENTS.md').read_text(encoding='utf-8')
        for said in ('달빛 점프', 'Assets/Scripts', 'Game.asmdef', '[MenuItem("딸깍/', 'Docs/PROJECT_STATUS.md'):
            self.assertIn(said, notes)
        self.assertIn('유니티 6000.3.22f1', (self.game / 'Docs/PROJECT_STATUS.md').read_text(encoding='utf-8'))
        self.assertTrue(unity_project.made_by_app(self.game))

    def test_what_is_already_there_is_never_written_over(self):
        (self.game / 'AGENTS.md').write_text('내가 쓴 안내', encoding='utf-8')
        (self.game / '.gitignore').write_text('mine\n', encoding='utf-8')
        written = unity_project.scaffold(self.game, '달빛 점프')
        self.assertNotIn('AGENTS.md', written)
        self.assertNotIn('.gitignore', written)
        self.assertEqual((self.game / 'AGENTS.md').read_text(encoding='utf-8'), '내가 쓴 안내')
        self.assertEqual(unity_project.scaffold(self.game, '달빛 점프'), [])   # a second time writes nothing

    # ---- git ----

    def test_a_new_project_becomes_a_repository_the_app_keeps(self):
        done = unity_project.prepare(self.game, '달빛 점프', editor=self.editor(), made='유니티 6000.3.22f1')
        self.assertEqual((done['recorder'], done['git'], len(done['files'])), (True, True, 10))
        self.assertTrue(unity_project.is_repo(self.game))
        self.assertTrue(unity_project.managed(self.game))
        self.assertTrue(is_clean(self.game))
        self.assertEqual(git(self.game, 'log', '--format=%s'), unity_project.FIRST_COMMIT)
        kept = git(self.game, 'ls-files').splitlines()
        self.assertIn('Packages/manifest.json', kept)
        self.assertIn('AGENTS.md', kept)
        self.assertFalse(any(name.startswith('Library/') for name in kept))   # what Unity makes again is not kept
        # A git that knows no user still commits: the app's own name, in this repository only.
        self.assertEqual(git(self.game, 'config', '--local', 'user.name'), '딸깍 PD')

    def test_a_user_git_already_knows_keeps_their_name(self):
        known = self.root / 'user-git-config'
        known.write_text('[user]\n\tname = 별바람\n\temail = me@example.invalid\n', encoding='utf-8')
        with mock.patch.dict(os.environ, {'GIT_CONFIG_GLOBAL': str(known)}):
            unity_project.scaffold(self.game, '달빛 점프')
            unity_project.init_repo(self.game)
            self.assertEqual(git(self.game, 'log', '--format=%an'), '별바람')
            self.assertEqual(subprocess.run(['git', '-C', str(self.game), 'config', '--local', 'user.name'], capture_output=True).returncode, 1)

    def test_without_git_the_project_still_stands(self):
        with mock.patch.object(unity_project, '_git', lambda game, *args: None):
            done = unity_project.prepare(self.game, '달빛 점프', editor=self.editor())
            with self.assertRaises(Invalid) as raised:
                unity_project.init_repo(self.game)
        self.assertEqual((done['git'], done['recorder'], len(done['files'])), (False, True, 10))
        self.assertIn('git이 설치돼 있는지', str(raised.exception))
        # git came later (the setup sheet installed it): the first scene's start makes the repository.
        self.assertEqual(unity_project.ready_repo(self.game), 'made')
        self.assertTrue(unity_project.managed(self.game))

    def test_what_the_user_changed_by_hand_is_committed_before_a_scene_starts(self):
        unity_project.prepare(self.game, '달빛 점프', editor=self.editor())
        first = head(self.game)
        self.assertIsNone(unity_project.ready_repo(self.game))   # nothing to keep
        (self.game / 'Assets' / 'Scene.unity').write_text('moved by hand', encoding='utf-8')
        (self.game / 'Packages' / 'packages-lock.json').write_text('{}', encoding='utf-8')   # Unity's own, after the first open
        self.assertEqual(unity_project.ready_repo(self.game), 'kept')
        self.assertTrue(is_clean(self.game))
        self.assertNotEqual(head(self.game), first)
        self.assertEqual(git(self.game, 'log', '-1', '--format=%s'), unity_project.KEPT_COMMIT)

    def test_a_repository_of_the_users_own_is_left_alone(self):
        git(self.game, 'init', '-q')
        git(self.game, 'config', 'user.name', 'me')
        git(self.game, 'config', 'user.email', 'me@example.invalid')
        git(self.game, 'add', '-A')
        git(self.game, 'commit', '-q', '-m', 'mine')
        mine = head(self.game)
        (self.game / 'Assets' / 'work.txt').write_text('in progress', encoding='utf-8')
        self.assertFalse(unity_project.managed(self.game))
        self.assertIsNone(unity_project.ready_repo(self.game))
        self.assertEqual((head(self.game), is_clean(self.game)), (mine, False))
        unity_project.init_repo(self.game)   # already a repository: nothing happens
        self.assertFalse(unity_project.managed(self.game))

    def test_a_folder_the_app_did_not_make_never_becomes_a_repository(self):
        self.assertIsNone(unity_project.ready_repo(self.game))
        self.assertFalse((self.game / '.git').exists())


if __name__ == '__main__':
    unittest.main()
