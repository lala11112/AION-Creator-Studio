"""What an episode's game scenes need that the game does not have yet, and what the creator chose to do about each.

After the outline and before anything is built, the AI lists the 3D models, music and sound effects the scenes
call for, each with one sentence of why. The creator looks at every one and chooses:

  make    have fal.ai make it (models3d.py, sounds.py). Choosing only puts it in the series' list; the paid request
          is the press on its own button, for the amount shown there.
  basic   go without: a model is built from Unity's basic shapes, a sound is one of the app's own free ones (or none).

Nothing here spends money. The list lives in the episode (episode['needs']) and goes when a new draft replaces the
scenes. brief() is the builder's section of the work order: what was chosen, with the files that are really there.
"""
import copy
import re
from pathlib import Path

from . import ai_router, bgm_library, models3d
from . import sounds as sound_kit
from .episode_prompts import _data
from .series_store import game_kind, uses_fal
from .store import Invalid, now, uid

JOB = 'needs-suggest'
KINDS = ('model', 'music', 'sfx')
CHOICES = ('make', 'basic')
MOST = {'model': 4, 'music': 1, 'sfx': 5}
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,23}')
ONLY_UNITY = '재료 고르기는 유니티 게임 시리즈에서 해요.'
NO_SCENES = '먼저 줄거리를 받아 주세요.'
BUSY = '재료를 찾는 중이에요. 끝난 뒤에 다시 해 주세요.'
GONE = '그 사이에 재료 목록이 바뀌었어요. 다시 열어 주세요.'

PROMPT = (
    'List what this episode\'s game scenes need that the game does not have yet: 3D models, music and sound effects. '
    'The creator looks at each one and chooses to have a paid AI generator make it, or to go without (Unity\'s basic '
    'shapes for a model, one of the app\'s free sounds for a sound). List only things a viewer would see or hear in '
    'these scenes. Never list what "have" already holds, and nothing an asset pack in "have" covers (effects, '
    'particles, shaders). Fewer is better: at most {model} models, {music} music and {sfx} sound effects, and an '
    'empty list when the scenes need nothing new. '
    'Each item has: kind ("model", "music" or "sfx"); name (English PascalCase, letters and digits only, at most 24 '
    'characters: it becomes a file name); label (Korean, at most 20 characters); why (one Korean sentence in polite '
    '해요체, at most 90 characters: which scene needs it and what the video gains over going without); look (English, '
    'at most 300 characters: what a model looks like, or what is heard; this text goes to the generator as it is); '
    'scenes (the numbers of the scenes it is in). '
    'A model also has modelKind ("character": a humanoid that walks or fights, it gets a skeleton and animations; '
    '"prop": anything else) and height in meters (a character\'s height, a prop\'s longest side). '
    'A sound also has seconds (sfx 0.5-10; music 10-120, it loops) and free: the id of the one sound in "free" of '
    'its kind that could stand in for it, or null when none fits. '
    'Return ONLY JSON {{"items":[{{"kind":string,"name":string,"label":string,"why":string,"look":string,'
    '"scenes":[int],"modelKind":string|null,"height":number|null,"seconds":number|null,"free":string|null}}]}}.')


def needs_of(project):
    value = (project.get('episode') or {}).get('needs')
    return value if isinstance(value, dict) and isinstance(value.get('items'), list) else None


def prompt(project, context, have, free):
    """The question: the scenes as the outline has them, what the game already has, and the free sounds."""
    scenes = [{'number': number, 'title': scene.get('title') or '',
               'screen': [cut.get('content') or '' for cut in scene.get('cuts') or [] if cut.get('source') != 'dev'],
               'script': (scene.get('script') or '')[:1500]}
              for number, scene in enumerate(project.get('scenes') or [], 1)]
    series = context.get('series') or {}
    data = {'seriesName': series.get('name') or '', 'seriesDescription': series.get('description') or '',
            'topic': ((project.get('episode') or {}).get('topic') or {}).get('title') or project.get('title') or '',
            'scenes': scenes, 'have': have,
            'free': {kind: [{'id': item['id'], 'name': item['name'], 'use': item.get('use') or ''} for item in free.get(kind) or []]
                     for kind in ('music', 'sfx')}}
    return PROMPT.format(**MOST) + _data(data)


def _clip(value, most):
    text = ' '.join(value.split()) if isinstance(value, str) else ''
    return text if len(text) <= most else text[:most - 1].rstrip() + '…'


def _number(value, low, high, usual):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return float(usual)
    return float(min(high, max(low, value)))


def validated(result, scene_count, free, taken=()):
    """The AI's list as the episode keeps it. An item that cannot be used is left out, never a failed job: a list
    one short is better than none. `taken` are names the series already uses for something that is ready."""
    items = result.get('items') if isinstance(result, dict) else None
    if not isinstance(items, list):
        raise Invalid('AI가 재료 목록을 주지 않았어요. 다시 찾아 주세요.')
    out, names, counts = [], {name.lower() for name in taken}, {kind: 0 for kind in KINDS}
    for raw in items:
        if not isinstance(raw, dict) or raw.get('kind') not in KINDS:
            continue
        kind, name = raw['kind'], raw.get('name')
        label, why, look = _clip(raw.get('label'), 24), _clip(raw.get('why'), 120), _clip(raw.get('look'), 300)
        if not isinstance(name, str) or not NAME.fullmatch(name) or name.lower() in names or not (label and why and look):
            continue
        if counts[kind] >= MOST[kind]:
            continue
        counts[kind] += 1
        names.add(name.lower())
        scenes = sorted({n for n in raw.get('scenes') or [] if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= scene_count}) \
            if isinstance(raw.get('scenes'), list) else []
        item = {'id': uid(), 'kind': kind, 'name': name, 'label': label, 'why': why, 'look': look, 'scenes': scenes,
                'choice': None, 'refId': None}
        if kind == 'model':
            character = raw.get('modelKind') == 'character'
            item.update(modelKind='character' if character else 'prop',
                        height=_number(raw.get('height'), .05, 30, 1.7 if character else 1.0))
        else:
            least, most, usual = sound_kit.SECONDS[kind]
            known = {entry['id'] for entry in free.get(kind) or []}
            item.update(seconds=_number(raw.get('seconds'), least, most, usual),
                        free=raw.get('free') if raw.get('free') in known else None)
        out.append(item)
    return out


class Needs:
    def __init__(self, studio):
        self.studio = studio

    def _series(self, project):
        series = self.studio.series.of_project(project)
        if game_kind(series) != 'unity':
            raise Invalid(ONLY_UNITY)
        return series

    def _have(self, series):
        """What the series already has for its game, by the names the AI must not use again."""
        ready = self.studio.models3d.ready(series['id'])
        sounds = self.studio.sounds.ready(series['id'])
        return {'models': [{'name': m['name'], 'label': m.get('label') or m['name'], 'kind': m['kind']} for m in ready],
                'sounds': [{'name': s['name'], 'label': s.get('label') or s['name'], 'kind': s['kind']} for s in sounds],
                'assetPacks': [Path(pack).stem for pack in series.get('assetPacks') or [] if isinstance(pack, str)]}

    def _refuse_busy(self, project_id):
        if any(j['kind'] in (JOB, 'episode-draft') for j in self.studio.jobs.active_in_project(project_id)):
            raise Invalid(BUSY)

    def start(self, project_id):
        """Ask the AI for the list. An earlier list is replaced when the answer arrives; what was already made for
        the series stays in the series."""
        ai_router.choose(self.studio, 'draft')
        snapshot = self.studio.store.get(project_id)
        series = self._series(snapshot)
        if not snapshot.get('scenes'):
            raise Invalid(NO_SCENES)
        self._refuse_busy(project_id)
        context, have, free = self.studio.episode.context(snapshot), self._have(series), self.studio.sounds.free()
        scenes = copy.deepcopy(snapshot['scenes'])
        basic = not uses_fal(series)

        def run(progress, cancel):
            progress(.1, 'AI가 장면마다 필요한 재료를 찾는 중')
            answer = ai_router.run(self.studio, 'draft', prompt(snapshot, context, have, free), progress=progress,
                                   cancel=cancel, auto_effort='medium')
            taken = [entry['name'] for entry in have['models'] + have['sounds']]
            items = validated(answer, len(scenes), free, taken)
            self.studio.check_cancel(cancel)

            def keep(project):
                if project.get('scenes') != scenes:
                    raise Invalid('재료를 찾는 동안 줄거리가 바뀌었어요. 다시 찾아 주세요.')
                project.setdefault('episode', {})['needs'] = {'items': items, 'askedAt': now(), 'decidedAt': None}
            self.studio.store.mutate(project_id, keep)
            if basic:
                # A series that does not use fal.ai starts with everything on the free side; each card can still change.
                for item in items:
                    self._choose(project_id, item['id'], 'basic')
            return {'items': len(items)}

        return self.studio.jobs.submit(JOB, run, project_id, 'needs')

    # Choosing.

    def _item(self, project, item_id):
        item = next((i for i in (needs_of(project) or {}).get('items') or [] if i.get('id') == item_id), None)
        if item is None:
            raise Invalid(GONE)
        return item

    def _linked(self, series_id, item):
        """The series' model or sound this item points at, or None when it is gone."""
        if not item.get('refId'):
            return None
        try:
            kit = self.studio.models3d if item['kind'] == 'model' else self.studio.sounds
            return kit.get(series_id, item['refId'])
        except Invalid:
            return None

    def _free_id(self, project, item):
        """The free sound that stands in: the AI's pick, or for music the track that suits the episode's mood."""
        if item.get('free') or item['kind'] != 'music':
            return item.get('free')
        tracks = self.studio.sounds.free()['music']
        track = bgm_library.pick({'tracks': tracks}, (project.get('episode') or {}).get('recipe')) if tracks else None
        return (track or {}).get('id')

    def _choose(self, project_id, item_id, choice):
        project = self.studio.store.get(project_id)
        series = self._series(project)
        item, sid = self._item(project, item_id), series['id']
        linked, ref = self._linked(sid, item), None
        if linked and linked.get('status') == 'working':
            raise Invalid('만드는 중이에요. 끝난 뒤에 바꿔 주세요.')
        paid_for = linked and linked.get('source') == 'fal' and (
            linked.get('status') == 'ready' or any((r or {}).get('state') in ('submitting', 'pending', 'done')
                                                   for r in [linked.get('request'), *(linked.get('steps') or {}).values()]))
        if choice == 'make':
            if linked and linked.get('source') != 'free':
                ref = linked['id']
            else:
                if linked:      # the free stand-in gives its name back
                    self.studio.sounds.remove(sid, linked['id'])
                spec = {'name': item['name'], 'label': item['label'], 'prompt': item['look']}
                if item['kind'] == 'model':
                    self.studio.models3d.add(sid, {**spec, 'kind': item['modelKind'], 'height': item['height']})
                    ref = next(m['id'] for m in self.studio.models3d.listing(sid)['models'] if m['name'] == item['name'])
                else:
                    ref = self.studio.sounds.add(sid, {**spec, 'kind': item['kind'], 'seconds': item['seconds']})['id']
        elif choice == 'basic':
            if paid_for:
                raise Invalid('이미 만든(또는 요청을 보낸) 재료예요. 그대로 써요.')
            if linked and linked.get('source') == 'free':
                ref = linked['id']
            else:
                if linked:      # put in the list by an earlier "make" that was never paid for
                    (self.studio.models3d if item['kind'] == 'model' else self.studio.sounds).remove(sid, linked['id'])
                free = self._free_id(project, item) if item['kind'] != 'model' else None
                if free:
                    ref = self.studio.sounds.use_free(sid, {'name': item['name'], 'label': item['label'], 'kind': item['kind'],
                                                            'free': free})['id']
        else:
            if paid_for:
                raise Invalid('이미 만든(또는 요청을 보낸) 재료예요. 그대로 써요.')
            if linked:
                (self.studio.models3d if item['kind'] == 'model' else self.studio.sounds).remove(sid, linked['id'])

        def keep(value):
            self._item(value, item_id).update(choice=choice, refId=ref)
        return self.studio.store.mutate(project_id, keep)

    def choose(self, project_id, data):
        if not isinstance(data, dict) or data.get('choice') not in (*CHOICES, None):
            raise Invalid('할 수 없는 일이에요.')
        self._refuse_busy(project_id)
        return self._choose(project_id, data.get('id'), data.get('choice'))

    def decide(self, project_id):
        """The creator is done choosing: what was left open goes the free way, and the build may start."""
        self._refuse_busy(project_id)
        project = self.studio.store.get(project_id)
        self._series(project)
        for item in (needs_of(project) or {}).get('items') or []:
            if item.get('choice') not in CHOICES:
                self._choose(project_id, item['id'], 'basic')

        def keep(value):
            needs = value.setdefault('episode', {}).setdefault('needs', {'items': [], 'askedAt': None})
            needs['decidedAt'] = now()
        return self.studio.store.mutate(project_id, keep)

    # For the builder.

    def brief(self, project, root):
        """The work order's words about what the creator chose for this episode ('' when nothing was listed).
        Only files that are really in the game folder are named."""
        needs, series = needs_of(project), self.studio.series.of_project(project) or {}
        if not needs or not needs['items'] or not series.get('id'):
            return ''
        root, lines = Path(root), []
        models = {m['id']: m for m in self.studio.models3d.ready(series['id'])}
        placed = {sound['id']: path for sound, path in sound_kit.in_game(self.studio.sounds.ready(series['id']), root)}
        for item in needs['items']:
            ref = item.get('refId')
            if item['kind'] == 'model':
                model = models.get(ref)
                if model and (root / models3d.GAME_FOLDER / model['name']).is_dir():
                    lines.append(f'- «{item["label"]}»: 3D 모델 {models3d.GAME_FOLDER}/{model["name"]}/{model["name"]}.prefab을 쓴다.')
                else:
                    lines.append(f'- «{item["label"]}»: 3D 모델을 구하지 않기로 했다. 유니티 기본 도형(큐브·구·캡슐·원기둥)을 '
                                 f'조합하고 색과 발광 머티리얼로 알아볼 수 있게 만든다. 생김새: {item["look"]}')
            elif ref in placed:
                kind = '배경 음악, 반복 재생' if item['kind'] == 'music' else '효과음'
                lines.append(f'- «{item["label"]}»: 소리 {placed[ref]}을 쓴다 ({kind}).')
            else:
                lines.append(f'- «{item["label"]}»: 소리 없이 간다. 이 소리를 대신할 파일을 새로 만들거나 구하지 않는다.')
        return ('이번 편의 재료 (채널 주인이 고른 것이다. 그대로 따른다)\n' + '\n'.join(lines)
                + '\n- 소리는 AudioSource로 튼다. 장면 영상에는 게임 소리가 함께 녹음된다.')
