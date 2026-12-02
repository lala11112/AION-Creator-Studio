"""Spoken lines of an episode and their voices: one line = one audio file (my recording or a character's TTS).

A line's key carries its scene, speaker, text and which repeat of that text it is (not its position), so
rewriting a line asks for a new take while untouched lines keep theirs, even when lines are inserted above.
Caption timing later comes from these files' lengths, not speech recognition.
"""
import hashlib
import shutil
import subprocess
import uuid
from pathlib import Path

from .materials import line_code
from .production import CREATOR, SPEAKER
from .store import EXTENSIONS, Invalid, now

MIN_SECONDS, MAX_SECONDS = .3, 600
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def split_lines(script):
    """(speaker, text) in order; a line belongs to the last [speaker] above it (same rule as scriptRules.ts)."""
    lines, speaker = [], None
    for raw in (script or '').splitlines():
        match = SPEAKER.match(raw.strip())
        if match:
            speaker = match.group(1).strip()
        elif raw.strip() and speaker:
            lines.append((speaker, raw.strip()))
    return lines


def line_key(scene_id, speaker, text, occurrence):
    return hashlib.sha1('\x1f'.join((scene_id, speaker, text, str(occurrence))).encode('utf-8')).hexdigest()[:16]


def voice_lines(project, creator=CREATOR):
    """Every spoken line; my lines (the series' creator speaks them) carry a shot-list code like S2-L3 for
    takes recorded elsewhere and dropped into the materials folder."""
    voices = ((project.get('voice') or {}).get('lines')) or {}
    out = []
    for scene_no, scene in enumerate(project.get('scenes', []), 1):
        seen, mine = {}, 0
        for index, (speaker, text) in enumerate(split_lines(scene.get('script'))):
            occurrence = seen[(speaker, text)] = seen.get((speaker, text), -1) + 1
            key = line_key(scene['id'], speaker, text, occurrence)
            own = speaker == creator
            mine += own
            out.append({'key': key, 'sceneId': scene['id'], 'index': index, 'speaker': speaker, 'text': text,
                        'mine': own, 'voice': voices.get(key), 'sceneNo': scene_no,
                        'lineNo': mine if own else None, 'code': line_code(scene_no, mine) if own else None})
    return out


def to_wav(ffmpeg, source, target):
    """Any recorded or generated audio to 48 kHz mono WAV; refuses files without a readable audio stream."""
    done = subprocess.run([str(ffmpeg), '-v', 'error', '-y', '-i', str(source), '-vn', '-ac', '1', '-ar', '48000',
                           '-c:a', 'pcm_s16le', str(target)], capture_output=True, timeout=300, creationflags=NO_WINDOW)
    if done.returncode != 0 or not Path(target).is_file():
        raise Invalid('녹음 파일을 읽지 못했어요. 다시 녹음해 주세요.')


class VoiceService:
    def __init__(self, studio):
        self.studio = studio

    def _lines(self, project):
        return voice_lines(project, self.studio.creator_of(project))

    def lines(self, project_id):
        return {'lines': self._lines(self.studio.store.get(project_id))}

    def _line(self, project_id, key):
        line = next((l for l in self._lines(self.studio.store.get(project_id)) if l['key'] == key), None)
        if not line:
            raise Invalid('이 대사는 대본에서 바뀌었거나 없어요. 화면을 새로 고쳐 주세요.')
        return line

    def attach(self, project_id, key, audio, source, extra=None, require_line=True):
        """Store an audio file as the voice of one line (converted to WAV) and return the project.

        A paid TTS result is kept under its key even if the line was rewritten meanwhile (require_line=False)."""
        if require_line:
            line = self._line(project_id, key)
        else:
            line = ((self.studio.store.get(project_id).get('voice') or {}).get('lines') or {}).get(key) or {}
        work = self.studio.store.project_dir(project_id) / 'tmp' / uuid.uuid4().hex
        work.mkdir(parents=True)
        try:
            wav = work / f'line-{key}.wav'
            to_wav(self.studio.media.ffmpeg, audio, wav)
            duration = self.studio.media.probe(wav)['duration']
            if not MIN_SECONDS <= duration <= MAX_SECONDS:
                raise Invalid('대사 녹음이 너무 짧거나 길어요. 0.3초~10분으로 다시 녹음해 주세요.')
            asset, _ = self.studio.store.import_asset(project_id, wav, {'voice': {'key': key, 'source': source}})
        finally:
            shutil.rmtree(work, ignore_errors=True)
        record = {'assetId': asset['id'], 'source': source, 'duration': duration, 'speaker': line.get('speaker', ''),
                  'text': line.get('text', ''), 'at': now(), **(extra or {})}

        def apply(project):
            project.setdefault('voice', {}).setdefault('lines', {})[key] = record
        return self.studio.store.mutate(project_id, apply)

    def attach_file(self, project_id, data):
        """A take recorded anywhere (another PC, a phone) for one line: converted and kept in the project, so the
        line keeps its voice even if the materials folder changes later."""
        raw = data.get('path') or ''
        if not isinstance(raw, str) or raw.startswith(('\\\\', '//')):
            raise Invalid('이 PC에 있는 녹음 파일을 골라 주세요. 다른 PC의 파일은 자료 폴더(동기화 폴더·USB)로 가져와요.')
        path = Path(raw)
        if not path.is_absolute() or not path.is_file():
            raise Invalid('녹음 파일을 찾지 못했어요. 파일 위치를 다시 골라 주세요.')
        if path.suffix.lower() not in EXTENSIONS['audio'] | EXTENSIONS['video']:
            raise Invalid('녹음 파일(wav·mp3·m4a·aac·flac·ogg)을 골라 주세요. 소리가 든 영상도 돼요.')
        return self.attach(project_id, data.get('key'), path, 'file', {'file': path.name})

    def record(self, project_id, key, stream, length):
        """A take from the prompter (any container the browser recorded)."""
        self._line(project_id, key)
        if not isinstance(length, int) or not 0 < length <= 200 * 1024 * 1024:
            raise Invalid('녹음 파일 크기가 올바르지 않아요.')
        work = self.studio.store.project_dir(project_id) / 'tmp' / uuid.uuid4().hex
        work.mkdir(parents=True)
        try:
            upload = work / 'take.bin'
            with upload.open('wb') as out:
                remaining = length
                while remaining:
                    chunk = stream.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise Invalid('녹음 파일이 끝까지 오지 않았어요. 다시 녹음해 주세요.')
                    out.write(chunk)
                    remaining -= len(chunk)
            return self.attach(project_id, key, upload, 'record')
        finally:
            shutil.rmtree(work, ignore_errors=True)
