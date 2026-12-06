"""The app's bundled, self-made sound effects (assets/sfx, made by make_sfx.py)."""
import json
from pathlib import Path
import wave

FOLDER = Path(__file__).resolve().parents[1] / 'assets' / 'sfx'


class SfxLibraryError(Exception):
    pass


def load(folder=None):
    """{'version': str, 'folder': Path, 'sounds': [{'id', 'file', 'name', 'use', 'duration'}]}."""
    folder = Path(folder) if folder is not None else FOLDER
    try:
        library = json.loads((folder / 'library.json').read_text(encoding='utf-8'))
        version, sounds = library['version'], library['sounds']
        ids = [sound['id'] for sound in sounds]
        files = [sound['file'] for sound in sounds]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SfxLibraryError(f'library.json is missing or unreadable: {error}') from error
    if not isinstance(sounds, list) or not sounds:
        raise SfxLibraryError('library.json lists no sound')
    if len(set(ids)) != len(ids):
        raise SfxLibraryError('library.json lists an id twice')
    for file in files:
        _check_wav(folder / file)
    return {'version': version, 'folder': folder, 'sounds': sounds}


def _check_wav(path):
    try:
        with wave.open(str(path), 'rb') as wav:
            if wav.getnframes() < 1:
                raise SfxLibraryError(f'{path.name} has no sound')
    except (OSError, EOFError, wave.Error) as error:
        raise SfxLibraryError(f'{path.name} is missing or not a readable WAV: {error}') from error
