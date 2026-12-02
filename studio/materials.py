"""Materials folder: files recorded on other computers (screen recordings, phone or camera clips, photos, voice
takes) that reach a folder this PC can see, such as a synced cloud drive (Google Drive, OneDrive) or a USB stick.

The folder is only read; links and junctions inside it are not followed. Files are listed newest first. Videos and
photos go on a cut, voice takes on a line: picked from the list, suggested by the AI draft, or matched by name when
a file starts with its shot-list code (S2-C1 for scene 2 cut 1, S2-L3 for my third line in scene 2).
"""
import datetime as dt
import os
import re
import stat
import threading
from pathlib import Path

from .store import EXTENSIONS, Invalid

LIMIT = 300
DEPTH = 2  # the folder itself and two levels of subfolders
PROBE_LIMIT = 80
PROMPT_LIMIT = 40
SKIP_NAMES = {'desktop.ini', 'thumbs.db', '.ds_store'}
REPARSE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
KIND_OF = {ext: kind for kind, extensions in EXTENSIONS.items() for ext in extensions}
KINDS = ('video', 'image', 'audio')
# "S2-C1 엑셀 화면.mp4", "s02_c01.png", "장면2-컷1.mov", "S2-L3.m4a", "장면 2 대사 3.wav"
CODE = re.compile(r'^\s*(?:s|장면)\s*0*(\d{1,3})\s*[-_. ]?\s*(c|컷|l|대사)\s*0*(\d{1,3})(?!\d)', re.I)


def cut_code(scene_no, cut_no):
    return f'S{scene_no}-C{cut_no}'


def line_code(scene_no, line_no):
    return f'S{scene_no}-L{line_no}'


def parse_code(name):
    """('cut' | 'line', scene number, cut or line number) when a file name starts with a shot-list code."""
    match = CODE.match(Path(name).stem)
    if not match:
        return None
    kind = 'cut' if match.group(2).lower() in ('c', '컷') else 'line'
    return kind, int(match.group(1)), int(match.group(3))


def check_folder(path):
    if not isinstance(path, str) or not path.strip():
        raise Invalid('자료 폴더를 시리즈 설정에서 정해 주세요.')
    if path.startswith(('\\\\', '//')):
        raise Invalid('네트워크 공유 경로는 쓸 수 없어요. 구글 드라이브·OneDrive 같은 동기화 폴더나 USB를 골라 주세요.')
    folder = Path(path)
    if not folder.is_absolute() or not folder.is_dir():
        raise Invalid('자료 폴더를 찾지 못했어요. USB가 빠졌거나 폴더 이름이 바뀌었는지 확인해 주세요.')
    return folder


def _linked(entry):
    try:
        if entry.is_symlink():
            return True
        return bool(getattr(entry.stat(follow_symlinks=False), 'st_file_attributes', 0) & REPARSE)
    except OSError:
        return True


def _iso(timestamp):
    return dt.datetime.fromtimestamp(timestamp, dt.timezone.utc).isoformat()


def list_materials(path, limit=LIMIT, depth=DEPTH):
    """Media files in the folder, newest first, and how many there are in all."""
    folder = check_folder(path)
    found, stack = [], [(folder, 0)]
    while stack:
        current, level = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            if name.startswith(('.', '~$')) or name.lower() in SKIP_NAMES or _linked(entry):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    if level < depth:
                        stack.append((Path(entry.path), level + 1))
                    continue
                kind = KIND_OF.get(Path(name).suffix.lower())
                if not kind:
                    continue
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            path_ = Path(entry.path)
            found.append({'path': str(path_), 'name': name, 'relative': path_.relative_to(folder).as_posix(),
                          'kind': kind, 'size': info.st_size, 'modified': info.st_mtime})
    found.sort(key=lambda m: m['modified'], reverse=True)
    return found[:limit], len(found)


def for_prompt(items, limit=PROMPT_LIMIT):
    """The newest materials as the AI sees them (ids m1…), and the id → material map to resolve its choices."""
    chosen = [m for m in items if m['kind'] in ('video', 'image')][:limit]
    listed, ids = [], {}
    for index, material in enumerate(chosen, 1):
        key = f'm{index}'
        ids[key] = material
        entry = {'id': key, 'name': material['relative'], 'kind': material['kind']}
        if material.get('duration'):
            entry['seconds'] = round(material['duration'], 1)
        listed.append(entry)
    return listed, ids


def match(plan, lines, items):
    """Files named after shot-list codes: newest video or photo per empty cut, newest audio per unvoiced line."""
    coded = {}
    for material in items:  # newest first, so the first file seen for a code wins
        code = parse_code(material['name'])
        if code and code not in coded and (code[0] == 'line') == (material['kind'] == 'audio'):
            coded[code] = material
    cuts = {c['cutId']: coded[('cut', c['sceneNo'], c['cutNo'])] for c in plan
            if c['kind'] == 'file' and not c['footage'] and ('cut', c['sceneNo'], c['cutNo']) in coded}
    voiced = {l['key']: coded[('line', l['sceneNo'], l['lineNo'])] for l in lines
              if l.get('lineNo') and not l['voice'] and ('line', l['sceneNo'], l['lineNo']) in coded}
    return {'cuts': cuts, 'lines': voiced}


class MaterialsService:
    def __init__(self, studio):
        self.studio = studio
        self.lock = threading.Lock()
        self.durations = {}  # (path, size, mtime) → seconds, so a refresh does not probe every file again

    @staticmethod
    def folder_of(series):
        return (series or {}).get('materialsPath') or ''

    def summary(self, series):
        """Counts only (no probing): cheap enough for the series screen."""
        path = self.folder_of(series)
        empty = {'path': path, 'connected': bool(path), 'available': False, 'counts': dict.fromkeys(KINDS, 0),
                 'total': 0, 'latest': None, 'error': None}
        if not path:
            return empty
        try:
            items, total = list_materials(path)
        except Invalid as exc:
            return {**empty, 'error': str(exc)}
        return {**empty, 'available': True, 'total': total,
                'counts': {kind: sum(1 for m in items if m['kind'] == kind) for kind in KINDS},
                'latest': _iso(items[0]['modified']) if items else None}

    def items(self, series, probe=True):
        items, total = list_materials(self.folder_of(series))
        out = []
        for index, material in enumerate(items):
            seconds = self._duration(material) if probe and material['kind'] != 'image' and index < PROBE_LIMIT else None
            out.append({**material, 'modified': _iso(material['modified']), 'duration': seconds})
        return {'path': self.folder_of(series), 'items': out, 'total': total}

    def _duration(self, material):
        key = (material['path'], material['size'], material['modified'])
        with self.lock:
            if key in self.durations:
                return self.durations[key]
        try:
            seconds = float(self.studio.media.probe(Path(material['path'])).get('duration') or 0) or None
        except Exception:  # an unreadable or still-syncing file is listed without a length
            seconds = None
        with self.lock:
            self.durations[key] = seconds
        return seconds

    def series_items(self, series_id):
        return self.items(self.studio.series.get(series_id))

    def match(self, project_id):
        """Attach every file named after a shot-list code to its empty cut or unvoiced line, as one job."""
        project = self.studio.store.get(project_id)
        series = self.studio.series.of_project(project)
        items = self.items(series, probe=False)['items']
        plan = self.studio.footage.plan(project_id)['cuts']
        lines = self.studio.voice.lines(project_id)['lines']
        found = match(plan, lines, items)
        if not found['cuts'] and not found['lines']:
            raise Invalid('자료 폴더에서 이름이 맞는 파일을 찾지 못했어요. 파일 이름을 촬영 목록의 번호(예: S2-C1, S2-L3)로 시작해 주세요.')

        def run(progress, cancel):
            total = len(found['cuts']) + len(found['lines'])
            done = 0
            for cut_id, material in found['cuts'].items():
                self.studio.check_cancel(cancel)
                progress(done / total, f'컷 소재 연결 중 · {material["name"]}')
                self.studio.footage.attach(project_id, {'cutId': cut_id, 'path': material['path'], 'via': 'code'})
                done += 1
            for key, material in found['lines'].items():
                self.studio.check_cancel(cancel)
                progress(done / total, f'녹음 파일 연결 중 · {material["name"]}')
                self.studio.voice.attach_file(project_id, {'key': key, 'path': material['path']})
                done += 1
            return {'cuts': len(found['cuts']), 'lines': len(found['lines'])}

        return self.studio.jobs.submit('materials-match', run, project_id, 'materials')
