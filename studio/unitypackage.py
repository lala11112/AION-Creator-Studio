"""The creator's own Unity Asset Store packages, put into a game.

Unity's Package Manager keeps every asset its user downloaded as a .unitypackage under
%APPDATA%/Unity/Asset Store-5.x/<publisher>/<category>/<name>.unitypackage. A series may name some of them
(series['assetPacks']); before a scene is built they are unpacked into the game, and the work order tells the AI
what is there (gamekit.py). Nothing is downloaded here: only what is already on this PC can be chosen.

A .unitypackage is a gzipped tar of one folder per asset: `<guid>/pathname` (where the asset goes),
`<guid>/asset` (its bytes; none for a folder) and `<guid>/asset.meta` (Unity's settings and the guid other assets
refer to it by). Unpacking writes each asset and its .meta, which is what Unity's own import does, so prefabs keep
their materials. A file already in the game is never replaced, and only paths under Assets/ or inside an embedded
package (Packages/<name>/...) are written: a package's own Packages/manifest.json would replace the game's.
"""
import hashlib
import json
import os
import shutil
import tarfile
from pathlib import Path, PurePosixPath

from .store import Invalid, atomic_json

EXTENSION = '.unitypackage'
MAX_PACKS = 12                 # per series
MAX_BYTES = 2 * 1024 ** 3      # one package
LISTED_PREFABS = 80            # prefab paths kept for the work order
KEPT_OUT = ('Packages/manifest.json', 'Packages/packages-lock.json')
MISSING = '이 PC에서 그 에셋을 찾지 못했어요. 유니티의 Package Manager > My Assets에서 내려받은 뒤 다시 골라 주세요.'
UNREADABLE = '에셋 묶음을 읽지 못했어요. 유니티의 Package Manager에서 다시 내려받아 주세요.'


def store_folder(env=None):
    """Where Unity keeps downloaded Asset Store packages on this PC (None when there is no such place)."""
    base = (env or os.environ).get('APPDATA')
    folder = Path(base) / 'Unity' / 'Asset Store-5.x' if base else None
    return folder if folder and folder.is_dir() else None


def cached(folder=None):
    """Every package on this PC: [{'id', 'name', 'publisher', 'category', 'size'}], by publisher and name.
    The id is the path under the store folder, with forward slashes."""
    folder = store_folder() if folder is None else Path(folder)
    if not folder or not folder.is_dir():
        return []
    found = []
    for path in folder.rglob('*' + EXTENSION):
        try:
            relative, size = path.relative_to(folder), path.stat().st_size
        except (OSError, ValueError):
            continue
        parts = relative.parts
        found.append({'id': relative.as_posix(), 'name': path.stem, 'publisher': parts[0] if len(parts) > 1 else '',
                      'category': parts[1] if len(parts) > 2 else '', 'size': size})
    return sorted(found, key=lambda item: (item['publisher'].lower(), item['name'].lower()))


def clean_ids(value):
    """A series' chosen packages: a short list of ids, each a relative path to a .unitypackage."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_PACKS:
        raise Invalid(f'유니티 에셋은 {MAX_PACKS}개까지 고를 수 있어요.')
    out = []
    for item in value:
        if not isinstance(item, str) or not 0 < len(item) <= 300 or not item.endswith(EXTENSION):
            raise Invalid('유니티 에셋을 다시 골라 주세요.')
        path = PurePosixPath(item)
        if path.is_absolute() or '..' in path.parts or '\\' in item or ':' in item:
            raise Invalid('유니티 에셋을 다시 골라 주세요.')
        if item not in out:
            out.append(item)
    return out


def locate(pack_id, folder=None):
    """The package file of an id; Invalid when it is not on this PC (any more)."""
    folder = store_folder() if folder is None else Path(folder)
    clean_ids([pack_id])
    path = folder / pack_id if folder else None
    if not path or not path.is_file():
        raise Invalid(MISSING)
    if path.stat().st_size > MAX_BYTES:
        raise Invalid('에셋 묶음이 너무 커서 넣지 않았어요 (2GB까지).')
    return path


def _wanted(pathname):
    """Whether an asset of the package belongs in a game: under Assets/, or inside a package of its own."""
    path = PurePosixPath(pathname)
    parts = path.parts
    if path.is_absolute() or '..' in parts or ':' in pathname or '\\' in pathname or pathname in KEPT_OUT:
        return False
    if parts[:1] == ('Assets',) and len(parts) > 1:
        return True
    return parts[:1] == ('Packages',) and len(parts) > 2


def contents(path):
    """The package's assets by guid: {guid: {'path', 'file' (has bytes), 'meta'}}. Reads the whole archive once."""
    entries = {}
    try:
        with tarfile.open(path, 'r:gz') as tar:
            for member in tar:
                parts = PurePosixPath(member.name).parts
                parts = parts[1:] if parts[:1] == ('.',) else parts
                if len(parts) != 2 or not member.isfile():
                    continue
                guid, kind = parts
                entry = entries.setdefault(guid, {'path': None, 'file': False, 'meta': False})
                if kind == 'pathname':
                    lines = tar.extractfile(member).read(4096).decode('utf-8', 'replace').splitlines()
                    entry['path'] = lines[0].strip() if lines else None
                elif kind == 'asset':
                    entry['file'] = True
                elif kind == 'asset.meta':
                    entry['meta'] = True
    except (OSError, tarfile.TarError, EOFError):
        raise Invalid(UNREADABLE) from None
    return {guid: entry for guid, entry in entries.items() if entry['path'] and _wanted(entry['path'])}


def summary(path, cache=None):
    """What the package holds, for the screen and the work order: {'files', 'folders' (its top folders), 'prefabs'
    (paths, at most LISTED_PREFABS), 'paths' (every file path)}. With a cache folder, read once per package file."""
    path = Path(path)
    stat = path.stat()
    kept = None
    if cache is not None:
        mark = hashlib.sha1(f'{path}|{stat.st_size}|{int(stat.st_mtime)}'.encode('utf-8')).hexdigest()[:20]
        kept = Path(cache) / f'{mark}.json'
        try:
            return json.loads(kept.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    files = sorted(entry['path'] for entry in contents(path).values() if entry['file'])
    tops = {}
    for item in files:
        parts = PurePosixPath(item).parts
        # A package of its own is one folder; assets are told apart two folders down (Assets/<publisher>/<pack>).
        top = '/'.join(parts[:2] if parts[0] == 'Packages' else parts[:3] if len(parts) > 3 else parts[:2])
        tops[top] = tops.get(top, 0) + 1
    found = {'files': len(files), 'folders': sorted(tops, key=lambda top: -tops[top])[:6],
             'prefabs': [item for item in files if item.lower().endswith('.prefab')][:LISTED_PREFABS], 'paths': files}
    if kept is not None:
        kept.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(kept, found)
    return found


def missing(paths, unity_root):
    """Which of a package's files are not in the game (yet)."""
    root = Path(unity_root)
    return [item for item in paths if not (root / item).is_file()]


def extract(path, unity_root, cancel=None):
    """Unpack a package into a Unity project. → {'written', 'kept' (already there, left alone)}.
    Written through a temporary name, so a stopped run leaves no half file under an asset's name."""
    root = Path(unity_root).resolve()
    if not (root / 'Assets').is_dir():
        raise Invalid('유니티 프로젝트 폴더가 아니에요 (Assets 폴더가 없어요).')
    wanted = contents(path)
    written = kept = 0
    try:
        with tarfile.open(path, 'r:gz') as tar:
            for member in tar:
                if cancel is not None and cancel.is_set():
                    raise Invalid('에셋 넣기를 멈췄어요.')
                parts = PurePosixPath(member.name).parts
                parts = parts[1:] if parts[:1] == ('.',) else parts
                if len(parts) != 2 or not member.isfile() or parts[1] not in ('asset', 'asset.meta'):
                    continue
                entry = wanted.get(parts[0])
                if not entry:
                    continue
                target = (root / (entry['path'] + ('.meta' if parts[1] == 'asset.meta' else ''))).resolve()
                if root not in target.parents:
                    continue
                if target.exists():
                    kept += parts[1] == 'asset'
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_name(target.name + '.aion-part')
                with tar.extractfile(member) as source, temporary.open('wb') as out:
                    shutil.copyfileobj(source, out)
                os.replace(temporary, target)
                written += parts[1] == 'asset'
    except (OSError, tarfile.TarError, EOFError):
        raise Invalid(UNREADABLE) from None
    return {'written': written, 'kept': kept}
