"""What a series brings into its Unity game before a scene is built, and what the AI is told about it.

  - the creator's own Asset Store packages (series['assetPacks'], unitypackage.py): effects, shaders, tools
  - the series' 3D models (models3d.py): made by fal.ai or brought in as files

prepare() puts in what is not there yet and, with the Editor open and the Unity CLI on this PC, waits until Unity
has read the files and made the models' prefabs, so the scene's checkpoint commit holds them. brief() is the work
order's section: only what is really in the game folder is named, so the AI is never sent looking for a file that
is not there.
"""
import json
import time
from collections import OrderedDict
from pathlib import Path, PurePosixPath

from . import unitypackage
from . import sounds as sound_kit
from .models3d import GAME_FOLDER, LOOPING
from .store import Invalid, atomic_json
from .unity_drive import Editor, can_drive

PLACED_COMMIT = '딸깍 PD: 3D 모델과 유니티 에셋 넣기'
SETTLE_SECONDS = 1200          # a first import of a few hundred MB of models and textures takes minutes
ASK_EVERY = 15
LISTED_PREFABS = 60
BUILD = ('UnityEditor.AssetDatabase.Refresh(); '
         'var kit = System.Type.GetType("Aion.Models3D.EditorTools.ModelsImport, Assembly-CSharp-Editor"); '
         'if (kit == null) return -1; '
         'return (int)kit.GetMethod("Build").Invoke(null, new object[] { false });')
RESOLVE = 'UnityEditor.PackageManager.Client.Resolve(); return 1;'


def _marks(studio, series_id):
    return Path(studio.root) / 'gamekit' / f'{series_id}.json'


def _placed(studio, series_id, root):
    """Which packages the app already unpacked into this game: a file its user deleted since is not put back."""
    try:
        data = json.loads(_marks(studio, series_id).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get('game') != str(root) or not isinstance(data.get('packs'), dict):
        return {}
    return data['packs']


def packs_in_game(series, root, folder=None, cache=None):
    """The series' packages that are on this PC, each with what it holds and how much of it is in the game:
    [{'id', 'name', 'publisher', 'files', 'present', 'prefabs', 'folders'}]."""
    found = []
    for pack_id in (series or {}).get('assetPacks') or []:
        try:
            path = unitypackage.locate(pack_id, folder)
            held = unitypackage.summary(path, cache)
        except Invalid:
            continue
        parts = PurePosixPath(pack_id).parts
        absent = unitypackage.missing(held['paths'], root)
        found.append({'id': pack_id, 'name': Path(pack_id).stem, 'publisher': parts[0] if len(parts) > 1 else '',
                      'files': held['files'], 'present': held['files'] - len(absent), 'folders': held['folders'],
                      'prefabs': [item for item in held['prefabs'] if (Path(root) / item).is_file()]})
    return found


def prepare(studio, series, root, cancel=None, folder=None, editor=None, pause=time.sleep, say=None):
    """Put the series' packages and models into the Unity project at root.
    → {'packs': [{'id', 'written'}], 'models': [...], 'changed': bool, 'notes': [what could not be done]}."""
    root, series = Path(root), series or {}
    out = {'packs': [], 'models': [], 'changed': False, 'notes': []}
    if not series.get('id') or not (root / 'Assets').is_dir():
        return out
    say = say or (lambda text: None)
    cache = Path(studio.root) / 'cache' / 'unitypackage'
    placed = dict(_placed(studio, series['id'], root))
    for pack_id in series.get('assetPacks') or []:
        name = Path(pack_id).stem
        try:
            path = unitypackage.locate(pack_id, folder)
            stat = path.stat()
            mark = f'{stat.st_size}:{int(stat.st_mtime)}'
            if placed.get(pack_id) == mark:
                continue
            say(f'유니티 에셋 «{name}»을 게임에 넣는 중')
            done = unitypackage.extract(path, root, cancel)
            unitypackage.summary(path, cache)
        except Invalid as refused:
            if cancel is not None and cancel.is_set():
                raise
            out['notes'].append(f'유니티 에셋 «{name}»을 넣지 못했어요. {refused}')
            continue
        placed[pack_id] = mark
        out['packs'].append({'id': pack_id, 'written': done['written']})
        out['changed'] = out['changed'] or done['written'] > 0
    marks = _marks(studio, series['id'])
    marks.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(marks, {'game': str(root), 'packs': placed})
    models = getattr(studio, 'models3d', None)
    if models is not None:
        try:
            done = models.place(series['id'], root)
            out['models'], out['changed'] = done['models'], out['changed'] or done['changed']
        except OSError as error:
            out['notes'].append(f'3D 모델을 게임에 넣지 못했어요. {error}')
    sounds = getattr(studio, 'sounds', None)
    if sounds is not None:
        try:
            out['changed'] = sounds.place(series['id'], root)['changed'] or out['changed']
        except OSError as error:
            out['notes'].append(f'소리 파일을 게임에 넣지 못했어요. {error}')
    wanted = [root / GAME_FOLDER / model['name'] / f'{model["name"]}.prefab' for model in out['models']]
    if (out['changed'] or any(not path.is_file() for path in wanted)) and (editor is not None or can_drive(root)):
        say('유니티가 새 파일을 읽는 중 (처음에는 몇 분 걸려요)')
        if not settle(root, wanted, cancel=cancel, editor=editor, pause=pause):
            lost = [path.parent.name for path in wanted if not path.is_file()]
            if lost:
                out['notes'].append('유니티가 아직 프리팹을 만들지 못한 3D 모델이 있어요: ' + ', '.join(lost))
        out['changed'] = True
    return out


def settle(root, wanted, cancel=None, editor=None, pause=time.sleep, seconds=SETTLE_SECONDS):
    """Have the open Editor take the new files in, until every prefab the app's importer makes is there.
    → whether they all are. Commands fail while Unity imports or reloads the game's code: asked again."""
    editor = editor or Editor(root)
    try:
        editor.command('editor', 'set_auto_tick', '--enabled', 'true')   # an Editor in the background keeps working
    except Invalid:
        return all(path.is_file() for path in wanted)
    try:
        try:
            editor.eval(RESOLVE, timeout=60)   # a package the models need (glTFast) is fetched by Unity itself
        except Invalid:
            pass
        deadline, asked, quiet = time.monotonic() + seconds, 0.0, 0
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                raise Invalid('제작을 멈췄어요.')
            if time.monotonic() - asked >= ASK_EVERY:
                asked = time.monotonic()
                try:
                    built = editor.eval(BUILD, timeout=600)
                except Invalid:
                    built = None
                # Nothing left to build twice in a row, and every prefab is there: Unity is done.
                quiet = quiet + 1 if built == 0 or (isinstance(built, dict) and built.get('result') in (0, '0')) else 0
                if quiet >= 2 and all(path.is_file() for path in wanted):
                    return True
                if not wanted and quiet >= 1:
                    return True
            pause(1)
        return all(path.is_file() for path in wanted)
    finally:
        try:
            editor.command('editor', 'set_auto_tick', '--enabled', 'false')
        except Invalid:
            pass


def _moves(model):
    clips = (model.get('files') or {}).get('animations') or []
    return ' · '.join(clip['name'] + ('(반복)' if clip.get('loop', clip['name'] in LOOPING) else '') for clip in clips)


def _grouped(paths):
    """Prefab paths by folder: 'Assets/X/Prefabs: A, B, C'."""
    folders = OrderedDict()
    for item in paths[:LISTED_PREFABS]:
        path = PurePosixPath(item)
        folders.setdefault(str(path.parent), []).append(path.stem)
    return [f'{folder}: {", ".join(names)}' for folder, names in folders.items()]


def summary(studio, series):
    """What the series has for its game, for the AI that writes topics and scripts (brief() is the builder's): the
    models that are made, a character with its moves, and the names of the packages picked. None when there is
    neither. A script written without it said a rigged character 'has no bones' (real run 12/9)."""
    series, models = series or {}, []
    kit = getattr(studio, 'models3d', None)
    if kit is not None and series.get('id'):
        for model in kit.ready(series['id']):
            item = {'name': model.get('label') or model['name'], 'kind': model['kind']}
            moves = [clip['name'] for clip in (model.get('files') or {}).get('animations') or []]
            if moves:
                item['moves'] = moves
            models.append(item)
    packs = [Path(pack).stem for pack in series.get('assetPacks') or [] if isinstance(pack, str)]
    if not models and not packs:
        return None
    return {**({'models': models} if models else {}), **({'assetPacks': packs} if packs else {})}


def brief(studio, series, root, folder=None):
    """The work order's words about what the app put into the game ('' when there is nothing)."""
    root, series, parts = Path(root), series or {}, []
    models = []
    kit = getattr(studio, 'models3d', None)
    if kit is not None and series.get('id'):
        models = [m for m in kit.ready(series['id']) if (root / GAME_FOLDER / m['name']).is_dir()]
    if models:
        lines = [
            f'3D 모델 (폴더 {GAME_FOLDER})',
            f'- 모델마다 바로 쓸 프리팹이 있다: {GAME_FOLDER}/<이름>/<이름>.prefab. 크기는 아래 미터에 맞춰져 있고 원점은 '
            '바닥 가운데(캐릭터는 발바닥)다. 프리팹이 없으면 메뉴 Tools/딸깍 PD/3D 모델 프리팹 다시 만들기를 실행한다.',
            '- 모델 원본 파일(.fbx·.glb)과 이 프리팹, Assets/Models3D/Runtime·Editor의 스크립트는 고치지 않는다. 바꿀 것이 '
            '있으면 이 프리팹을 자식으로 둔 새 프리팹이나 오브젝트에서 한다(콜라이더·스크립트·무기 붙이기 등).',
        ]
        if any(m['kind'] == 'character' for m in models):
            lines.append(
                '- 캐릭터 프리팹의 맨 위에 ModelClips 컴포넌트(네임스페이스 Aion.Models3D)가 있다. Animator Controller를 만들지 '
                '않고 이것으로 움직임을 튼다: Play("이름", 섞는 초, 빠르기), Length("이름"), Finished, Normalized, '
                'Current, SetSpeed(빠르기), Bone("RightHand"). 움직임은 제자리에서 재생되니 이동과 회전은 스크립트로 한다. '
                '게임 코드(Assets/Scripts의 Game 어셈블리)는 Aion.Models3D를 이미 참조한다.')
        for model in models:
            character = model['kind'] == 'character'
            size = f'키 {model["height"]:g}m' if character else f'가장 긴 쪽 {model["height"]:g}m'
            pivot = ', 원점은 가운데' if model.get('pivot') == 'center' else ''
            line = f'- {model["name"]} «{model["label"]}» — {"캐릭터" if character else "소품"}, {size}{pivot}.'
            if model.get('prompt'):
                line += f' 생김새: {model["prompt"][:160]}'
            lines.append(line)
            if character:
                bones = (model.get('files') or {}).get('bones') or []
                lines.append(f'  움직임: {_moves(model) or "없음"}' + (f'\n  뼈: {", ".join(bones)}' if bones else ''))
        parts.append('\n'.join(lines))
    packs = [pack for pack in packs_in_game(series, root, folder, Path(studio.root) / 'cache' / 'unitypackage')
             if pack['present']]
    if packs:
        lines = ['유니티 에셋 (이 채널 주인이 가진 Asset Store 에셋)',
                 '- 이펙트·셰이더는 새로 만들기 전에 여기 있는 것을 먼저 쓴다. 프리팹은 Instantiate해서 쓰고, 에셋 폴더 안의 '
                 '파일은 고치거나 옮기지 않는다. 색·크기를 바꾸려면 복사본이나 인스턴스에서 바꾼다.']
        for pack in packs:
            lines.append(f'- {pack["name"]}' + (f' ({pack["publisher"]})' if pack['publisher'] else '')
                         + f' — 폴더 {", ".join(pack["folders"][:3])}')
            lines.extend(f'  프리팹 {group}' for group in _grouped(pack['prefabs']))
        parts.append('\n'.join(lines))
    sounds = getattr(studio, 'sounds', None)
    heard = sound_kit.in_game(sounds.ready(series['id']), root) if sounds is not None and series.get('id') else []
    if heard:
        lines = [f'소리 (폴더 {sound_kit.GAME_FOLDER})',
                 '- AudioSource로 튼다. 효과음은 PlayOneShot, 배경 음악은 loop를 켜고 목소리를 가리지 않게 작게(볼륨 0.3 안팎) 튼다. '
                 '파일은 고치거나 옮기지 않는다.']
        for sound, path in heard:
            kind = '배경 음악' if sound['kind'] == 'music' else '효과음'
            lines.append(f'- {path} «{sound["label"]}» — {kind}, {sound["seconds"]:g}초' + (', 반복' if sound.get('loop') else ''))
        parts.append('\n'.join(lines))
    if not parts:
        return ''
    return '이 게임에 딸깍 PD가 넣어 둔 것 (장면에 맞으면 새로 만들지 말고 이것을 쓴다)\n\n' + '\n\n'.join(parts)

