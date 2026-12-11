"""Which fal.ai model draws the app's pictures: a cut's sketch beside its line (screens.py) and a 3D model's concept
picture (models3d.py). One choice for the whole app, in the settings dialog; Nano Banana 3 until the creator picks
another.

Each model is asked for the same thing in its own words (`payload`): one picture, about a megapixel, in the shape the
caller wants (16:9 for a screen, 1:1 for a prop, 3:4 for a character). Every one answers {'images': [{'url': ...}]}.

The price is what one such picture costs, rounded up to a whole cent (fal estimates, checked 2026-12-11). The models
that bill by tokens (Nano Banana, GPT Image) vary a little with the words and the thinking; the price shown covers
the usual request. It is what the screen asks the creator to confirm, and what the request's record keeps.
"""
from .store import Invalid

DEFAULT = 'google/nano-banana-3'
PRICE_AS_OF = '2026-12-11'
ASPECTS = ('16:9', '1:1', '3:4')
# GPT Image takes a size, not a shape: multiples of 16, between 655,360 and 8,294,400 pixels.
GPT_SIZES = {'16:9': {'width': 1536, 'height': 864}, '1:1': {'width': 1024, 'height': 1024},
             '3:4': {'width': 960, 'height': 1280}}
# In the order the settings list shows them.
MODELS = {
    DEFAULT: {'name': 'Nano Banana 3', 'maker': 'Google', 'usd': .05, 'family': 'gemini',
              'note': '기본. 2026년 12월에 나온 Google의 새 모델이에요. 글자와 구도를 잘 지켜요.'},
    'fal-ai/nano-banana-pro': {'name': 'Nano Banana Pro', 'maker': 'Google', 'usd': .15, 'family': 'gemini',
                               'note': '더 꼼꼼하게 그리지만 세 배쯤 비싸요.'},
    'google/nano-banana-2.1': {'name': 'Nano Banana 2.1', 'maker': 'Google', 'usd': .05, 'family': 'gemini',
                               'note': '전에 쓰던 모델이에요.'},
    'openai/gpt-image-2.6/flare/text-to-image': {'name': 'GPT Image 2.6', 'maker': 'OpenAI', 'usd': .05, 'family': 'gpt',
                                                 'note': '빛과 질감이 자연스러워요.'},
    'blackforestlabs/flux-3.1/text-to-image': {'name': 'FLUX 3.1', 'maker': 'Black Forest Labs', 'usd': .03, 'family': 'flux',
                                               'note': '가장 싸요. 사진 같은 그림에 강해요.'},
}
UNKNOWN = '그림 모델을 다시 골라 주세요.'


def chosen(settings):
    """The model in use: the one saved in the settings, or Nano Banana 3 (also for a saved one this app no longer
    offers, so an old settings file never stops a picture)."""
    model = (settings or {}).get('imageModel')
    return model if model in MODELS else DEFAULT


def check(model):
    """A choice the settings may save ('' = the default)."""
    if model not in ('', None) and model not in MODELS:
        raise Invalid(UNKNOWN)


def price(settings):
    return MODELS[chosen(settings)]['usd']


def name(settings):
    return MODELS[chosen(settings)]['name']


def listing():
    """What the settings dialog offers, in order."""
    return [{'id': model, 'name': about['name'], 'maker': about['maker'], 'usd': about['usd'], 'note': about['note'],
             'default': model == DEFAULT} for model, about in MODELS.items()]


def payload(model, prompt, aspect):
    """One picture of `prompt` in this model's words."""
    if model not in MODELS:
        raise Invalid(UNKNOWN)
    if aspect not in ASPECTS:
        raise ValueError(f'unknown aspect {aspect}')
    family = MODELS[model]['family']
    if family == 'gpt':
        return {'prompt': prompt, 'image_size': dict(GPT_SIZES[aspect]), 'quality': 'high', 'num_images': 1,
                'output_format': 'png'}
    if family == 'flux':
        return {'prompt': prompt, 'aspect_ratio': aspect, 'resolution': '1k', 'output_format': 'png'}
    return {'prompt': prompt, 'aspect_ratio': aspect, 'resolution': '1K', 'num_images': 1}
