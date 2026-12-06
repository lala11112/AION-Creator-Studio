import unittest
from pathlib import Path

from studio.pygame_safety import MAX_CHARS, check_source

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'pygame'
JUMP = (FIXTURES / 'jump.py').read_text(encoding='utf-8')
CONTRACT = '''
TITLE = "test"


class Game:
    def __init__(self, scene=None):
        self.x = 0

    def update(self, dt, keys):
        self.x += 1

    def draw(self, screen):
        pass


def demo(scene, t):
    return {"right"}
'''


def game(body):
    return 'import pygame\nimport random\n' + body + '\n' + CONTRACT


class PygameSafetyTest(unittest.TestCase):
    def test_fixture_game_passes(self):
        self.assertEqual(check_source(JUMP), [])

    def test_refuses_file_and_network(self):
        cases = ["open('x', 'w')", 'import os', 'import socket', 'from typing import List', "__import__('os')",
                 "getattr(pygame, 'image')", "pygame.image.save(s, 'a.png')", 'import pygame.image', 'from pygame import *',
                 'random._os', 'random.SystemRandom()', '().__class__.__bases__', '"{0.__class__}".format(1)',
                 'g.gi_frame.f_globals', "eval('1')",
                 'match text:\n    case object(__closure__=cells):\n        pass',
                 'match text:\n    case object(__globals__=g, gi_frame=x):\n        pass']
        for line in cases:
            with self.subTest(line=line):
                reasons = check_source(game(line))
                self.assertTrue(reasons, line)
                self.assertTrue(all(isinstance(r, str) and r for r in reasons))

    def test_match_is_refused_with_if_elif_advice(self):
        reasons = check_source(game('match 1:\n    case 1:\n        pass'))
        self.assertEqual(len(reasons), 1)
        self.assertIn('if/elif', reasons[0])

    def test_alias_is_followed(self):
        self.assertTrue(check_source(game('import pygame as pg\npg.display.set_mode((1, 1))')))
        self.assertEqual(check_source(game('import pygame as pg\npg.draw.rect(None, (0, 0, 0), (0, 0, 1, 1))')), [])

    def test_module_is_only_used_through_its_names(self):
        self.assertTrue(check_source(game('p = pygame\np.image.save(None, "a.png")')))
        self.assertEqual(check_source(game('from pygame import Rect, draw\nbox = Rect(0, 0, 1, 1)')), [])
        self.assertTrue(check_source(game('from pygame import image')))

    def test_super_init_and_main_guard_pass(self):
        code = game('''
class Base:
    def __init__(self):
        self.ready = True


class Child(Base):
    def __init__(self):
        super().__init__()


if __name__ == "__main__":
    Child()
''')
        self.assertEqual(check_source(code), [])

    def test_contract_is_required(self):
        removals = {'TITLE': ('TITLE = "test"', 'NAME = "test"'),
                    'Game': ('class Game:', 'class Thing:'),
                    'update': ('def update(', 'def step('),
                    'draw': ('def draw(', 'def paint('),
                    'demo': ('def demo(', 'def show(')}
        for name, (old, new) in removals.items():
            with self.subTest(missing=name):
                reasons = check_source(game('').replace(old, new))
                self.assertTrue(any(name in r for r in reasons), reasons)

    def test_too_long_is_refused(self):
        code = game('')
        code += '#' * (MAX_CHARS + 1 - len(code))
        self.assertEqual(len(code), 64001)
        self.assertTrue(check_source(code))

    def test_syntax_error_is_one_reason(self):
        reasons = check_source('def broken(:\n')
        self.assertEqual(len(reasons), 1)
        self.assertIn('line 1', reasons[0])


if __name__ == '__main__':
    unittest.main()
