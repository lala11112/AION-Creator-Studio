"""The app's bundled background music (assets/bgm): instrumental beds made for the app, one per mood."""
import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / 'assets' / 'bgm'
# The mood that suits an episode: the kind of fun its recipe leans on most (store.FUN_IDS).
MOODS = {'laugh': 'bright', 'tension': 'tense', 'achieve': 'proud', 'empathy': 'chill', 'learn': 'chill'}
DEFAULT = 'bright'
AUTO, OFF = 'auto', 'off'


class BgmLibraryError(Exception):
    pass


def load(folder=None):
    """{'version': str, 'folder': Path, 'tracks': [{'id', 'file', 'name', 'use', 'duration'}]}."""
    folder = Path(folder) if folder is not None else FOLDER
    try:
        library = json.loads((folder / 'library.json').read_text(encoding='utf-8'))
        version, tracks = library['version'], library['tracks']
        ids = [track['id'] for track in tracks]
        files = [track['file'] for track in tracks]
        lengths = [float(track['duration']) for track in tracks]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise BgmLibraryError(f'library.json is missing or unreadable: {error}') from error
    if not isinstance(tracks, list) or not tracks:
        raise BgmLibraryError('library.json lists no track')
    if len(set(ids)) != len(ids):
        raise BgmLibraryError('library.json lists an id twice')
    for file, length in zip(files, lengths):
        path = folder / file
        if Path(file).name != file or not path.is_file() or path.stat().st_size < 1024 or length <= 0:
            raise BgmLibraryError(f'{file} is missing or empty')
    return {'version': version, 'folder': folder, 'tracks': tracks}


def mood_of(recipe):
    """The track id that suits a recipe: its biggest fun share decides (ties: the order of MOODS)."""
    fun = (recipe or {}).get('fun') or {}
    best = max(MOODS, key=lambda kind: (fun.get(kind) if isinstance(fun.get(kind), (int, float)) else 0), default=None)
    return MOODS[best] if best and fun.get(best) else DEFAULT


def pick(library, recipe, choice=AUTO):
    """The track for an episode, or None for no music: `choice` is a track id, 'auto' (by the recipe) or 'off'.
    A choice that is no track of this library counts as 'auto'; a mood without its track falls to the first track."""
    if choice == OFF:
        return None
    by_id = {track['id']: track for track in library['tracks']}
    if choice in by_id:
        return by_id[choice]
    return by_id.get(mood_of(recipe)) or library['tracks'][0]
