"""Production board: the work each confirmed cut needs, and whether this PC is ready to do it.

Game cuts (dev, demo, camera) are built and filmed here by AION. Screen recordings, camera footage and photos are
the creator's to record on any computer; each gets a shot-list code (S2-C1) to name the file after.
"""
import re
import statistics
import subprocess

from . import ai_router
from .ai import AIError
from .materials import cut_code
from .store import GAME_SOURCES

CREATOR = '하이작'
SPEAKER = re.compile(r'^\[([^\]\n]{1,20})\]\s*$')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
FILE_TASKS = {'screen': '화면 녹화', 'manual': '직접 촬영', 'image': '사진·스크린샷'}
MINE = ('record', 'manual', 'screen', 'image')


def speaker_lines(script):
    """Spoken lines per speaker; a line belongs to the last [speaker] above it."""
    counts, speaker = {}, None
    for line in (script or '').splitlines():
        match = SPEAKER.match(line.strip())
        if match:
            speaker = match.group(1).strip()
        elif line.strip() and speaker:
            counts[speaker] = counts.get(speaker, 0) + 1
    return counts


def needs_game(scene):
    return any(c.get('source') in GAME_SOURCES for c in scene.get('cuts') or [])


def _task(scene, kind, label, cut_id=None):
    return {'id': f"{scene['id']}-{kind}-{cut_id or 'scene'}", 'kind': kind, 'cutId': cut_id, 'label': label,
            'status': 'waiting'}


def build_board(project, creator=CREATOR):
    scenes, mine = [], []
    for scene_no, scene in enumerate(project.get('scenes', []), 1):
        cuts = scene.get('cuts') or []
        tasks = []
        if needs_game(scene):
            tasks.append(_task(scene, 'implement', 'AI가 게임 고치기'))
        for cut_no, cut in enumerate(cuts, 1):
            source = cut['source']
            if source == 'dev':
                tasks.append(_task(scene, 'dev_record', '개발 과정 녹화', cut['id']))
            elif source in ('demo', 'camera'):
                tasks.append(_task(scene, 'capture', '자동 촬영', cut['id']))
            elif source in FILE_TASKS:
                tasks.append({**_task(scene, source, FILE_TASKS[source], cut['id']),
                              'code': cut_code(scene_no, cut_no), 'content': cut.get('content', '')})
        lines = speaker_lines(scene.get('script'))
        if lines.get(creator):
            tasks.append(_task(scene, 'record', f'내 대사 녹음 {lines[creator]}줄'))
        others = sum(n for name, n in lines.items() if name != creator)
        if others:
            tasks.append(_task(scene, 'tts', f'캐릭터 TTS {others}줄'))
        mine += [t for t in tasks if t['kind'] in MINE]
        scenes.append({'sceneId': scene['id'], 'title': scene.get('title', ''), 'tasks': tasks})
    return {'scenes': scenes, 'mine': mine}


def process_running(name):
    # tasklist prints in the console code page; the image name is ASCII, so compare bytes.
    try:
        done = subprocess.run(['tasklist', '/FI', f'IMAGENAME eq {name}', '/NH'], capture_output=True,
                              timeout=10, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return name.lower().encode('ascii') in (done.stdout or b'').lower()


def scene_time(durations):
    """How long a scene takes on this PC, from the seconds finished scenes took: None below two scenes. From five on,
    the shortest and the longest are left out so one odd scene does not stretch the range."""
    if len(durations) < 2:
        return None
    kept = sorted(durations)
    if len(kept) >= 5:
        kept = kept[1:-1]
    return {'low': round(kept[0]), 'high': round(kept[-1]), 'typical': round(statistics.median(kept)), 'count': len(durations)}


def python_readiness(studio):
    """A Python series needs only its game AI: no Unity, OBS or git."""
    try:
        label = ai_router.choose(studio, 'game')['label']
    except AIError as exc:
        return [{'id': 'ai', 'ok': False, 'message': str(exc)}]
    return [{'id': 'ai', 'ok': True, 'message': f'{label}가 준비돼 있어요. 게임은 {label}가 만들어요.'}]


def readiness(ai_row, unity_running, obs_running, context, obs_scene=True):
    """ai_row: the row of the AI that fixes the game ({'id': 'ai', 'ok', 'message'}, ai_router.readiness_row).
    obs_scene: whether the series names an OBS scene; without one OBS is not needed (build.py films the editor's window)."""
    game = context.get('game') or {}
    if not game.get('path'):
        git = (False, '시리즈 설정에서 게임 프로젝트 폴더를 지정해 주세요. 게임 컷은 게임이 연결된 시리즈에서만 만들어요.')
    elif not game.get('isGit'):
        git = (False, '게임 프로젝트가 git 저장소가 아니에요. 되돌리기를 쓰려면 git이 필요해요.')
    elif game.get('dirty'):
        git = (False, '게임 프로젝트에 저장(커밋)하지 않은 변경이 있어요. 정리한 뒤 다시 확인해 주세요.')
    else:
        git = (True, '게임 프로젝트가 깨끗한 상태예요.')
    rows = [('unity', unity_running, '유니티가 켜져 있어요.', '유니티에서 게임 프로젝트를 열어 주세요.'),
            ('obs', obs_running, 'OBS가 켜져 있어요.', 'OBS를 켜 주세요. 개발 과정 녹화에 써요.') if obs_scene else
            ('obs', True, 'OBS 없이 유니티 창을 빨리 감기로 찍어요.', '')]
    return [{'id': key, 'ok': ok, 'message': good if ok else bad} for key, ok, good, bad in rows] \
        + [dict(ai_row), {'id': 'git', 'ok': git[0], 'message': git[1]}]
