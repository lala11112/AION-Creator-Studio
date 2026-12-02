import subprocess
import tempfile
import unittest
from pathlib import Path

from studio.store import Invalid
from studio.series import series_context
from studio.server import Studio


def git(cwd, *args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=cwd, check=True,
                   capture_output=True)


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test transport'}


class SeriesContextTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.game = Path(self.temp.name) / 'game'
        (self.game / 'Docs').mkdir(parents=True)
        (self.game / 'Docs' / 'PROJECT_STATUS.md').write_text('# 현재 상태\n\n첫 결투 구현 완료', encoding='utf-8')
        git(self.game, 'init')
        git(self.game, 'add', '.')
        git(self.game, 'commit', '-m', 'first duel')
        (self.game / 'a.txt').write_text('x', encoding='utf-8')
        git(self.game, 'add', '.')
        git(self.game, 'commit', '-m', 'second')
        self.style = Path(self.temp.name) / 'style.md'
        self.style.write_text('반전을 자막으로 먼저 알리지 않는다.', encoding='utf-8')

    def test_reads_status_commits_and_clean(self):
        context = series_context(str(self.game), str(self.style))
        self.assertTrue(context['game']['status'].startswith('# 현재 상태'))
        self.assertEqual(len(context['game']['recentCommits']), 2)
        self.assertIn('second', context['game']['recentCommits'][0])
        self.assertIs(context['game']['dirty'], False)
        self.assertIs(context['game']['isGit'], True)
        self.assertIn('반전을 자막으로', context['style'])
        self.assertEqual(context['warnings'], [])

    def test_dirty_tree_detected(self):
        (self.game / 'a.txt').write_text('changed', encoding='utf-8')
        self.assertIs(series_context(str(self.game), str(self.style))['game']['dirty'], True)

    def test_unset_paths_are_optional(self):
        # A series without a game or a style guide is a normal series, not a broken one.
        context = series_context(None, None)
        self.assertEqual(context['warnings'], [])
        self.assertEqual(context['style'], '')
        self.assertIsNone(context['game']['dirty'])

    def test_set_but_missing_paths_warn(self):
        gone = Path(self.temp.name) / 'gone'
        context = series_context(str(gone), str(gone / 'style.md'))
        self.assertEqual(len(context['warnings']), 2)
        self.assertTrue(all('시리즈 설정' in w for w in context['warnings']))

    def test_not_git_warns(self):
        plain = Path(self.temp.name) / 'plain'
        plain.mkdir()
        context = series_context(str(plain), str(self.style))
        self.assertIs(context['game']['isGit'], False)
        self.assertTrue(any('git' in w for w in context['warnings']))

    def test_long_text_is_cut(self):
        self.style.write_text('가' * 9000, encoding='utf-8')
        self.assertLessEqual(len(series_context(str(self.game), str(self.style), limit=500)['style']), 500)

    def test_settings_accept_paths(self):
        studio = Studio(Path(self.temp.name) / 'data', ai=None, media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(studio.jobs.shutdown)
        settings = studio.set_settings({'provider': 'codex', 'gameProjectPath': str(self.game),
                                        'styleDocPath': str(self.style), 'mediaRoot': 'D:/HaijakMedia'})
        self.assertEqual(settings['gameProjectPath'], str(self.game))
        settings = studio.set_settings({'provider': 'codex', 'obsScene': 'AION 개발 녹화', 'previewCheck': False})
        self.assertEqual((settings['obsScene'], settings['previewCheck']), ('AION 개발 녹화', False))
        with self.assertRaises(Invalid):
            studio.set_settings({'provider': 'codex', 'previewCheck': 'no'})
        # Detail folds start open only when the user asks for it (advanced settings).
        self.assertNotIn('expertMode', studio.public_settings())
        self.assertIs(studio.set_settings({'provider': 'codex', 'expertMode': True})['expertMode'], True)
        with self.assertRaises(Invalid):
            studio.set_settings({'provider': 'codex', 'expertMode': 'yes'})
        self.assertTrue(hasattr(studio, 'build'))
        self.assertEqual(studio.public_settings()['mediaRoot'], 'D:/HaijakMedia')


if __name__ == '__main__':
    unittest.main()
