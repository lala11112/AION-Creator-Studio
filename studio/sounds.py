"""Sounds for a series' game: music and sound effects, made by fal.ai from a few words or taken from the app's own set.

A sound is one paid request (paid.py keeps it from being sent twice), or no request at all: the app's own music
(assets/bgm) and sound effects (assets/sfx) were made for the app and cost nothing. Either way the file lives in the
app's folder for the series and is copied into the game (Assets/Audio/Aion/<Name>.<ext>) before a scene is built;
the work order then tells the AI what is there (gamekit.py). Unity reads MP3, OGG and WAV, so the app's own music
(M4A) is written as OGG, or as WAV where this PC's ffmpeg cannot write OGG.
"""
import copy
import json
import math
import re
import shutil
import subprocess
import threading
from pathlib import Path

from . import bgm_library, paid, sfx_library
from .store import Invalid, atomic_json, identifier, now, uid

SFX, MUSIC = 'elevenlabs/sound-effects/v3', 'elevenlabs/music/v2.5'
ENDPOINTS = {'sfx': SFX, 'music': MUSIC}
# USD a second (fal pricing, checked 2026-12-09): sound effects $0.002 a second, music $0.60 a minute.
RATES = {'sfx': .002, 'music': .01}
PRICE_AS_OF = '2026-12-09'
KINDS = ('sfx', 'music')
KIND_LABELS = {'sfx': '효과음', 'music': '배경 음악'}
# Seconds: (least, most, usual). A sound effect is a hit or a swing; music is a bed the game plays again and again.
SECONDS = {'sfx': (.5, 10, 2), 'music': (10, 120, 30)}
MAX_SOUNDS = 60
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,30}')
GAME_FOLDER = 'Assets/Audio/Aion'
AUDIO_FILES = ('.mp3', '.wav', '.ogg')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
STOPPED = '앱이 꺼지면서 만들기가 멈췄어요. 다시 누르면 보낸 요청은 그대로 이어서 받아요.'
NO_KEY = 'fal.ai 키를 연결하면 글로 효과음과 음악을 만들 수 있어요. 앱에 들어 있는 무료 소리는 키 없이 써요.'
MISSING = '소리를 찾지 못했어요.'


def clean_spec(data):
    """What the creator asked for: a file-safe name, a label, what it sounds like, how long, and whether it loops."""
    if not isinstance(data, dict):
        raise Invalid('소리 정보를 확인해 주세요.')
    name, kind = data.get('name'), data.get('kind')
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise Invalid('소리 이름은 영어 글자로 시작하고 영어·숫자·밑줄만 31자까지 써 주세요 (예: SwordHit). 게임 파일 이름으로 쓰여요.')
    if kind not in KINDS:
        raise Invalid('효과음인지 배경 음악인지 골라 주세요.')
    label = data.get('label') if isinstance(data.get('label'), str) else ''
    prompt = data.get('prompt') if isinstance(data.get('prompt'), str) else ''
    if len(label.strip()) > 40 or len(prompt.strip()) > 400:
        raise Invalid('소리 설명은 400자, 부르는 이름은 40자 안으로 써 주세요.')
    least, most, usual = SECONDS[kind]
    seconds = data.get('seconds') if data.get('seconds') is not None else usual
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not least <= seconds <= most:
        raise Invalid(f'{KIND_LABELS[kind]} 길이는 {least:g}~{most:g}초로 써 주세요.')
    return {'name': name, 'label': label.strip() or name, 'prompt': prompt.strip(), 'kind': kind,
            'seconds': float(seconds), 'loop': kind == 'music' or data.get('loop') is True}


def price_usd(sound):
    """What one request costs, a cent at least (a two-second effect is under half a cent)."""
    return max(.01, math.ceil(RATES[sound['kind']] * sound['seconds'] * 100 - 1e-9) / 100)


def quote_usd(sound):
    done = (sound.get('request') or {}).get('state') in ('pending', 'done')
    return 0 if sound.get('source') != 'fal' or sound.get('status') == 'ready' or done else price_usd(sound)


def payload(sound):
    if sound['kind'] == 'music':
        return {'prompt': sound['prompt'], 'music_length_ms': int(sound['seconds'] * 1000), 'force_instrumental': True,
                'output_format': 'mp3_44100_128'}
    return {'text': sound['prompt'][:450], 'duration_seconds': sound['seconds'], 'loop': bool(sound.get('loop')),
            'output_format': 'mp3_44100_128'}


def public(sound):
    """A sound as the screen sees it: no request addresses."""
    out = {key: copy.deepcopy(sound.get(key)) for key in ('id', 'name', 'label', 'prompt', 'kind', 'seconds', 'loop', 'status',
                                                         'source', 'free', 'file', 'error', 'createdAt', 'updatedAt')}
    record = sound.get('request') or {}
    out['step'] = record.get('state') or 'todo'
    out['usd'] = round(record.get('usd') or 0, 2) if record.get('state') in ('submitting', 'pending', 'done') else 0
    out['quoteUsd'] = quote_usd(sound)
    return out


def free_library(sfx_folder=None, bgm_folder=None):
    """The app's own sounds: {'sfx': [{'id', 'name', 'use', 'duration', 'path'}], 'music': [...]}. A set that cannot
    be read is an empty list: the screen then offers nothing free of that kind."""
    out = {'sfx': [], 'music': []}
    try:
        library = sfx_library.load(sfx_folder)
        out['sfx'] = [{**sound, 'path': library['folder'] / sound['file']} for sound in library['sounds']]
    except sfx_library.SfxLibraryError:
        pass
    try:
        library = bgm_library.load(bgm_folder)
        out['music'] = [{**track, 'path': library['folder'] / track['file']} for track in library['tracks']]
    except bgm_library.BgmLibraryError:
        pass
    return out


def _listed(items):
    return [{'id': item['id'], 'name': item['name'], 'use': item.get('use') or '', 'seconds': round(float(item.get('duration') or 0), 1)}
            for item in items]


class Sounds:
    def __init__(self, studio, client=None, poll=3, deadline=900, convert=None):
        self.studio = studio
        self.client = client or (lambda: studio.fal.client())
        self.poll, self.deadline = poll, deadline
        self.convert = convert or self._convert
        self.sfx_folder = self.bgm_folder = None    # None = the bundled sets (tests point them at their own)
        self.lock = threading.RLock()

    # Storage: <data>/sounds/<series id>/sounds.json and one folder per sound.

    def folder(self, series_id):
        return self.studio.root / 'sounds' / identifier(series_id)

    def _read(self, series_id):
        try:
            data = json.loads((self.folder(series_id) / 'sounds.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return []
        return [s for s in data.get('sounds', []) if isinstance(s, dict)] if isinstance(data, dict) else []

    def _write(self, series_id, sounds):
        folder = self.folder(series_id)
        folder.mkdir(parents=True, exist_ok=True)
        atomic_json(folder / 'sounds.json', {'sounds': sounds})

    def _change(self, series_id, sound_id, apply):
        with self.lock:
            sounds = self._read(series_id)
            sound = next((s for s in sounds if s.get('id') == sound_id), None)
            if sound is None:
                raise Invalid(MISSING)
            apply(sound)
            sound['updatedAt'] = now()
            self._write(series_id, sounds)
            return copy.deepcopy(sound)

    def recover(self):
        """Sounds a closed app left 'working' become 'failed' with their request kept, so what was sent is fetched
        and not paid for twice. Called once, when the app starts."""
        root = self.studio.root / 'sounds'
        for folder in sorted(root.iterdir()) if root.is_dir() else []:
            if not folder.is_dir():
                continue
            with self.lock:
                try:
                    sounds = self._read(folder.name)
                except Invalid:
                    continue
                stuck = [s for s in sounds if s.get('status') == 'working']
                for sound in stuck:
                    sound.update(status='failed', error=STOPPED, updatedAt=now())
                if stuck:
                    self._write(folder.name, sounds)

    def get(self, series_id, sound_id):
        sound = next((s for s in self._read(series_id) if s.get('id') == identifier(sound_id)), None)
        if sound is None:
            raise Invalid(MISSING)
        return sound

    def ready(self, series_id):
        """The sounds a game can use, each with the path of its file."""
        folder = self.folder(series_id)
        return [{**s, 'path': folder / s['id'] / s['file']} for s in self._read(series_id)
                if s.get('status') == 'ready' and s.get('file')]

    def free(self):
        return free_library(self.sfx_folder, self.bgm_folder)

    def listing(self, series_id):
        self.studio.series.get(series_id)
        free = self.free()
        return {'sounds': [public(s) for s in self._read(series_id)], 'rates': RATES, 'priceAsOf': PRICE_AS_OF,
                'seconds': {kind: {'least': low, 'most': high, 'usual': usual} for kind, (low, high, usual) in SECONDS.items()},
                'falConnected': bool(self.studio.fal.keys.status().get('connected')), 'needKey': NO_KEY,
                'free': {kind: _listed(free[kind]) for kind in KINDS}, 'gameFolder': GAME_FOLDER}

    def _new(self, series_id, spec, **fields):
        with self.lock:
            sounds = self._read(series_id)
            if len(sounds) >= MAX_SOUNDS:
                raise Invalid(f'소리는 시리즈마다 {MAX_SOUNDS}개까지 둘 수 있어요.')
            if any(s['name'].lower() == spec['name'].lower() for s in sounds):
                raise Invalid('같은 이름의 소리가 이미 있어요. 다른 이름을 써 주세요.')
            stamp = now()
            sound = {'id': uid(), **spec, 'status': 'new', 'source': 'fal', 'free': None, 'request': {}, 'file': None,
                     'error': None, 'createdAt': stamp, 'updatedAt': stamp, **fields}
            sounds.append(sound)
            self._write(series_id, sounds)
            return copy.deepcopy(sound)

    def add(self, series_id, data):
        """A sound to make with fal.ai. Nothing is sent or paid yet: that is make()."""
        self.studio.series.get(series_id)
        return self._new(series_id, clean_spec(data))

    def use_free(self, series_id, data):
        """One of the app's own sounds under a name of the game's: copied (music is converted), ready at once."""
        self.studio.series.get(series_id)
        if not isinstance(data, dict) or data.get('kind') not in KINDS:
            raise Invalid('소리 정보를 확인해 주세요.')
        source = next((item for item in self.free()[data['kind']] if item['id'] == data.get('free')), None)
        if source is None:
            raise Invalid('앱에 들어 있는 소리를 다시 골라 주세요.')
        least, most, _ = SECONDS[data['kind']]
        seconds = min(most, max(least, float(source.get('duration') or least)))
        spec = clean_spec({**data, 'prompt': data.get('prompt') or source.get('use') or '', 'seconds': seconds})
        sound = self._new(series_id, spec, source='free', free=source['id'])
        try:
            target = self.folder(series_id) / sound['id']
            target.mkdir(parents=True, exist_ok=True)
            if source['path'].suffix.lower() in AUDIO_FILES:
                name = 'sound' + source['path'].suffix.lower()
                shutil.copy2(source['path'], target / name)
            else:
                name = self.convert(source['path'], target)
        except (OSError, Invalid) as error:
            self.remove(series_id, sound['id'])
            raise Invalid(f'앱에 들어 있는 소리를 꺼내지 못했어요. {error}') from None
        return self._change(series_id, sound['id'], lambda s: s.update(status='ready', file=name))

    def _convert(self, source, folder):
        """The app's own music as a file Unity reads: OGG, or WAV where this ffmpeg has no OGG encoder. → file name."""
        ffmpeg = self.studio.media.ffmpeg
        for name, options in (('sound.ogg', ['-c:a', 'libvorbis', '-q:a', '4']), ('sound.wav', ['-c:a', 'pcm_s16le'])):
            try:
                done = subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', str(source), '-vn', *options, str(folder / name)],
                                      capture_output=True, timeout=120, creationflags=NO_WINDOW)
            except (OSError, subprocess.SubprocessError) as error:
                raise Invalid(f'ffmpeg를 실행하지 못했어요. {error}') from None
            if done.returncode == 0 and (folder / name).is_file() and (folder / name).stat().st_size > 1024:
                return name
            (folder / name).unlink(missing_ok=True)
        raise Invalid('ffmpeg가 음악 파일을 바꾸지 못했어요.')

    def remove(self, series_id, sound_id):
        """Out of the list and the app's own files. What was already copied into the game stays there."""
        with self.lock:
            sounds = self._read(series_id)
            sound = next((s for s in sounds if s.get('id') == identifier(sound_id)), None)
            if sound is None:
                raise Invalid(MISSING)
            if sound.get('status') == 'working':
                raise Invalid('만드는 중인 소리예요. 끝난 뒤에 지워 주세요.')
            self._write(series_id, [s for s in sounds if s is not sound])
        shutil.rmtree(self.folder(series_id) / sound_id, ignore_errors=True)
        return self.listing(series_id)

    # Making one with fal.

    def make(self, series_id, sound_id, data):
        sound = self.get(series_id, sound_id)
        if sound.get('source') != 'fal' or sound.get('status') == 'ready':
            raise Invalid('이미 준비된 소리예요.')
        if not sound['prompt']:
            raise Invalid('어떤 소리인지 글로 써 주세요.')
        if any(j.get('resourceId') == sound_id and j['status'] in ('queued', 'running') for j in list(self.studio.jobs.jobs.values())):
            raise Invalid('이 소리는 이미 만드는 중이에요.')
        if (sound.get('request') or {}).get('state') == 'submitting':
            raise Invalid(paid.UNSURE)
        if (data or {}).get('confirmUsd') != quote_usd(sound):
            raise Invalid('금액이 바뀌었어요. 새 금액을 확인한 뒤 다시 눌러 주세요.')
        if not self.studio.fal.keys.status().get('connected'):
            raise Invalid(NO_KEY)
        self._change(series_id, sound_id, lambda s: s.update(status='working', error=None))

        def run(progress, cancel):
            try:
                self._run(series_id, sound_id, progress, cancel)
            except Exception as exc:
                self._change(series_id, sound_id, lambda s: s.update(status='failed', error=str(exc)[:300]))
                raise
            return {'soundId': sound_id}

        return self.studio.jobs.submit('sound-make', run, None, sound_id)

    def release(self, series_id, sound_id):
        """The creator checked fal.ai and chose to send an uncertain or failed request again (it may be billed twice)."""
        def apply(sound):
            if sound.get('status') == 'working':
                raise Invalid('만드는 중인 소리예요. 끝난 뒤에 눌러 주세요.')
            if (sound.get('request') or {}).get('state') in ('submitting', 'failed'):
                sound['request'] = {}
            if sound.get('status') == 'failed':
                sound.update(status='new', error=None)
        self._change(series_id, sound_id, apply)
        return self.listing(series_id)

    def _run(self, series_id, sound_id, progress, cancel):
        sound, client = self.get(series_id, sound_id), self.client()
        progress(.1, f'{KIND_LABELS[sound["kind"]]} 만드는 중')

        def save(**fields):
            return self._change(series_id, sound_id, lambda s: s.setdefault('request', {}).update(fields))['request']

        result = paid.answer(client, sound.get('request'), save,
                             lambda: self._change(series_id, sound_id, lambda s: s.update(request={})),
                             ENDPOINTS[sound['kind']], payload(sound), price_usd(sound),
                             lambda: self.studio.check_cancel(cancel), poll=self.poll, deadline=self.deadline)
        url = paid.file_url(result, 'audio')
        if not url:
            raise Invalid('소리 파일을 받지 못했어요.')
        tail = '.' + url.split('?')[0].rsplit('.', 1)[-1].lower()
        name = 'sound' + (tail if tail in AUDIO_FILES else '.mp3')
        target = self.folder(series_id) / sound_id / name
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(name + '.part')
        client.download(url, part)
        part.replace(target)
        self._change(series_id, sound_id, lambda s: s.update(status='ready', file=name, error=None))

    def audio_path(self, series_id, sound_id):
        sound = self.get(series_id, sound_id)
        path = self.folder(series_id) / sound['id'] / sound['file'] if sound.get('file') else None
        if not path or not path.is_file():
            raise Invalid('이 소리에는 아직 파일이 없어요.')
        return path

    def free_path(self, kind, free_id):
        """One of the app's own sounds, to listen to before choosing it."""
        item = next((i for i in self.free().get(kind, []) if i['id'] == free_id), None)
        if item is None:
            raise Invalid(MISSING)
        return item['path']

    # Into the game.

    def place(self, series_id, unity_root):
        """Put every ready sound into the game (those not there yet).
        → {'sounds': [{'name', 'path' (under the project)}], 'changed': whether anything was written}."""
        root, placed, changed = Path(unity_root), [], False
        if not (root / 'Assets').is_dir():
            return {'sounds': [], 'changed': False}
        for sound in self.ready(series_id):
            if not sound['path'].is_file():
                continue
            target = root / GAME_FOLDER / (sound['name'] + sound['path'].suffix.lower())
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(sound['path'], target)
                changed = True
            placed.append({'name': sound['name'], 'path': f'{GAME_FOLDER}/{target.name}'})
        return {'sounds': placed, 'changed': changed}


def in_game(sounds, root):
    """The ready sounds whose file is in the game folder, each with that path: [(sound, 'Assets/Audio/Aion/Hit.mp3')]."""
    found = []
    for sound in sounds:
        path = f'{GAME_FOLDER}/{sound["name"]}{Path(sound["file"]).suffix.lower()}'
        if (Path(root) / path).is_file():
            found.append((sound, path))
    return found
