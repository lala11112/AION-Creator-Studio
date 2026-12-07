"""Put together the engine the desktop app ships: this PC's official Python and the app's source.

    .venv\\Scripts\\python.exe -B tools\\build_engine.py [folder]        (default: dist\\AionEngine)

    python\\   python.exe with its standard library, as python.org signed and shipped them, and the packages of
              requirements.txt copied from the environment this script runs in
    app\\      launch.py, studio\\, web\\dist, assets\\fonts, assets\\sfx, assets\\bgm

Why not one frozen exe: an exe we build ourselves carries no signature, and Windows security on another PC refused to
start it; the app could only say "spawn UNKNOWN" (real report 2026-12-07). python.exe carries the Python Software
Foundation's signature, and the app's own code reaches the PC as plain files it reads.
"""
import importlib.metadata
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
# Parts of the standard library the engine never loads; test alone is a quarter of it.
UNUSED_LIBRARY = {'site-packages', 'test', 'idlelib', 'tkinter', 'turtledemo', 'ensurepip', 'lib2to3'}
UNUSED_DLLS = re.compile(r'^(_tkinter\.pyd|tcl\d+t?\.dll|tk\d+t?\.dll)$', re.IGNORECASE)
RUNTIME_FILES = ('python.exe', 'python3*.dll', 'vcruntime140*.dll', 'LICENSE.txt')
MARK = 'engine.txt'


def required_names(text):
    """The package names a requirements file pins, in order."""
    names = []
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            names.append(re.split(r'[<>=!~ ;\[]', line, maxsplit=1)[0])
    return names


def needed_name(requirement):
    """The package a Requires-Dist line asks for, or None when it is only for an optional extra."""
    spec, _, marker = requirement.partition(';')
    if re.search(r'\bextra\s*==', marker):
        return None
    return re.split(r'[<>=!~ (\[]', spec.strip(), maxsplit=1)[0]


def distributions(names, find=importlib.metadata.distribution):
    """The installed packages behind those names and everything they need. A dependency that is not installed is one
    this Python does not need (pip leaves out what a marker rules out), so it is skipped; a missing pinned name fails."""
    found, waiting = {}, [(name, True) for name in names]
    while waiting:
        name, pinned = waiting.pop(0)
        key = re.sub(r'[-_.]+', '-', name).lower()
        if key in found:
            continue
        try:
            dist = find(name)
        except importlib.metadata.PackageNotFoundError:
            if pinned:
                raise SystemExit(f'{name} is in requirements.txt but not installed here. Run pip install -r requirements.txt.')
            continue
        found[key] = dist
        waiting += [(needed, False) for needed in map(needed_name, dist.requires or []) if needed]
    return list(found.values())


def package_files(dist):
    """(source, path under site-packages) for each file of an installed package: not its caches, nor the commands it
    put in Scripts."""
    for item in dist.files or []:
        if '..' in item.parts or '__pycache__' in item.parts:
            continue
        source = Path(dist.locate_file(item))
        if source.is_file():
            yield source, Path(*item.parts)


def copy_tree(source, target, skip=lambda relative: False):
    for path in source.rglob('*'):
        relative = path.relative_to(source)
        if path.is_file() and '__pycache__' not in relative.parts and not skip(relative):
            (target / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target / relative)


def build(out):
    base = Path(sys.base_prefix)
    if not (base / 'python.exe').is_file() or not (base / 'Lib' / 'os.py').is_file() or not (base / 'DLLs').is_dir():
        raise SystemExit(f'{base} is not a python.org Python for Windows (python.exe, Lib and DLLs side by side).')
    if not (APP / 'web/dist/index.html').is_file():
        raise SystemExit('Build the interface first: cd web; npm run build')
    if out.exists():
        # Only a folder this script made is ever replaced.
        if any(out.iterdir()) and not (out / MARK).is_file():
            raise SystemExit(f'{out} holds something else. Give an empty folder.')
        shutil.rmtree(out)
    python, app = out / 'python', out / 'app'
    python.mkdir(parents=True)
    app.mkdir()
    (out / MARK).write_text('being built\n', encoding='utf-8')

    for pattern in RUNTIME_FILES:
        for path in base.glob(pattern):
            shutil.copy2(path, python / path.name)
    copy_tree(base / 'DLLs', python / 'DLLs', lambda relative: bool(UNUSED_DLLS.match(relative.name)))
    copy_tree(base / 'Lib', python / 'Lib', lambda relative: relative.parts[0] in UNUSED_LIBRARY)

    site = python / 'Lib' / 'site-packages'
    site.mkdir()
    packages = distributions(required_names((APP / 'requirements.txt').read_text(encoding='utf-8')))
    for dist in packages:
        for source, relative in package_files(dist):
            (site / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, site / relative)

    shutil.copy2(APP / 'launch.py', app / 'launch.py')
    copy_tree(APP / 'studio', app / 'studio')
    copy_tree(APP / 'web' / 'dist', app / 'web' / 'dist')
    copy_tree(APP / 'assets' / 'fonts', app / 'assets' / 'fonts')
    copy_tree(APP / 'assets' / 'sfx', app / 'assets' / 'sfx')
    copy_tree(APP / 'assets' / 'bgm', app / 'assets' / 'bgm')

    exe = python / 'python.exe'
    # No Python setting of this PC, nor of the environment this script runs in, reaches the engine: a venv's
    # python.exe tells its children which venv they belong to.
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(('PYTHON', '__PYVENV'))}
    # Compiled ahead and checked by nothing but being there: the app runs Python with -B (an installed program does
    # not write into its own folder), and a zip keeps file times only to two seconds, which a time check would refuse.
    # -X utf8 and the same encoding here: the folder's name may not fit this PC's own code page.
    # compileall -s: the compiled files do not carry this PC's folder names to other PCs (Python names each file by
    # where it really is when it loads it).
    text = {'capture_output': True, 'text': True, 'encoding': 'utf-8', 'errors': 'replace'}
    compiled = subprocess.run([str(exe), '-X', 'utf8', '-s', '-B', '-m', 'compileall', '-q', '-j', '0', '-s', str(out),
                               '--invalidation-mode', 'unchecked-hash', str(python / 'Lib'), str(app)], env=env, **text)
    if compiled.returncode:
        print('Some files did not compile (they still run from source):\n' + (compiled.stdout + compiled.stderr)[-2000:])

    # The engine must stand on its own: every package comes from this folder.
    probe = ('import sys, PIL, pygame, obsws_python, certifi, studio.server, studio.pygame_runner\n'
             'print(sys.version.split()[0])\n'
             'for module in (PIL, pygame, obsws_python, certifi, studio.server): print(module.__file__)\n')
    checked = subprocess.run([str(exe), '-X', 'utf8', '-s', '-B', '-c', probe], cwd=str(app),
                             env={**env, 'PYGAME_HIDE_SUPPORT_PROMPT': '1'}, **text)
    lines = checked.stdout.splitlines()
    if checked.returncode or len(lines) != 6 or any(not Path(line).resolve().is_relative_to(out) for line in lines[1:]):
        raise SystemExit('The engine does not run on its own:\n' + checked.stdout + checked.stderr[-2000:])

    (out / MARK).write_text(f'Python {lines[0]}\n' + ''.join(
        f'{dist.metadata["Name"]} {dist.version}\n' for dist in packages), encoding='utf-8')
    size = sum(path.stat().st_size for path in out.rglob('*') if path.is_file())
    print(f'{out}: Python {lines[0]}, {len(packages)} packages, {size / 1048576:.0f} MB')


if __name__ == '__main__':
    build(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else APP / 'dist' / 'AionEngine')
