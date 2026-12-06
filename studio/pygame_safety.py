"""Reads AI-written game code before it runs. Standard library only: the parent and the runner child both use it.

This is a net for mistakes and common dangers, not a sandbox. The runner's audit hook is the second layer."""
import ast

ALLOWED_MODULES = ('pygame', 'math', 'random', 'collections', 'itertools', 'functools', 'heapq', 'bisect', 'colorsys')
PYGAME_NAMES = ('Rect', 'FRect', 'Surface', 'Color', 'Vector2', 'draw', 'transform', 'math', 'SRCALPHA')
DENIED_NAMES = ('open', 'exec', 'eval', 'compile', '__import__', 'globals', 'locals', 'vars', 'getattr', 'setattr',
                'delattr', 'input', 'breakpoint', 'help', 'exit', 'quit', 'memoryview', '__builtins__')
DENIED_ATTRS = ('SystemRandom', 'namedtuple', 'format_map', 'gi_frame', 'gi_code', 'cr_frame', 'cr_code', 'ag_frame',
                'ag_code', 'f_globals', 'f_builtins', 'f_locals', 'f_back', 'f_code', 'tb_frame', 'tb_next', 'mro')
MAX_CHARS = 64000

_MODULES = ', '.join(ALLOWED_MODULES)
_PYGAME = ', '.join('pygame.' + n for n in PYGAME_NAMES)


def _dunder(name):
    return len(name) > 4 and name.startswith('__') and name.endswith('__')


def read_title(code):
    """The top-level TITLE string, or '' if there is none or the code does not parse."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return ''
    return _title(tree)


def _title(tree):
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == 'TITLE' for t in targets):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return node.value.value
    return ''


def _contract(tree):
    reasons = []
    if not _title(tree):
        reasons.append('Add a top-level string constant TITLE, for example TITLE = "Jump game".')
    game = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Game'), None)
    if game is None:
        reasons.append('Add a top-level class Game with the methods __init__(self, scene=None), update(self, dt, keys) and '
                       'draw(self, screen).')
    else:
        methods = {n.name for n in game.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for name, signature in (('update', 'update(self, dt, keys)'), ('draw', 'draw(self, screen)')):
            if name not in methods:
                reasons.append(f'Add the method {signature} to class Game.')
    if not any(isinstance(n, ast.FunctionDef) and n.name == 'demo' for n in tree.body):
        reasons.append('Add a top-level function demo(scene, t) that returns the set of key names held at second t.')
    return reasons


class _Reader(ast.NodeVisitor):
    def __init__(self):
        self.reasons = []
        self.modules = {}  # local name -> module it is bound to

    def refuse(self, node, text):
        self.reasons.append(f'Line {getattr(node, "lineno", "?")}: {text}')

    def check_name(self, node, name, allow=''):
        if name in DENIED_NAMES:
            self.refuse(node, f'do not use {name}; the game may not reach files, code or the program itself. '
                              'Remove it and draw with pygame and text() only.')
        elif _dunder(name) and name != allow:
            self.refuse(node, f'do not use the name {name}. Only __init__ (as a method) and __name__ are allowed.')

    def bind_modules(self, tree):
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split('.')[0]
                    self.modules[alias.asname or top] = top
            elif isinstance(node, ast.ImportFrom) and node.module == 'pygame':
                for alias in node.names:
                    if alias.name in ('draw', 'transform', 'math'):
                        self.modules[alias.asname or alias.name] = 'pygame.' + alias.name

    def visit_Import(self, node):
        for alias in node.names:
            top = alias.name.split('.')[0]
            if top not in ALLOWED_MODULES:
                self.refuse(node, f'do not import {alias.name}. Only these modules may be imported: {_MODULES}.')
            elif top == 'pygame' and alias.name != 'pygame':
                self.refuse(node, f'do not import {alias.name}. Write "import pygame" and use only {_PYGAME}.')
            if alias.asname:
                self.check_name(node, alias.asname)

    def visit_ImportFrom(self, node):
        module = node.module or ''
        top = module.split('.')[0]
        if node.level:
            self.refuse(node, f'do not use relative imports. The game is one file; import only {_MODULES}.')
            return
        if top not in ALLOWED_MODULES:
            self.refuse(node, f'do not import from {module}. Only these modules may be imported: {_MODULES}.')
            return
        if top == 'pygame' and module != 'pygame':
            self.refuse(node, f'do not import from {module}. Write "import pygame" and use only {_PYGAME}.')
            return
        for alias in node.names:
            name = alias.name
            if name == '*':
                self.refuse(node, f'do not use "from {module} import *". Import the names you need one by one.')
            elif name.startswith('_'):
                self.refuse(node, f'do not import the private name {name} from {module}.')
            elif name in DENIED_ATTRS:
                self.refuse(node, f'do not import {name}. Remove it and write that part another way.')
            elif top == 'pygame' and name not in PYGAME_NAMES:
                self.refuse(node, f'do not import {name} from pygame. Only these pygame names are allowed: {_PYGAME}.')
            if alias.asname:
                self.check_name(node, alias.asname)

    def visit_Attribute(self, node):
        attr = node.attr
        if attr in DENIED_ATTRS:
            self.refuse(node, f'do not use .{attr}. Remove it and write that part another way.')
        elif _dunder(attr) and attr != '__init__':
            self.refuse(node, f'do not use .{attr}. The only double-underscore attribute allowed is __init__, '
                              'as in super().__init__().')
        base = node.value
        if isinstance(base, ast.Name) and base.id in self.modules:
            module = self.modules[base.id]
            if attr.startswith('_'):
                self.refuse(node, f'do not use the private name {base.id}.{attr}. Use only public names.')
            elif module == 'pygame' and attr not in PYGAME_NAMES:
                self.refuse(node, f'do not use {base.id}.{attr}. Only these pygame names are allowed: {_PYGAME}. '
                                  'The runner owns the window, keys and clock; draw on the screen you are given and '
                                  'write words with text(screen, words, pos).')
            self.generic_visit(base)
            return
        self.generic_visit(node)

    def visit_Name(self, node):
        self.check_name(node, node.id, allow='__name__')
        if node.id in self.modules:
            # A module may only be used as module.name, so every name it gives out is checked above.
            self.refuse(node, f'use the module {node.id} only as {node.id}.name; do not store it or pass it around.')

    def visit_FunctionDef(self, node):
        self.check_name(node, node.name, allow='__init__')
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self.check_name(node, node.name)
        self.generic_visit(node)

    def visit_arg(self, node):
        self.check_name(node, node.arg)
        self.generic_visit(node)

    def visit_keyword(self, node):
        if node.arg:
            self.check_name(node, node.arg)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node):
        if node.name:
            self.check_name(node, node.name)
        self.generic_visit(node)

    def visit_Global(self, node):
        for name in node.names:
            self.check_name(node, name)

    visit_Nonlocal = visit_Global

    def visit_Match(self, node):
        # Class patterns read attributes by plain-string names the checks above never see, so match is refused whole.
        self.refuse(node, 'do not use the match statement. Write the same choice with if/elif/else.')

    def visit_Constant(self, node):
        value = node.value
        if isinstance(value, (str, bytes)) and (b'__' if isinstance(value, bytes) else '__') in value and value != '__main__':
            self.refuse(node, 'do not put a double underscore "__" inside a string. Rename or rewrite that text.')


def check_source(code):
    """English reasons that the code is refused, written for the AI to fix. An empty list means it passes."""
    if not isinstance(code, str):
        return ['Send the whole game as Python source text.']
    if len(code) > MAX_CHARS:
        return [f'The game is {len(code)} characters long; keep it under {MAX_CHARS} characters.']
    try:
        tree = ast.parse(code, filename='game.py')
    except SyntaxError as error:
        return [f'Fix the syntax error at line {error.lineno}: {error.msg}.']
    except ValueError as error:
        return [f'Fix the source text: {error}.']
    reader = _Reader()
    reader.bind_modules(tree)
    reader.visit(tree)
    return list(dict.fromkeys(reader.reasons + _contract(tree)))
