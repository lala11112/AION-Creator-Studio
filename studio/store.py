"""Revisioned local projects. Originals are copied, never edited in place."""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import math
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path


class Invalid(ValueError):
    pass


class Conflict(Invalid):
    pass


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


REPLACE_TRIES, REPLACE_PAUSE = 60, .05   # three seconds


def replace_file(temporary, path, pause=time.sleep):
    """os.replace that waits out another reader. On Windows a file somebody has open cannot be replaced for that
    instant (an antivirus scan, a sync or backup tool, a search indexer, a script reading it): one such instant ended
    a scene's build six minutes in, because a job's progress could not be written (real run 12/9)."""
    for attempt in range(REPLACE_TRIES):
        try:
            return os.replace(temporary, path)
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            pause(REPLACE_PAUSE)


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uid() + '.tmp')
    try:
        with temporary.open('w', encoding='utf-8') as out:
            json.dump(value, out, ensure_ascii=False, indent=2, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        replace_file(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


DEFAULT_STYLE = {'fontFamily': 'Pretendard', 'fontSize': 48, 'captionColor': '#ffffff',
                 'captionPosition': 'bottom', 'stroke': 3, 'voiceVolume': 1,
                 'originalVolume': 0.3, 'bgmVolume': 0.16}
FUN_IDS = ('laugh', 'tension', 'achieve', 'empathy', 'learn')
# dev/demo/camera need a connected game project; screen/manual/image are files recorded anywhere and brought in.
CUT_SOURCES = ('dev', 'demo', 'camera', 'screen', 'manual', 'image', 'concept')
GAME_SOURCES = ('dev', 'demo', 'camera')
FILE_SOURCES = ('screen', 'manual', 'image')
CUT_CAMERAS = ('game', 'side', 'top', 'diagonal', 'closeup', 'orbit')
DEFAULT_EPISODE = {'topic': None, 'topicCandidates': [], 'recipe': None, 'recipeSuggestion': None, 'flow': [],
                   'confirmedAt': None}
DEFAULT_SCENE = {'title': '새 장면', 'script': '', 'speaker': '', 'description': '', 'shotPrompt': '',
                 'status': 'planned', 'included': True, 'duration': 6, 'videoIn': 0, 'videoOut': None,
                 'videoAssetId': None, 'voiceAssetId': None, 'imageAssetId': None, 'storyboards': [], 'captions': []}
EXTENSIONS = {'video': {'.mp4', '.mov', '.mkv', '.webm', '.avi', '.m4v'},
              'audio': {'.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg'},
              'image': {'.png', '.jpg', '.jpeg', '.webp'}}


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', value):
        raise Invalid('잘못된 항목 ID입니다.')
    return value


def finite(value, low=0, high=864000):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise Invalid('시간과 음량은 허용 범위 안의 숫자여야 합니다.')
    return value


def validate_style(value):
    if not isinstance(value, dict):
        raise Invalid('스타일 정보가 올바르지 않습니다.')
    style = {**DEFAULT_STYLE, **copy.deepcopy(value)}
    for key, lo, hi in [('fontSize', 12, 200), ('stroke', 0, 12), ('voiceVolume', 0, 4),
                        ('originalVolume', 0, 4), ('bgmVolume', 0, 4)]:
        finite(style[key], lo, hi)
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', style['captionColor']):
        raise Invalid('자막 색을 확인해 주세요.')
    if style['captionPosition'] not in ('top', 'center', 'bottom'):
        raise Invalid('자막 위치를 확인해 주세요.')
    if not isinstance(style['fontFamily'], str) or not style['fontFamily'].strip() or len(style['fontFamily']) > 100 or any(c in style['fontFamily'] for c in ',\r\n'):
        raise Invalid('글꼴 이름을 확인해 주세요.')
    for key in ('cutNotes', 'compositionNotes', 'captionNotes', 'referenceNotes'):
        if key in style and (not isinstance(style[key], str) or len(style[key]) > 10000):
            raise Invalid('스타일 설명은 10,000자 이내로 입력해 주세요.')
    if not isinstance(style.get('referenceImages', []), list) or len(style.get('referenceImages', [])) > 5:
        raise Invalid('스타일 참고 이미지는 최대 5장까지 선택해 주세요.')
    return style


class ProjectStore:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / 'projects').mkdir(exist_ok=True)
        self.lock = threading.RLock()

    def project_dir(self, project_id):
        path = (self.root / 'projects' / identifier(project_id)).resolve()
        if path.parent != self.root / 'projects':
            raise Invalid('프로젝트 경로를 확인해 주세요.')
        return path

    def create(self, title, mode, series_id=None):
        if mode not in ('script', 'highlight'):
            raise Invalid('제작 방식을 선택해 주세요.')
        stamp = now()
        project = {'id': uid(), 'title': str(title).strip()[:160] or '제목 없는 영상',
                   'mode': mode, 'revision': 1, 'createdAt': stamp, 'updatedAt': stamp,
                   'style': copy.deepcopy(DEFAULT_STYLE), 'scenes': [], 'assets': [],
                   'bgmAssetId': None, 'highlights': [], 'exports': [], 'episode': copy.deepcopy(DEFAULT_EPISODE)}
        if series_id:
            project['seriesId'] = identifier(series_id)
        with self.lock:
            atomic_json(self.project_dir(project['id']) / 'project.json', project)
        return project

    def get(self, project_id):
        with self.lock:
            directory = self.project_dir(project_id)
            path = directory / 'project.json'
            try:
                value = json.loads(path.read_text(encoding='utf-8'))
                if value['id'] != project_id or not isinstance(value['revision'], int):
                    raise ValueError('invalid project')
                return value
            except FileNotFoundError:
                raise Invalid('프로젝트를 찾을 수 없습니다.')
            except (ValueError, KeyError, TypeError):
                history = sorted((directory / 'history').glob('*.json'), reverse=True)
                for snapshot in history:
                    try:
                        value = json.loads(snapshot.read_text(encoding='utf-8'))
                        if value['id'] != project_id:
                            continue
                        # Preserve damaged data for investigation, restore a complete snapshot.
                        shutil.copy2(path, directory / ('damaged-' + uid() + '.json'))
                        value['revision'] += 1
                        value['recoveryNotice'] = '저장 파일이 손상되어 마지막 정상 사본을 복구했습니다.'
                        atomic_json(path, value)
                        return value
                    except (ValueError, KeyError, TypeError):
                        continue
                raise Invalid('저장 파일을 읽지 못했습니다. 프로젝트 폴더의 사본을 확인해 주세요.')

    def list(self):
        result = []
        for path in (self.root / 'projects').glob('*/project.json'):
            try:
                project = self.get(path.parent.name)
                episode = project.get('episode') or {}
                result.append({k: project[k] for k in ('id', 'title', 'mode', 'revision', 'updatedAt')}
                              | {'seriesId': project.get('seriesId'),
                                 'sceneCount': len(project['scenes']), 'exportCount': len(project['exports']),
                                 # Where the episode flow stands, for the series screen's episode list.
                                 'episode': {'topic': (episode.get('topic') or {}).get('title'), 'recipe': bool(episode.get('recipe')),
                                             'confirmed': bool(episode.get('confirmedAt'))}})
            except Invalid:
                continue
        return sorted(result, key=lambda p: p['updatedAt'], reverse=True)

    def _validate(self, project):
        if not isinstance(project.get('title'), str) or not project['title'].strip() or len(project['title']) > 160:
            raise Invalid('영상 제목은 1~160자로 입력해 주세요.')
        project['style'] = validate_style(project.get('style', {}))
        assets = {a['id'] for a in project['assets']}
        if project.get('bgmAssetId') and project['bgmAssetId'] not in assets:
            raise Invalid('배경음악 파일을 다시 연결해 주세요.')
        scenes = project.get('scenes')
        if not isinstance(scenes, list) or len(scenes) > 1000:
            raise Invalid('장면 목록이 올바르지 않습니다.')
        seen, cut_ids = set(), set()
        for scene in scenes:
            sid = identifier(scene.get('id'))
            if sid in seen:
                raise Invalid('중복된 장면 ID입니다.')
            seen.add(sid)
            for field in ('script', 'description', 'shotPrompt', 'title', 'speaker'):
                if field in scene and (not isinstance(scene[field], str) or len(scene[field]) > 100000):
                    raise Invalid('장면의 텍스트를 확인해 주세요.')
            finite(scene.get('duration', 6), 0.05)
            finite(scene.get('videoIn', 0))
            if scene.get('videoOut') is not None:
                finite(scene['videoOut'], scene.get('videoIn', 0) + 0.01)
            for field in ('videoAssetId', 'voiceAssetId', 'imageAssetId'):
                if scene.get(field) and scene[field] not in assets:
                    raise Invalid('장면에 연결된 미디어를 찾지 못했습니다.')
            if scene.get('mainFun') is not None and scene['mainFun'] not in FUN_IDS:
                raise Invalid('장면의 재미 표시를 다시 골라 주세요.')
            techniques = scene.get('techniques', [])
            if not isinstance(techniques, list) or len(techniques) > 20 or any(not isinstance(t, str) or len(t) > 80 for t in techniques):
                raise Invalid('장면의 기법 표시를 확인해 주세요.')
            cuts = scene.get('cuts', [])
            if not isinstance(cuts, list) or len(cuts) > 50:
                raise Invalid('컷 목록을 확인해 주세요.')
            for cut in cuts:
                cid = identifier(cut.get('id'))
                if cid in cut_ids:
                    raise Invalid('중복된 컷 ID입니다.')
                cut_ids.add(cid)
                if cut.get('source') not in CUT_SOURCES or (cut.get('camera') is not None and cut['camera'] not in CUT_CAMERAS):
                    raise Invalid('컷의 화면 출처나 카메라를 다시 골라 주세요.')
                if not isinstance(cut.get('content'), str) or len(cut['content']) > 2000:
                    raise Invalid('컷의 화면 내용을 확인해 주세요.')
                effects = cut.get('effects', [])
                if not isinstance(effects, list) or len(effects) > 20 or any(not isinstance(e, str) or len(e) > 80 for e in effects):
                    raise Invalid('컷의 화면 효과를 확인해 주세요.')
            captions = scene.get('captions', [])
            if not isinstance(captions, list) or len(captions) > 10000:
                raise Invalid('자막 목록을 확인해 주세요.')
            for caption in captions:
                finite(caption.get('start', 0))
                finite(caption.get('end', 0), caption.get('start', 0) + 0.001)
                if not isinstance(caption.get('text'), str) or len(caption['text']) > 10000:
                    raise Invalid('자막 내용을 확인해 주세요.')
        json.dumps(project, allow_nan=False)

    def _write(self, current, value):
        self._validate(value)
        directory = self.project_dir(current['id'])
        atomic_json(directory / 'history' / f'{current["revision"]:010d}.json', current)
        value['revision'] = current['revision'] + 1
        value['updatedAt'] = now()
        atomic_json(directory / 'project.json', value)
        return copy.deepcopy(value)

    def save(self, project_id, value, expected_revision):
        with self.lock:
            current = self.get(project_id)
            if current['revision'] != expected_revision:
                raise Conflict('다른 창이나 작업에서 변경했습니다. 다시 불러온 뒤 변경해 주세요.')
            value = copy.deepcopy(value)
            # Public project edits cannot change file locations, provenance or completed exports.
            for key in ('id', 'mode', 'createdAt', 'revision', 'assets', 'exports', 'brief', 'briefHistory', 'sceneDraft', 'aiVideoGenerations', 'aiVideoLedger', 'episode', 'production', 'voice', 'footage', 'seriesId', 'fx', 'publish'):
                if key in current:
                    value[key] = copy.deepcopy(current[key])
                else:
                    value.pop(key, None)
            if value.get('episode', {}).get('confirmedAt') and value.get('scenes') != current.get('scenes'):
                value['episode']['confirmedAt'] = None  # the board must only use scenes the user confirmed
            if 'episode' in value and value.get('scenes') != current.get('scenes'):
                value['episode']['linesEditedAt'] = now()  # a new outline would replace these edits: the screen asks first
            return self._write(current, value)

    def mutate(self, project_id, transform):
        with self.lock:
            current = self.get(project_id)
            value = copy.deepcopy(current)
            transform(value)
            return self._write(current, value)

    def add_stream(self, project_id, name, kind, stream, length, metadata=None):
        if not isinstance(length, int) or length <= 0 or length > 100 * 1024**3:
            raise Invalid('파일 크기가 올바르지 않습니다. 최대 100GB까지 지원합니다.')
        suffix = Path(name).suffix.lower()
        if suffix not in EXTENSIONS.get(kind, set()):
            raise Invalid('지원하는 영상·음성·이미지 파일을 선택해 주세요.')
        self.get(project_id)
        asset_id = uid()
        directory = self.project_dir(project_id) / 'assets'
        directory.mkdir(exist_ok=True)
        path = directory / (asset_id + suffix)
        remaining = length
        digest = hashlib.sha256()
        try:
            with path.open('xb') as out:
                while remaining:
                    chunk = stream.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise Invalid('파일 전송이 끝나지 않았습니다. 다시 연결해 주세요.')
                    out.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
            asset = {'id': asset_id, 'name': Path(name).name[:240], 'kind': kind,
                     'relativePath': 'assets/' + path.name, 'size': length,
                     'sha256': digest.hexdigest(), **(metadata or {})}
            project = self.mutate(project_id, lambda p: p['assets'].append(asset))
            return asset, project
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    def import_asset(self, project_id, source, metadata=None):
        source = Path(source)
        if str(source).startswith(('\\\\', '//')) or any(p.lower() in ('.secrets', '.aws', '.ssh', '.codex') for p in source.parts):
            raise Invalid('로컬 미디어 파일을 선택해 주세요.')
        if not source.is_file():
            raise Invalid('원본 파일을 찾을 수 없습니다.')
        kind = next((k for k, extensions in EXTENSIONS.items() if source.suffix.lower() in extensions), None)
        with source.open('rb') as stream:
            return self.add_stream(project_id, source.name, kind, stream, source.stat().st_size, metadata)

    def resolve_asset(self, project_id, asset_id):
        identifier(asset_id)
        project = self.get(project_id)
        asset = next((a for a in project['assets'] if a['id'] == asset_id), None)
        if not asset:
            raise Invalid('미디어 파일을 찾을 수 없습니다.')
        return self._resolve(project_id, asset['relativePath'], 'assets')

    def _resolve(self, project_id, relative_path, folder):
        base = self.project_dir(project_id) / folder
        path = (self.project_dir(project_id) / relative_path).resolve()
        if not path.is_relative_to(base.resolve()) or not path.is_file():
            raise Invalid('미디어 파일이 없거나 경로가 올바르지 않습니다.')
        return path

    def register_export(self, project_id, output, duration, validation, source_revision, ai_video_asset_ids=None, extra=None):
        directory = self.project_dir(project_id) / 'exports'
        directory.mkdir(exist_ok=True)
        output = Path(output).resolve()
        if not output.is_relative_to(directory.resolve()) or not output.is_file():
            raise Invalid('출력 파일 경로가 올바르지 않습니다.')
        ai_ids = list(ai_video_asset_ids or [])
        record = {'id': uid(), 'name': output.name, 'relativePath': output.relative_to(self.project_dir(project_id)).as_posix(),
                  'createdAt': now(), 'duration': duration, 'validation': validation,
                  'sourceRevision': source_revision, 'size': output.stat().st_size,
                  'aiVideoAssetIds': ai_ids, 'syntheticMedia': bool(ai_ids), **(extra or {})}
        self.mutate(project_id, lambda p: p['exports'].append(record))
        return record

    def resolve_export(self, project_id, export_id, part=None):
        """The export's video; with part ('shorts', 'thumbnail'), the file made beside it."""
        identifier(export_id)
        record = next((e for e in self.get(project_id)['exports'] if e['id'] == export_id), None)
        if record and part is not None:
            record = record.get(part) if part in ('shorts', 'thumbnail') and isinstance(record.get(part), dict) else None
        if not record:
            raise Invalid('완성 영상을 찾을 수 없습니다.')
        return self._resolve(project_id, record['relativePath'], 'exports')

    def has_style(self, style_id):
        return any(record['id'] == style_id for record in self.styles())

    def replace_style(self, style_id, name, style):
        with self.lock:
            records = self.styles()
            record = next((r for r in records if r['id'] == style_id), None)
            if not record:
                raise Invalid('저장된 스타일을 찾을 수 없습니다.')
            record.update(name=str(name).strip()[:100] or '내 스타일', style=validate_style(style), updatedAt=now())
            atomic_json(self.root / 'styles.json', records)
            return record

    def styles(self):
        path = self.root / 'styles.json'
        if not path.exists():
            return []
        return json.loads(path.read_text(encoding='utf-8'))

    def add_style(self, name, style):
        with self.lock:
            record = {'id': uid(), 'name': str(name).strip()[:100] or '내 스타일',
                      'style': validate_style(style), 'createdAt': now()}
            records = self.styles()
            records.append(record)
            atomic_json(self.root / 'styles.json', records)
            return record

    def add_style_reference(self, name, stream, length):
        suffix = Path(name).suffix.lower()
        if suffix not in EXTENSIONS['image'] or not 0 < length <= 20 * 1024**2:
            raise Invalid('참고 이미지는 20MB 이하의 PNG·JPEG·WebP 파일을 선택해 주세요.')
        directory = self.root / 'style-references'
        directory.mkdir(exist_ok=True)
        reference_id = uid()
        path = directory / (reference_id + suffix)
        try:
            with path.open('xb') as out:
                remaining = length
                while remaining:
                    chunk = stream.read(min(1024**2, remaining))
                    if not chunk:
                        raise Invalid('참고 이미지 전송이 완료되지 않았습니다.')
                    out.write(chunk)
                    remaining -= len(chunk)
            return {'id': reference_id, 'name': Path(name).name[:240], 'url': '/style-media/' + reference_id}
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    def resolve_style_reference(self, reference_id):
        identifier(reference_id)
        directory = (self.root / 'style-references').resolve()
        paths = list(directory.glob(reference_id + '.*'))
        if len(paths) != 1 or paths[0].resolve().parent != directory or not paths[0].is_file():
            raise Invalid('스타일 참고 이미지를 찾지 못했습니다.')
        return paths[0]
