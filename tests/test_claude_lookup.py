import tempfile
import unittest
from pathlib import Path

from studio.subscriptions import claude_login_over, claude_login_refused, desktop_claude, find_claude

NATIVE = '.local/bin/claude.exe'
NPM = 'AppData/Roaming/npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe'
DESKTOP = 'AppData/Local/Claude-Data/claude_pzs8sxrjxfjjc/claude-code'


class FindClaudeTest(unittest.TestCase):
    """Where Claude Code is looked for. Real run 2026-12-07: a PC with only the Claude desktop app read as
    "Claude Code가 이 PC에 없어요"."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)

    def put(self, place):
        path = self.home / place
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('', encoding='utf-8')
        return path

    def find(self, on_path=None):
        return find_claude(self.home, lambda name: str(on_path) if on_path else None)

    def test_with_no_claude_code_the_native_installers_path_is_named(self):
        found = self.find()
        self.assertEqual(found, self.home / NATIVE)
        self.assertFalse(found.is_file())

    def test_native_then_npm_then_path_then_the_desktop_app(self):
        desktop = self.put(f'{DESKTOP}/2.1.335/b4d854cb6e07/claude.exe')
        self.assertEqual(self.find(), desktop)
        pathed = self.put('tools/claude.exe')
        self.assertEqual(self.find(pathed), pathed)
        npm = self.put(NPM)
        self.assertEqual(self.find(pathed), npm)
        native = self.put(NATIVE)
        self.assertEqual(self.find(pathed), native)

    def test_a_cmd_wrapper_on_path_is_never_used(self):
        # A .cmd runs through cmd.exe, which would read a prompt's & | %VAR% as shell syntax (ai_router._real_exe).
        wrapper = self.put('tools/claude.cmd')
        self.assertEqual(self.find(wrapper), self.home / NATIVE)
        desktop = self.put(f'{DESKTOP}/2.1.335/b4d854cb6e07/claude.exe')
        self.assertEqual(self.find(wrapper), desktop)
        self.assertEqual(self.find(self.home / 'tools/gone.exe'), desktop)  # PATH named a program that is not there

    def test_the_desktop_apps_newest_version_is_used(self):
        root = self.home / 'AppData/Local/Claude-Data'
        self.assertIsNone(desktop_claude(root))
        self.put(f'{DESKTOP}/2.1.99/aaaa/claude.exe')
        newest = self.put(f'{DESKTOP}/2.1.335/b4d8/claude.exe')
        self.put(f'{DESKTOP}/2.1.334/ffff/claude.exe')
        (self.home / DESKTOP / '2.1.400' / 'empty').mkdir(parents=True)  # a version folder with no program in it
        self.assertEqual(desktop_claude(root), newest)  # 335 comes after 99 as a number, not as text


class ClaudeLoginTest(unittest.TestCase):
    def test_a_login_is_over_only_when_its_end_has_passed(self):
        self.assertTrue(claude_login_over({'loginExpiresAt': '2026-11-19T19:49:43.818Z'}))  # the real value of 12-07
        for status in ({'loginExpiresAt': '2999-01-04T18:45:16.380Z'}, {}, {'loginExpiresAt': None},
                       {'loginExpiresAt': 'soon'}, {'loginExpiresAt': 12}, {'loginExpiresAt': '2026-11-19T19:49:43'}, None):
            self.assertFalse(claude_login_over(status), status)

    def test_only_a_login_sentence_reads_as_a_login_problem(self):
        self.assertTrue(claude_login_refused('Failed to authenticate: this login reached its time limit'))
        self.assertTrue(claude_login_refused('Not logged in · Please run /login'))
        self.assertTrue(claude_login_refused('Run `claude auth login` to sign in again'))
        for said in ('Claude AI usage limit reached', 'error_max_turns', '', None):
            self.assertFalse(claude_login_refused(said), said)


if __name__ == '__main__':
    unittest.main()
