import subprocess
import tempfile
import unittest
from pathlib import Path

from studio.gamegit import commit_all, head, is_clean, revert, stash_attempt
from studio.store import Invalid


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, encoding='utf-8',
                          check=True).stdout.strip()


class GameGitTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / '게임 저장소'
        self.repo.mkdir()
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.name', 'AION Test')
        git(self.repo, 'config', 'user.email', 'aion@example.invalid')
        (self.repo / 'a.txt').write_text('처음\n', encoding='utf-8')
        (self.repo / '.gitignore').write_text('AionCapture/\n', encoding='utf-8')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', 'start')

    def test_clean_ignores_ignored_files(self):
        self.assertTrue(is_clean(self.repo))
        (self.repo / 'AionCapture').mkdir()
        (self.repo / 'AionCapture' / 'x.json').write_text('{}', encoding='utf-8')
        self.assertTrue(is_clean(self.repo))
        (self.repo / 'new.txt').write_text('새 파일', encoding='utf-8')
        self.assertFalse(is_clean(self.repo))

    def test_aion_git_never_runs_hooks_planted_in_the_game_repo(self):
        # Security review: the game agent can write .git/hooks, and AION's own commit and stash ran them.
        marker = Path(self.temp.name) / 'hook-ran.txt'
        for hook in ('pre-commit', 'post-commit', 'reference-transaction'):
            (self.repo / '.git' / 'hooks' / hook).write_text(f'#!/bin/sh\necho {hook} >> "{marker.as_posix()}"\n',
                                                            encoding='utf-8', newline='\n')
        (self.repo / 'a.txt').write_text('바뀜\n', encoding='utf-8')
        commit_all(self.repo, 'AION 장면 1')
        (self.repo / 'b.txt').write_text('실패한 시도\n', encoding='utf-8')
        stash_attempt(self.repo, 'AION 실패한 시도')
        self.assertFalse(marker.exists(), marker.read_text(encoding='utf-8') if marker.exists() else '')

    def test_commit_all_with_korean_message(self):
        (self.repo / 'a.txt').write_text('바뀜\n', encoding='utf-8')
        (self.repo / 'b.txt').write_text('추가\n', encoding='utf-8')
        sha = commit_all(self.repo, 'AION 장면 1: 기둥 너머의 공격')
        self.assertEqual(sha, head(self.repo))
        self.assertEqual(git(self.repo, 'log', '-1', '--format=%s'), 'AION 장면 1: 기둥 너머의 공격')
        self.assertTrue(is_clean(self.repo))
        self.assertIsNone(commit_all(self.repo, '바뀐 것 없음'))
        self.assertEqual(head(self.repo), sha)

    def test_revert_makes_a_new_commit(self):
        start = head(self.repo)
        (self.repo / 'a.txt').write_text('바뀜\n', encoding='utf-8')
        (self.repo / 'b.txt').write_text('추가\n', encoding='utf-8')
        sha = commit_all(self.repo, '장면')
        undo = revert(self.repo, sha)
        self.assertEqual((self.repo / 'a.txt').read_text(encoding='utf-8'), '처음\n')
        self.assertFalse((self.repo / 'b.txt').exists())
        self.assertEqual(git(self.repo, 'rev-list', '--count', f'{start}..{undo}'), '2')
        self.assertTrue(is_clean(self.repo))

    def test_revert_conflict_aborts_and_keeps_history(self):
        (self.repo / 'a.txt').write_text('장면 1\n', encoding='utf-8')
        first = commit_all(self.repo, '장면 1')
        (self.repo / 'a.txt').write_text('장면 2\n', encoding='utf-8')
        second = commit_all(self.repo, '장면 2')
        with self.assertRaises(Invalid):
            revert(self.repo, first)
        self.assertEqual(head(self.repo), second)
        self.assertTrue(is_clean(self.repo))

    def test_stash_attempt_restores_checkpoint(self):
        self.assertIsNone(stash_attempt(self.repo, '빈 시도'))
        (self.repo / 'a.txt').write_text('실패한 시도\n', encoding='utf-8')
        (self.repo / 'tmp.txt').write_text('새 파일\n', encoding='utf-8')
        name = stash_attempt(self.repo, 'AION 실패한 시도: 장면 2')
        self.assertEqual(name, 'stash@{0}')
        self.assertTrue(is_clean(self.repo))
        self.assertEqual((self.repo / 'a.txt').read_text(encoding='utf-8'), '처음\n')
        self.assertIn('AION 실패한 시도: 장면 2', git(self.repo, 'stash', 'list'))


if __name__ == '__main__':
    unittest.main()
