"""Make the app's bundled sound effects from numbers alone (developer script; the engine never imports it).

`python make_sfx.py [folder]` writes <id>.wav for every sound and library.json (default folder: assets/sfx).
The output is the same on every run: fixed seeds, no clock, no environment.
"""
import json
import math
from pathlib import Path
import random
import struct
import sys
import wave

RATE = 48000
PEAK = 0.80
EDGE = 0.005
VERSION = 'self-made-1'
SOUNDS = [
    {'id': 'whoosh1', 'name': '휙', 'use': '빠르게 지나가거나 화면이 바뀔 때'},
    {'id': 'whoosh2', 'name': '휘익', 'use': '크게 움직이거나 장면이 넘어갈 때'},
    {'id': 'pop1', 'name': '뿅', 'use': '무언가 나타나거나 가볍게 강조할 때'},
    {'id': 'pop2', 'name': '뽁', 'use': '작게 터지거나 사라질 때'},
    {'id': 'ding', 'name': '띵', 'use': '좋은 생각이 났거나 알아챘을 때'},
    {'id': 'success', 'name': '성공', 'use': '해냈을 때, 잘 됐을 때'},
    {'id': 'fail', 'name': '실패', 'use': '틀렸거나 망했을 때'},
    {'id': 'click', 'name': '딸깍', 'use': '버튼을 누르거나 무언가 정했을 때'},
    {'id': 'thud', 'name': '쿵', 'use': '무겁게 떨어지거나 충격이 있을 때'},
    {'id': 'riser', 'name': '고조', 'use': '기대를 끌어올릴 때, 결과 직전'},
    {'id': 'sparkle', 'name': '반짝', 'use': '예쁘거나 새로 생긴 것을 보여 줄 때'},
    {'id': 'pickup', 'name': '획득', 'use': '무언가 얻거나 점수가 오를 때'},
]


def _blank(seconds):
    return [0.0] * round(seconds * RATE)


def _note(out, start, freq, tau, amp=1.0, attack=0.004, glide_to=None, glide_time=0.0):
    """Add a softly started, exponentially fading sine; with glide_to its pitch slides there over glide_time."""
    first = round(start * RATE)
    count = min(len(out) - first, round((start + attack + 10 * tau) * RATE) - first)
    phase = 0.0
    for i in range(count):
        t = i / RATE
        f = freq
        if glide_to is not None:
            f = freq * (glide_to / freq) ** min(1.0, t / glide_time)
        phase += 2 * math.pi * f / RATE
        rise = math.sin(0.5 * math.pi * t / attack) ** 2 if t < attack else 1.0
        out[first + i] += amp * rise * math.exp(-max(0.0, t - attack) / tau) * math.sin(phase)


def _whoosh(seconds, seed, low, high, q):
    """Soft noise through a band that sweeps up from low to high and back, swelling then fading."""
    rng = random.Random(seed)
    out = _blank(seconds)
    damping = 1 / q
    lp = band = smooth1 = smooth2 = 0.0
    cut = 1 - math.exp(-2 * math.pi * 3500 / RATE)
    for i in range(len(out)):
        p = i / len(out)
        centre = low * (high / low) ** math.sin(math.pi * p)
        f = 2 * math.sin(math.pi * centre / RATE)
        hp = rng.uniform(-1, 1) - lp - damping * band
        band += f * hp
        lp += f * band
        smooth1 += cut * (band - smooth1)
        smooth2 += cut * (smooth1 - smooth2)
        out[i] = smooth2 * math.sin(math.pi * p ** 0.8) ** 2
    return out


def _pop(seconds, start_freq, end_freq):
    out = _blank(seconds)
    _note(out, 0, start_freq, 0.04, attack=0.003, glide_to=end_freq, glide_time=0.05)
    return out


def _ding():
    out = _blank(0.95)
    _note(out, 0, 1318.5, 0.28, attack=0.003)
    _note(out, 0, 1318.5 * 2.76, 0.08, amp=0.18, attack=0.003)
    return out


def _success():
    out = _blank(0.80)
    for k, freq in enumerate((523.25, 659.25, 783.99, 1046.5)):
        last = k == 3
        tau = 0.2 if last else 0.09
        amp = 1.0 if last else 0.7 + 0.05 * k
        _note(out, 0.085 * k, freq, tau, amp)
        _note(out, 0.085 * k, 2 * freq, tau * 0.6, amp * 0.15)
    return out


def _fail():
    out = _blank(0.75)
    for start, freq, end, tau in ((0.0, 392.0, 380.0, 0.12), (0.22, 311.13, 290.0, 0.14)):
        for detune in (1.0, 1.003):
            _note(out, start, freq * detune, tau, 0.5, glide_to=end * detune, glide_time=0.4)
            _note(out, start, 3 * freq * detune, tau * 0.5, 0.06, glide_to=3 * end * detune, glide_time=0.4)
    return out


def _click():
    out = _blank(0.08)
    _note(out, 0.012, 2200, 0.0025, attack=0.0005)
    _note(out, 0.037, 1700, 0.003, 0.8, attack=0.0005)
    return out


def _thud():
    out = _blank(0.42)
    _note(out, 0, 110, 0.11, glide_to=45, glide_time=0.25)
    _note(out, 0, 220, 0.06, 0.25, glide_to=90, glide_time=0.25)
    return out


def _riser():
    """Low drum hits that come faster and louder ("두두두")."""
    out = _blank(1.30)
    t = 0.01
    while t <= 1.15:
        p = t / 1.15
        freq = 95 + 45 * p
        amp = 0.18 + 0.82 * p ** 1.6
        _note(out, t, freq, 0.06, amp, attack=0.002, glide_to=freq * 0.6, glide_time=0.04)
        _note(out, t, 2 * freq, 0.03, amp * 0.3, attack=0.002, glide_to=freq * 1.2, glide_time=0.04)
        t += 0.20 - 0.145 * p
    return out


def _sparkle():
    out = _blank(0.65)
    for k, freq in enumerate((2093.0, 2637.0, 3136.0, 2794.0, 3520.0, 3951.1)):
        last = k == 5
        _note(out, 0.072 * k, freq, 0.07 if last else 0.035, 0.6 + 0.08 * k, attack=0.002)
    return out


def _pickup():
    out = _blank(0.28)
    for start, freq, tau in ((0.0, 987.77, 0.04), (0.065, 1318.5, 0.08)):
        _note(out, start, freq, tau, attack=0.002)
        _note(out, start, 2 * freq, tau * 0.6, 0.2, attack=0.002)
    return out


_BUILDERS = {
    'whoosh1': lambda: _whoosh(0.38, 101, 500, 2200, 1.0),
    'whoosh2': lambda: _whoosh(0.70, 202, 300, 1500, 1.2),
    'pop1': lambda: _pop(0.16, 380, 1100),
    'pop2': lambda: _pop(0.12, 1000, 320),
    'ding': _ding,
    'success': _success,
    'fail': _fail,
    'click': _click,
    'thud': _thud,
    'riser': _riser,
    'sparkle': _sparkle,
    'pickup': _pickup,
}


def samples(sound_id):
    """Mono samples in -1..1 at 48 kHz: no DC offset, the first and last 5 ms faded, loudest sample at PEAK."""
    raw = _BUILDERS[sound_id]()
    mean = sum(raw) / len(raw)
    out = [x - mean for x in raw]
    edge = round(EDGE * RATE)
    for i in range(edge):
        gain = math.sin(0.5 * math.pi * i / edge) ** 2
        out[i] *= gain
        out[-1 - i] *= gain
    scale = PEAK / max(abs(x) for x in out)
    return [x * scale for x in out]


def write_all(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    entries = []
    for sound in SOUNDS:
        data = samples(sound['id'])
        file = sound['id'] + '.wav'
        with wave.open(str(folder / file), 'wb') as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes(struct.pack('<%dh' % len(data), *(round(x * 32767) for x in data)))
        entries.append({'id': sound['id'], 'file': file, 'name': sound['name'], 'use': sound['use'],
                        'duration': round(len(data) / RATE, 3)})
    text = json.dumps({'version': VERSION, 'sounds': entries}, ensure_ascii=False, indent=2) + '\n'
    (folder / 'library.json').write_text(text, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    write_all(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'assets' / 'sfx')
