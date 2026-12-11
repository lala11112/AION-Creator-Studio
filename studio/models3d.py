"""3D models for a series' game, made by fal.ai from a few words or brought in as files.

A model is made in steps, each one paid request saved before the app waits for it (as tts.py does), so a lost
connection is recovered by fetching that same request, never by paying again:

  image   the words become one concept picture (a prop from three quarters; a character from the front in an A-pose),
          drawn by the picture model chosen in the settings (images.py)
  mesh    the picture becomes a textured mesh: a prop a game-ready GLB, a character a low-poly humanoid
  rig     characters only: a skeleton, walking and running, and up to ten moves from Meshy's animation library

A model the creator already has (made elsewhere, bought, or made by another tool) joins as files instead. Either
way the files live in the app's folder for the series and are copied into the game (Assets/Models3D/<Name>/) before
a scene is built; the work order then tells the AI what is there (gamekit.py). GLB files need Unity's glTFast
package, which is added to the game's package list when the first one is placed.
"""
import copy
import json
import re
import shutil
import threading
import time
from pathlib import Path

from . import images, models3d_unity
from .fal import FalError
from .store import Invalid, atomic_json, identifier, now, uid

# IMAGE is the default picture model; the one in use is the settings' (images.chosen).
IMAGE, PROP, CHARACTER, RIG = (images.DEFAULT, 'speridlabs/idol/max', 'meshy/t2.5/image-to-3d',
                               'meshy/rigging/multi-animation')
# USD per request (fal pricing, checked 2026-12-08). The picture's price is the chosen model's (images.price); this
# one is the default model's.
PRICES = {'image': images.MODELS[images.DEFAULT]['usd'], 'prop': .20, 'character': .80, 'rig': .80}
PRICE_AS_OF = '2026-12-08'
KINDS = ('prop', 'character')
MAX_MODELS = 40
MAX_MOVES = 10
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,30}')
GAME_FOLDER = 'Assets/Models3D'
GLTFAST = ('com.unity.cloud.gltfast', '6.21.0')
MODEL_FILES = ('.glb', '.fbx')
IMAGE_FILES = ('.png', '.jpg', '.jpeg')
MAX_FILE_BYTES = 200 * 1024 * 1024
STEPS = ('image', 'mesh', 'rig')
STEP_LABELS = {'image': '컨셉 그림 그리는 중', 'mesh': '3D 모델 만드는 중', 'rig': '뼈대와 움직임 붙이는 중'}
# Moves a game character usually needs, from Meshy's animation library (https://docs.meshy.ai/en/api/animation-library).
MOVES = {0: ('Idle', '서 있기'), 89: ('Combat_Stance', '전투 자세'), 14: ('Run_02', '달리기'), 16: ('RunFast', '빠르게 달리기'),
         112: ('Monster_Walk', '괴물 걸음'), 119: ('Slow_Orc_Walk', '무거운 걸음'), 4: ('Attack', '베기'),
         97: ('Left_Slash', '왼쪽 베기'), 92: ('Double_Combo_Attack', '2연속 베기'), 105: ('Triple_Combo_Attack', '3연속 베기'),
         91: ('Double_Blade_Spin', '회전 베기'), 100: ('Rightward_Spin', '오른쪽 회전'), 102: ('Sword_Judgment', '내려찍기'),
         99: ('Reaping_Swing', '크게 휘두르기'), 128: ('Heavy_Hammer_Swing', '망치 휘두르기'),
         127: ('Charged_Ground_Slam', '땅 내려치기'), 86: ('Basic_Jump', '점프'), 158: ('Roll_Dodge', '구르기'),
         156: ('Stand_Dodge', '피하기'), 178: ('Hit_Reaction', '맞기'), 187: ('Knock_Down', '쓰러지기'), 8: ('Dead', '죽기'),
         59: ('Victory_Cheer', '승리'), 88: ('Chest_Pound_Taunt', '도발'), 51: ('Shouting_Angrily', '포효'),
         101: ('Sword_Shout', '검 들고 외치기'), 125: ('Charged_Spell_Cast', '기 모으기'), 206: ('Spartan_Kick', '발차기')}
DEFAULT_MOVES = (89, 16, 4, 92, 158, 178, 8)
# Moves that go round and round (the rest play once and hold their last pose).
LOOPING = {'Idle', 'Combat_Stance', 'Run_02', 'RunFast', 'Monster_Walk', 'Slow_Orc_Walk', 'Walking', 'Running'}
PIVOTS = ('bottom', 'center')
KIT_ASSEMBLY = 'Aion.Models3D'
BONE = re.compile(rb'([\x20-\x7e]{1,60})\x00\x01Model.{0,40}?LimbNode', re.S)
# "보스가 한 손에 든다" in a prop's description drew the boss holding it, and the mesh was both (real run 12/9): the
# words say the thing stands alone whoever the description says uses it.
PROP_WORDS = ('{prompt}. A single game asset shown in a three-quarter front view, the whole object inside the frame with a '
              'margin. Only the object itself: nobody and nothing holds, wears or uses it in the picture, even when the '
              'description says who does. Stylized 3D game asset render, clean shapes, matte materials. Isolated object '
              'on a plain flat light gray background, soft even lighting, no shadow, no text.')
CHARACTER_WORDS = ('Full-body character design for a 3D game: {prompt}. A humanoid with clearly separated arms and legs, '
                   'standing straight in a symmetric A-pose: arms straight and held about 40 degrees away from the body, '
                   'open empty hands, legs slightly apart, feet flat on the ground. Exact front view, the whole body '
                   'inside the frame with a margin. Stylized 3D game character render, clean shapes, matte materials. '
                   'Plain flat light gray background, soft even lighting, no cast shadow, no weapon in the hands, no text.')
STOPPED = '앱이 꺼지면서 만들기가 멈췄어요. 다시 누르면 보낸 요청은 그대로 이어서 받아요.'
NO_KEY = 'fal.ai 키를 연결하면 글로 3D 모델을 만들 수 있어요. 이미 가진 모델 파일은 [파일로 넣기]로 넣어요.'


def clean_spec(data, base=None):
    """What the creator asked for: a file-safe name, a label, what it looks like, how big it is in the game (a
    character's height, a prop's longest side), which way it is turned, where its origin is, and a character's moves."""
    if not isinstance(data, dict):
        raise Invalid('3D 모델 정보를 확인해 주세요.')
    spec = {key: (base or {}).get(key) for key in ('name', 'label', 'prompt', 'kind', 'height', 'moves', 'turn', 'pivot')}
    spec.update({key: data[key] for key in spec if key in data})
    name = spec['name']
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise Invalid('모델 이름은 영어 글자로 시작하고 영어·숫자·밑줄만 31자까지 써 주세요 (예: Hero). 게임 폴더 이름으로 쓰여요.')
    label = spec['label'] if isinstance(spec['label'], str) else ''
    prompt = spec['prompt'] if isinstance(spec['prompt'], str) else ''
    if len(label.strip()) > 40 or len(prompt.strip()) > 800:
        raise Invalid('모델 설명은 800자, 부르는 이름은 40자 안으로 써 주세요.')
    if spec['kind'] not in KINDS:
        raise Invalid('소품인지 캐릭터인지 골라 주세요.')
    height = spec['height'] if spec['height'] is not None else (1.7 if spec['kind'] == 'character' else 1.0)
    if isinstance(height, bool) or not isinstance(height, (int, float)) or not .05 <= height <= 30:
        raise Invalid('키(높이)는 0.05~30미터로 써 주세요.')
    turn = spec['turn'] if spec['turn'] is not None else 0
    if isinstance(turn, bool) or not isinstance(turn, (int, float)) or not -360 <= turn <= 360:
        raise Invalid('돌리는 각도는 -360~360도로 써 주세요.')
    pivot = spec['pivot'] if spec['pivot'] is not None else 'bottom'
    if pivot not in PIVOTS:
        raise Invalid('기준점은 바닥(bottom)이나 가운데(center)로 골라 주세요.')
    moves = spec['moves'] if spec['moves'] is not None else list(DEFAULT_MOVES)
    if not isinstance(moves, list) or len(moves) > MAX_MOVES or any(move not in MOVES for move in moves):
        raise Invalid(f'움직임은 목록에서 {MAX_MOVES}개까지 골라 주세요.')
    moves = [move for index, move in enumerate(moves) if move not in moves[:index]] if spec['kind'] == 'character' else []
    return {'name': name, 'label': label.strip() or name, 'prompt': prompt.strip(), 'kind': spec['kind'],
            'height': float(height), 'moves': moves, 'turn': float(turn), 'pivot': pivot}


def steps_of(model):
    """The paid steps a model goes through, in order."""
    return STEPS if model['kind'] == 'character' else STEPS[:2]


def step_price(model, step, prices=PRICES):
    return prices[model['kind'] if step == 'mesh' else step]


def owed(model):
    """The steps still to pay for (a step sent but unanswered is waited for, not paid again)."""
    done = model.get('steps') or {}
    return [step for step in steps_of(model) if (done.get(step) or {}).get('state') not in ('pending', 'done')]


def quote_usd(model, prices=PRICES):
    return round(sum(step_price(model, step, prices) for step in owed(model)), 2)


def image_payload(model, endpoint=IMAGE):
    words = (CHARACTER_WORDS if model['kind'] == 'character' else PROP_WORDS).format(prompt=model['prompt'].rstrip('. '))
    return images.payload(endpoint, words, '3:4' if model['kind'] == 'character' else '1:1')


def mesh_payload(model, image_url):
    if model['kind'] == 'character':
        return {'image_url': image_url, 'target_polycount': 30000, 'should_texture': True, 'enable_pbr': True,
                'pose_mode': 'a-pose'}
    return {'image_url': image_url, 'image_type': 'synthetic'}


def rig_payload(model, model_url):
    return {'model_url': model_url, 'height_meters': model['height'], 'animation_action_ids': list(model['moves']) or [0]}


def _url(value):
    return value.get('url') if isinstance(value, dict) and isinstance(value.get('url'), str) else None


def image_result(result):
    images = (result or {}).get('images')
    return _url(images[0]) if isinstance(images, list) and images else None


def mesh_result(model, result):
    """→ {'glb' (what the rig step and the game read), 'fbx' (a character's, when given)}."""
    result = result or {}
    if model['kind'] == 'character':
        return {'glb': _url(result.get('model_glb')), 'fbx': _url((result.get('model_urls') or {}).get('fbx'))}
    return {'glb': _url(result.get('game_glb')) or _url(result.get('model_glb')), 'fbx': None}


def rig_result(model, result):
    """→ {'rigged': url (FBX before GLB), 'moves': [{'id', 'name', 'url'}], 'basic': [{'name', 'url'}]}.
    Meshy answers one clip per asked id, in the order asked; walking and running come with every rig."""
    result = result or {}
    rigged = _url(result.get('rigged_character_fbx')) or _url(result.get('rigged_character_glb'))
    moves = []
    clips = result.get('animations') if isinstance(result.get('animations'), list) else []
    for move, clip in zip(model['moves'], clips):
        clip = clip if isinstance(clip, dict) else {}
        url = (_url(clip.get('animation_fbx')) or _url(clip.get('fbx')) or _url(clip.get('animation_glb'))
               or _url(clip.get('glb')) or _url(clip))
        if url:
            moves.append({'id': move, 'name': MOVES[move][0], 'url': url})
    basic = []
    given = result.get('basic_animations') if isinstance(result.get('basic_animations'), dict) else {}
    for name in ('walking', 'running'):
        url = next((_url(given.get(key)) or (given.get(key) if isinstance(given.get(key), str) else None)
                    for key in (f'{name}_fbx', f'{name}_fbx_url', f'{name}_glb', f'{name}_glb_url') if given.get(key)), None)
        if url:
            basic.append({'name': name.capitalize(), 'url': url})
    return {'rigged': rigged, 'moves': moves, 'basic': basic}


def _suffix(url, allowed, default):
    tail = url.split('?')[0].rsplit('.', 1)[-1].lower()
    return f'.{tail}' if f'.{tail}' in allowed else default


def public(model, prices=PRICES):
    """A model as the screen sees it: no request addresses."""
    out = {key: copy.deepcopy(model.get(key)) for key in ('id', 'name', 'label', 'prompt', 'kind', 'height', 'moves', 'turn',
                                                         'pivot', 'status', 'source', 'error', 'files', 'createdAt',
                                                         'updatedAt')}
    done = model.get('steps') or {}
    out['steps'] = {step: (done.get(step) or {}).get('state') or 'todo' for step in steps_of(model)}
    out['usd'] = round(sum((record or {}).get('usd') or 0 for record in done.values()), 2)
    out['quoteUsd'] = quote_usd(model, prices) if model.get('source') != 'file' and model.get('status') != 'ready' else 0
    out['moveNames'] = [{'id': move, 'name': MOVES[move][0], 'label': MOVES[move][1]} for move in model.get('moves') or []]
    return out


class Models3D:
    def __init__(self, studio, client=None, poll=3, deadline=1500):
        self.studio = studio
        self.client = client or (lambda: studio.fal.client())
        self.poll, self.deadline = poll, deadline
        self.lock = threading.RLock()

    # Storage: <data>/models3d/<series id>/models.json and one folder of files per model.

    def folder(self, series_id):
        return self.studio.root / 'models3d' / identifier(series_id)

    def _read(self, series_id):
        try:
            data = json.loads((self.folder(series_id) / 'models.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return []
        return [m for m in data.get('models', []) if isinstance(m, dict)] if isinstance(data, dict) else []

    def _write(self, series_id, models):
        folder = self.folder(series_id)
        folder.mkdir(parents=True, exist_ok=True)
        atomic_json(folder / 'models.json', {'models': models})

    def _change(self, series_id, model_id, apply):
        with self.lock:
            models = self._read(series_id)
            model = next((m for m in models if m.get('id') == model_id), None)
            if model is None:
                raise Invalid('3D 모델을 찾지 못했어요.')
            apply(model)
            model['updatedAt'] = now()
            self._write(series_id, models)
            return copy.deepcopy(model)

    def recover(self):
        """Models an app that closed left 'working': no job is making them any more, and as they are they can be
        neither made again nor removed. They become 'failed' with their steps kept, so a request that was sent is
        fetched and not paid for twice. Called once, when the app starts."""
        root = self.studio.root / 'models3d'
        for folder in sorted(root.iterdir()) if root.is_dir() else []:
            if not folder.is_dir():
                continue
            with self.lock:
                try:
                    models = self._read(folder.name)
                except Invalid:
                    continue
                stuck = [m for m in models if m.get('status') == 'working']
                for model in stuck:
                    model.update(status='failed', error=STOPPED, updatedAt=now())
                if stuck:
                    self._write(folder.name, models)

    def get(self, series_id, model_id):
        model = next((m for m in self._read(series_id) if m.get('id') == identifier(model_id)), None)
        if model is None:
            raise Invalid('3D 모델을 찾지 못했어요.')
        return model

    def ready(self, series_id):
        """The models a game can use, with the folder their files are in."""
        folder = self.folder(series_id)
        return [{**m, 'folder': folder / m['id']} for m in self._read(series_id) if m.get('status') == 'ready']

    def prices(self):
        """What each step costs now: the picture is the chosen picture model's."""
        return {**PRICES, 'image': images.price(self.studio.settings)}

    def listing(self, series_id):
        self.studio.series.get(series_id)
        prices = self.prices()
        return {'models': [public(m, prices) for m in self._read(series_id)], 'prices': prices, 'priceAsOf': PRICE_AS_OF,
                'imageModel': images.name(self.studio.settings),
                'falConnected': bool(self.studio.fal.keys.status().get('connected')), 'needKey': NO_KEY,
                'moves': [{'id': move, 'name': name, 'label': label} for move, (name, label) in MOVES.items()],
                'defaultMoves': list(DEFAULT_MOVES), 'maxMoves': MAX_MOVES, 'gameFolder': GAME_FOLDER}

    def add(self, series_id, data):
        self.studio.series.get(series_id)
        spec = clean_spec(data)
        with self.lock:
            models = self._read(series_id)
            if len(models) >= MAX_MODELS:
                raise Invalid(f'3D 모델은 시리즈마다 {MAX_MODELS}개까지 둘 수 있어요.')
            if any(m['name'].lower() == spec['name'].lower() for m in models):
                raise Invalid('같은 이름의 모델이 이미 있어요. 다른 이름을 써 주세요.')
            stamp = now()
            model = {'id': uid(), **spec, 'status': 'new', 'source': 'fal', 'steps': {}, 'files': {}, 'error': None,
                     'createdAt': stamp, 'updatedAt': stamp}
            models.append(model)
            self._write(series_id, models)
        return self.listing(series_id)

    def update(self, series_id, model_id, data):
        """Change what a model is called and how it stands in the game (label, words, size, turn, origin). Its name
        (the game's folder), its kind and a made character's moves stay: they are what the files were made as."""
        self.studio.series.get(series_id)
        if not isinstance(data, dict):
            raise Invalid('3D 모델 정보를 확인해 주세요.')
        current = self.get(series_id, model_id)
        if current.get('status') == 'working':
            raise Invalid('만드는 중인 모델이에요. 끝난 뒤에 고쳐 주세요.')
        wanted = {key: data[key] for key in ('label', 'prompt', 'height', 'turn', 'pivot') if key in data}
        if 'prompt' in wanted and wanted['prompt'] != current.get('prompt') and (current.get('steps') or {}).get('image'):
            # The picture was already drawn from the old words; new words would describe a model that is not this one.
            if current.get('source') != 'file' and current.get('status') != 'ready':
                raise Invalid('이미 그림을 그린 모델이에요. 다른 생김새는 새 모델로 만들어 주세요.')
        spec = clean_spec({**wanted, 'moves': current.get('moves') or []}, base=current)
        self._change(series_id, model_id, lambda m: m.update({key: spec[key] for key in ('label', 'prompt', 'height', 'turn', 'pivot')}))
        return self.listing(series_id)

    def remove(self, series_id, model_id):
        """Out of the list and the app's own files. What was already copied into the game stays there: the game may
        use it, and taking it out is the creator's to do in Unity."""
        with self.lock:
            models = self._read(series_id)
            model = next((m for m in models if m.get('id') == identifier(model_id)), None)
            if model is None:
                raise Invalid('3D 모델을 찾지 못했어요.')
            if model.get('status') == 'working':
                raise Invalid('만드는 중인 모델이에요. 끝난 뒤에 지워 주세요.')
            self._write(series_id, [m for m in models if m is not model])
        shutil.rmtree(self.folder(series_id) / model_id, ignore_errors=True)
        return self.listing(series_id)

    # Making one with fal.

    def make(self, series_id, model_id, data):
        model = self.get(series_id, model_id)
        if model.get('source') == 'file' or model.get('status') == 'ready':
            raise Invalid('이미 준비된 모델이에요.')
        if not model['prompt']:
            raise Invalid('어떤 모델인지 글로 써 주세요.')
        if any(j.get('resourceId') == model_id and j['status'] in ('queued', 'running') for j in list(self.studio.jobs.jobs.values())):
            raise Invalid('이 모델은 이미 만드는 중이에요.')
        if any((record or {}).get('state') == 'submitting' for record in (model.get('steps') or {}).values()):
            raise Invalid('fal.ai에 접수됐는지 모르는 요청이 있어요. fal.ai 대시보드에서 확인한 뒤 [다시 만들어도 돼요]를 눌러 주세요.')
        # only='image': just the concept picture, to look at before the mesh (and its price) is decided.
        only = (data or {}).get('only')
        if only not in (None, 'image') or (only and 'image' not in owed(model)):
            raise Invalid('이 모델은 그림을 이미 그렸어요.')
        prices = self.prices()
        usd = step_price(model, 'image', prices) if only else quote_usd(model, prices)
        if (data or {}).get('confirmUsd') != usd:
            raise Invalid('금액이 바뀌었어요. 새 금액을 확인한 뒤 다시 눌러 주세요.')
        if not self.studio.fal.keys.status().get('connected'):
            raise Invalid(NO_KEY)
        self._change(series_id, model_id, lambda m: m.update(status='working', error=None))

        def run(progress, cancel):
            try:
                self._run(series_id, model_id, progress, cancel, only)
            except Exception as exc:
                self._change(series_id, model_id, lambda m: m.update(status='failed', error=str(exc)[:300]))
                raise
            return {'modelId': model_id}

        return self.studio.jobs.submit('model-make', run, None, model_id)

    def release(self, series_id, model_id):
        """The creator checked fal.ai and chose to send an uncertain or failed step again (it may be billed twice)."""
        def apply(model):
            if model.get('status') == 'working':
                raise Invalid('만드는 중인 모델이에요. 끝난 뒤에 눌러 주세요.')
            steps = model.get('steps') or {}
            for step in list(steps):
                if steps[step].get('state') in ('submitting', 'failed'):
                    del steps[step]
            if model.get('status') == 'failed':  # what failed is gone with its step: the card stops saying it
                model.update(status='new', error=None)
        self._change(series_id, model_id, apply)
        return self.listing(series_id)

    def _step(self, series_id, model_id, step, **fields):
        def apply(model):
            model.setdefault('steps', {}).setdefault(step, {}).update(fields)
        return self._change(series_id, model_id, apply)

    def _answer(self, series_id, model_id, step, endpoint, payload, client, cancel):
        """One paid request, sent once: marked before sending, kept when fal's answer is lost, waited for to the end."""
        model = self.get(series_id, model_id)
        record = (model.get('steps') or {}).get(step) or {}
        if record.get('state') == 'done':
            return record['result']
        if record.get('state') != 'pending':
            self._step(series_id, model_id, step, state='submitting', usd=step_price(model, step, self.prices()),
                       endpoint=endpoint, at=now())
            try:
                request = client.submit(endpoint, payload)
            except FalError as exc:
                if not exc.uncertain:   # refused: nothing queued or billed, so the step is simply not done yet
                    self._change(series_id, model_id, lambda m: m.get('steps', {}).pop(step, None))
                raise
            record = self._step(series_id, model_id, step, state='pending', request=request)['steps'][step]
        request, deadline = record['request'], time.monotonic() + self.deadline
        while True:
            self.studio.check_cancel(cancel)
            state = client.status(request['statusUrl'])
            if state.get('status') == 'COMPLETED':
                if state.get('error') or state.get('errorType'):
                    self._step(series_id, model_id, step, state='failed')
                    raise FalError('fal.ai가 끝내지 못했어요: ' + str(state.get('error') or state.get('errorType')), code='fal_generation')
                break
            if state.get('status') not in ('IN_QUEUE', 'IN_PROGRESS'):
                self._step(series_id, model_id, step, state='failed')
                raise FalError('fal.ai 요청이 실패했어요: ' + str(state.get('error') or state.get('status')), code='fal_generation')
            if time.monotonic() > deadline:
                raise FalError('오래 걸리고 있어요. 잠시 뒤 다시 눌러 이어서 받아 주세요.', uncertain=True)
            time.sleep(self.poll)
        result = client.result(request['responseUrl']) or {}
        self._step(series_id, model_id, step, state='done', result=result)
        return result

    def _fetch(self, client, url, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + '.part')
        client.download(url, part)
        part.replace(target)

    def _run(self, series_id, model_id, progress, cancel, only=None):
        client, folder = self.client(), self.folder(series_id) / model_id
        model = self.get(series_id, model_id)
        count = len(steps_of(model))
        files = dict(model.get('files') or {})

        def said(step):
            progress(steps_of(model).index(step) / count + .1 / count, STEP_LABELS[step])

        said('image')
        # A picture already sent is fetched from the model it was sent to (its record); a new one goes to the chosen one.
        drawer = images.chosen(self.studio.settings)
        picture = image_result(self._answer(series_id, model_id, 'image', drawer, image_payload(model, drawer), client, cancel))
        if not picture:
            raise FalError('컨셉 그림을 받지 못했어요.', code='fal_response')
        if not files.get('concept'):
            name = 'concept' + _suffix(picture, IMAGE_FILES, '.png')
            self._fetch(client, picture, folder / name)
            files['concept'] = name
            self._change(series_id, model_id, lambda m: m.update(files=dict(files)))
        if only == 'image':
            # The picture is all that was asked and paid for: the model waits, as new, for its mesh.
            self._change(series_id, model_id, lambda m: m.update(status='new', error=None))
            return
        said('mesh')
        endpoint = CHARACTER if model['kind'] == 'character' else PROP
        mesh = mesh_result(model, self._answer(series_id, model_id, 'mesh', endpoint, mesh_payload(model, picture), client, cancel))
        if not mesh['glb']:
            raise FalError('3D 모델을 받지 못했어요.', code='fal_response')
        if model['kind'] == 'character':
            said('rig')
            rig = rig_result(model, self._answer(series_id, model_id, 'rig', RIG, rig_payload(model, mesh['glb']), client, cancel))
            if not rig['rigged']:
                raise FalError('뼈대를 붙인 모델을 받지 못했어요.', code='fal_response')
            files['model'] = 'rigged' + _suffix(rig['rigged'], MODEL_FILES, '.fbx')
            self._fetch(client, rig['rigged'], folder / files['model'])
            clips = []
            for clip in [*rig['basic'], *rig['moves']]:
                self.studio.check_cancel(cancel)
                name = f'anim_{clip["name"]}' + _suffix(clip['url'], MODEL_FILES, '.fbx')
                self._fetch(client, clip['url'], folder / name)
                clips.append({'name': clip['name'], 'file': name, 'loop': clip['name'] in LOOPING,
                              **({'id': clip['id']} if 'id' in clip else {})})
            files['animations'] = clips
            files['bones'] = bone_names(folder / files['model'])
        else:
            files['model'] = 'model.glb'
            self._fetch(client, mesh['glb'], folder / files['model'])
        self._change(series_id, model_id, lambda m: m.update(files=files, status='ready', error=None))

    # Bringing one in as files.

    def import_files(self, series_id, data):
        """A model the creator already has: {'name', 'label', 'prompt', 'kind', 'height', 'model': path,
        'concept': path?, 'animations': [{'name', 'path'}]?}. The files are copied into the app's folder."""
        self.studio.series.get(series_id)
        if not isinstance(data, dict):
            raise Invalid('3D 모델 정보를 확인해 주세요.')
        spec = clean_spec({**data, 'moves': []})
        source = self._local(data.get('model'), MODEL_FILES, '모델 파일은 .glb나 .fbx로 골라 주세요.')
        concept = self._local(data.get('concept'), IMAGE_FILES, '그림은 PNG나 JPG로 골라 주세요.') if data.get('concept') else None
        clips = []
        for item in data.get('animations') or []:
            if not isinstance(item, dict) or not isinstance(item.get('name'), str) or not NAME.fullmatch(item['name']):
                raise Invalid('움직임 이름은 영어·숫자·밑줄로 써 주세요 (예: Run).')
            clips.append((item['name'], self._local(item.get('path'), MODEL_FILES, '움직임 파일은 .glb나 .fbx로 골라 주세요.'),
                          item.get('id') if item.get('id') in MOVES else None,
                          item['loop'] if isinstance(item.get('loop'), bool) else item['name'] in LOOPING))
        if len({clip[0].lower() for clip in clips}) != len(clips):  # each is kept as a file named after it
            raise Invalid('같은 이름의 움직임이 두 번 있어요. 이름을 다르게 써 주세요.')
        with self.lock:
            models = self._read(series_id)
            if len(models) >= MAX_MODELS:
                raise Invalid(f'3D 모델은 시리즈마다 {MAX_MODELS}개까지 둘 수 있어요.')
            if any(m['name'].lower() == spec['name'].lower() for m in models):
                raise Invalid('같은 이름의 모델이 이미 있어요. 다른 이름을 써 주세요.')
            model_id, stamp = uid(), now()
            folder = self.folder(series_id) / model_id
            folder.mkdir(parents=True)
            files = {'model': ('rigged' if clips else 'model') + source.suffix.lower()}
            shutil.copy2(source, folder / files['model'])
            if concept:
                files['concept'] = 'concept' + concept.suffix.lower()
                shutil.copy2(concept, folder / files['concept'])
            if clips:
                files['animations'] = []
                for name, path, move, loop in clips:
                    kept = f'anim_{name}{path.suffix.lower()}'
                    shutil.copy2(path, folder / kept)
                    files['animations'].append({'name': name, 'file': kept, 'loop': loop,
                                                **({'id': move} if move is not None else {})})
                files['bones'] = bone_names(folder / files['model'])
            usd = data.get('usd')
            steps = {'file': {'state': 'done', 'usd': float(usd)}} if isinstance(usd, (int, float)) and not isinstance(usd, bool) \
                and 0 <= usd <= 100 else {}
            models.append({'id': model_id, **spec, 'moves': [c[2] for c in clips if c[2] is not None], 'status': 'ready',
                           'source': 'file', 'steps': steps, 'files': files, 'error': None, 'createdAt': stamp, 'updatedAt': stamp})
            self._write(series_id, models)
        return self.listing(series_id)

    @staticmethod
    def _local(value, allowed, message):
        if not isinstance(value, str) or not value or value.startswith(('\\\\', '//')) or not Path(value).is_absolute():
            raise Invalid('파일은 이 PC의 전체 경로로 골라 주세요.')
        path = Path(value)
        if path.suffix.lower() not in allowed or not path.is_file():
            raise Invalid(message)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise Invalid('파일이 너무 커요 (200MB까지).')
        return path

    def concept_path(self, series_id, model_id):
        model = self.get(series_id, model_id)
        name = (model.get('files') or {}).get('concept')
        path = self.folder(series_id) / model['id'] / name if name else None
        if not path or not path.is_file():
            raise Invalid('이 모델에는 그림이 없어요.')
        return path

    # Into the game.

    def place(self, series_id, unity_root):
        """Put every ready model into the game: its files (those not there yet), the list Unity reads, the app's two
        scripts that turn the files into prefabs, and the package that reads GLB files.
        → {'models': [{'name', 'folder' (under the project), 'copied'}], 'changed': whether anything was written}."""
        root, placed, glb, changed = Path(unity_root), [], False, False
        models = self.ready(series_id)
        if not models or not (root / 'Assets').is_dir():
            return {'models': [], 'changed': False}
        for model in models:
            files = model.get('files') or {}
            names = [files.get('model'), *(clip['file'] for clip in files.get('animations') or [])]
            target, copied = root / GAME_FOLDER / model['name'], 0
            for name in filter(None, names):
                glb = glb or name.lower().endswith('.glb')
                source = model['folder'] / name
                if source.is_file() and not (target / name).exists():
                    target.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target / name)
                    copied += 1
            changed = changed or copied > 0
            placed.append({'name': model['name'], 'folder': f'{GAME_FOLDER}/{model["name"]}', 'copied': copied})
        listed = json.dumps({'models': [unity_entry(m) for m in models]}, ensure_ascii=False, indent=2) + '\n'
        for name, content in (*models3d_unity.FILES, ('models.json', listed)):
            changed = _write_text(root / GAME_FOLDER / name, content) or changed
        changed = add_reference(root) or changed
        if glb:
            changed = add_gltfast(root) or changed
        return {'models': placed, 'changed': changed}


def unity_entry(model):
    """One model as the game's Assets/Models3D/models.json lists it (models3d_unity.ModelsImport reads it)."""
    files = model.get('files') or {}
    return {'name': model['name'], 'kind': model['kind'], 'height': model['height'], 'turn': model.get('turn') or 0,
            'pivot': model.get('pivot') or 'bottom', 'model': files.get('model') or '',
            'animations': [{'name': clip['name'], 'file': clip['file'], 'loop': bool(clip.get('loop', clip['name'] in LOOPING))}
                           for clip in files.get('animations') or []]}


def bone_names(path):
    """The bones of a rigged FBX file, in the file's order (for the work order: where a sword or an effect attaches)."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    names = []
    for match in BONE.finditer(data):
        name = match.group(1).decode('latin-1')
        if name not in names:
            names.append(name)
    return names[:80]


def _write_text(path, content):
    """Write a text file unless it already says this. → whether it was written."""
    try:
        if path.read_text(encoding='utf-8') == content:
            return False
    except (OSError, ValueError):
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf-8', newline='\n')
    return True


def add_reference(unity_root):
    """A game the app made keeps its code in its own assembly (Assets/Scripts/Game.asmdef): let it see ModelClips."""
    path = Path(unity_root) / 'Assets' / 'Scripts' / 'Game.asmdef'
    try:
        assembly = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return False
    wanted = assembly.get('references') if isinstance(assembly, dict) else None
    if not isinstance(wanted, list) or KIT_ASSEMBLY in wanted:
        return False
    wanted.append(KIT_ASSEMBLY)
    try:
        path.write_text(json.dumps(assembly, indent=4) + '\n', encoding='utf-8')
    except OSError:
        return False
    return True


def add_gltfast(unity_root):
    """Unity reads .glb through its glTFast package: add it to the game's package list unless it is there.
    Returns whether the list changed (Unity then fetches the package from its own registry)."""
    path = Path(unity_root) / 'Packages' / 'manifest.json'
    try:
        manifest = json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return False
    wanted = manifest.get('dependencies') if isinstance(manifest, dict) else None
    if not isinstance(wanted, dict) or GLTFAST[0] in wanted:
        return False
    wanted[GLTFAST[0]] = GLTFAST[1]
    try:
        path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    except OSError:
        return False
    return True
