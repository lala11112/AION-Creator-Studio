"""Story recipe: craft techniques mixed by kind (one skeleton, principle strengths, fun ratios, video techniques)."""
import copy
import json
from functools import lru_cache
from pathlib import Path

from .store import FUN_IDS, Invalid

PRINCIPLE_LEVELS = ('off', 'weak', 'mid', 'strong')


@lru_cache(maxsize=1)
def _library():
    return json.loads((Path(__file__).with_name('recipe_library.json')).read_text(encoding='utf-8'))


def load_library():
    return copy.deepcopy(_library())


def default_recipe(library):
    """The mood of an episode nobody chose one for: the "development achievement" preset, every principle at mid."""
    preset = next(p for p in library['presets'] if p['id'] == 'achievement')
    return validate_recipe({'skeleton': preset['skeleton'], 'fun': preset['fun'], 'presetId': preset['id']}, library)


def _ids(library, kind):
    return [item['id'] for item in library[kind]]


def validate_recipe(value, library):
    if not isinstance(value, dict):
        raise Invalid('레시피를 다시 골라 주세요.')
    skeleton = value.get('skeleton')
    if skeleton not in _ids(library, 'skeletons'):
        raise Invalid('뼈대를 하나 골라 주세요.')
    fun = value.get('fun')
    if not isinstance(fun, dict) or set(fun) != set(FUN_IDS):
        raise Invalid('재미 비율 다섯 가지를 모두 정해 주세요.')
    for amount in fun.values():
        if isinstance(amount, bool) or not isinstance(amount, int) or not 0 <= amount <= 100:
            raise Invalid('재미 비율은 0~100 사이 정수로 정해 주세요.')
    if sum(fun.values()) != 100:
        raise Invalid('재미 비율의 합이 100이 되게 맞춰 주세요.')
    principles = value.get('principles') or {}
    if not isinstance(principles, dict):
        raise Invalid('장면 원칙을 다시 골라 주세요.')
    known = _ids(library, 'principles')
    for key, level in principles.items():
        if key not in known or level not in PRINCIPLE_LEVELS:
            raise Invalid('장면 원칙의 세기를 다시 골라 주세요.')
    techniques = value.get('techniques') or []
    if not isinstance(techniques, list) or any(t not in _ids(library, 'techniques') for t in techniques):
        raise Invalid('영상 기법을 다시 골라 주세요.')
    reason = value.get('reason') or ''
    preset = value.get('presetId')
    if preset is not None and preset not in _ids(library, 'presets'):
        raise Invalid('프리셋을 다시 골라 주세요.')
    if not isinstance(reason, str) or len(reason) > 200:
        raise Invalid('추천 이유는 200자 이내여야 해요.')
    return {'skeleton': skeleton,
            'principles': {key: principles.get(key, 'mid') for key in known},
            'fun': {key: fun[key] for key in FUN_IDS},
            'techniques': [t for t in _ids(library, 'techniques') if t in techniques],
            'reason': reason.strip(),
            'presetId': preset}


def actual_mix(scenes):
    """Share of runtime per main fun (integers summing to 100, or all zero when no scene names one)."""
    totals = dict.fromkeys(FUN_IDS, 0.0)
    for scene in scenes:
        if scene.get('mainFun') in totals:
            totals[scene['mainFun']] += max(0.0, float(scene.get('duration') or 0))
    whole = sum(totals.values())
    if not whole:
        return dict.fromkeys(FUN_IDS, 0)
    mix = {key: round(amount * 100 / whole) for key, amount in totals.items()}
    biggest = max(mix, key=lambda key: totals[key])
    mix[biggest] += 100 - sum(mix.values())
    return mix
