"""The Shorts of an episode whose game was filmed upright: an edit of its own, not the wide video turned on its side.

  result first → rewind → the one line it began with → each scene being built (the editor's fast-forward film above
  the game as it stood then, the creator's and the AI's lines as speech bubbles) → the finished game's highlights →
  a closing card.

Two layers. The footage (cuts, speed, reverse, zooms, the tape look) is put together by ffmpeg, one file per part.
Everything drawn (words, bubbles, bars, flashes, the mascot) is drawn here frame by frame with Pillow and laid over it.
make(plan, …) needs a plan (assemble.EpisodeAssembler._shorts_plan):
  {'words': 'two\\nlines', 'topic', 'series', 'creator', 'tests': int|None, 'minutes': int|None, 'bgm': path|None, 'sounds': {id: path},
   'mascot': folder|None, 'scenes': [{'title', 'lines': [{'speaker', 'text', 'mine'}], 'tall': path, 'dev': path|None}]}
The last scene is the finished game (opening, highlights, closing); the ones before it are shown being built."""
import math
import re
from array import array
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .fonts import BUNDLED
from .media import X264, h264_args, software_again

W, H, FPS, DRAWN_FPS = 1080, 1920, 60, 30
INK, PAPER, VIOLET, SUN, PINK, MINT, NIGHT, WHITE = '#2b2540', '#fff8f1', '#6a58ea', '#ffd84d', '#ff7eb6', '#5fe0b7', '#17122b', '#ffffff'
HOOK, REWIND, CLICK, END = 2.8, 1.5, 2.9, 3.9
BUILD = (3.8, 5.8)            # shortest and longest a scene is shown being built
READ = 8.5                    # characters a second a bubble is read at
HIGHLIGHTS = ((.04, 2.1, 1), (.36, 2.3, 1), (.62, 2.6, .5))   # where in the finished clip, seconds on screen, speed
EDITOR = (250, 608)           # top and height of the editor's film while a scene is built
GAME_TOP = EDITOR[0] + EDITOR[1]
LAPSE_FASTEST = 30            # the editor's film is itself a fast-forward; more than this again is a blur
TAGLINE = '클릭 한번으로 당신의 모든 과정을\n영상으로 기록하세요!'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
STICKERS = {'rewind': '09-rewind-1.png', 'idea': '13-idea-1.png', 'tada': '29-tada-1.png', 'celebrate': '11-celebrate-1.png',
            'filming': '04-filming-1.png'}


def usable(plan):
    """An upright clip for every scene, and at least one scene to show being built before the finished one."""
    scenes = (plan or {}).get('scenes') or []
    return len(scenes) >= 2 and all(s.get('tall') and Path(s['tall']).is_file() for s in scenes)


# ── time ────────────────────────────────────────────────────────────────────────────────────────────────────────────
HOP = 256 / 11025     # seconds of music one loudness reading covers
TEMPO = (72, 176)     # beats a minute looked for


def beat_of(path, ffmpeg='ffmpeg', seconds=48):
    """The music's pulse as (seconds between beats, seconds to the first one), or None when none stands out.
    Loudness is read every 23 ms; the gap at which its rises repeat best is the beat, then made exact over 2, 4, 8 and
    16 beats (a hundredth off a beat is a third of a second off by the end of a Short)."""
    try:
        done = subprocess.run([ffmpeg, '-v', 'error', '-t', str(seconds), '-i', str(path), '-ac', '1', '-ar', '11025', '-f', 's16le', '-'],
                              capture_output=True, timeout=120, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    samples = array('h')
    samples.frombytes(done.stdout[:len(done.stdout) // 2 * 2])
    loud = [sum(map(abs, samples[i:i + 256])) for i in range(0, len(samples) - 255, 256)]
    rises = [max(0, after - before) for before, after in zip(loud, loud[1:])]
    if done.returncode != 0 or len(rises) < 400 or not any(rises):
        return None

    def repeat(lag):
        return sum(a * b for a, b in zip(rises, rises[lag:])) / max(1, len(rises) - lag)
    lags = range(round(60 / TEMPO[1] / HOP), round(60 / TEMPO[0] / HOP) + 1)
    scores = {lag: repeat(lag) for lag in lags}
    best = max(scores, key=scores.get)
    if scores[best] < 1.25 * sum(scores.values()) / len(scores):
        return None
    period, many = float(best), 1
    while many < 16 and round(period * many * 2) + 3 < len(rises) // 2:
        many *= 2
        middle = round(period * many)
        period = max(range(middle - 2, middle + 3), key=repeat) / many
    start = max(range(round(period * 4)), key=lambda offset: sum(rises[round(offset + period * k)]
                                                               for k in range(int((len(rises) - offset - 1) / period))))
    return (period * HOP, (start + 1) * HOP % (period * HOP))


def on_beat(parts, beat, least=.6):
    """The same parts with every cut moved onto the nearest beat (never leaving a part shorter than `least` of itself)."""
    if not beat:
        return parts
    period, first = beat
    moved, cursor, wanted = [], 0.0, 0.0
    for part in parts[:-1]:
        wanted += part['length']
        end = first + round((wanted - first) / period) * period
        while end - cursor < part['length'] * least:
            end += period
        moved.append({**part, 'start': round(cursor, 3), 'length': round(end - cursor, 3)})
        cursor = end
    return moved + [{**parts[-1], 'start': round(cursor, 3)}]


def timeline(plan, lengths):
    """The parts in order: [{'kind', 'start', 'length', …}]. lengths: {path: seconds} of every clip named in the plan."""
    scenes = plan['scenes']
    last = scenes[-1]
    final = lengths[last['tall']]
    parts, cursor = [], 0.0

    def add(kind, length, **more):
        nonlocal cursor
        parts.append({'kind': kind, 'start': round(cursor, 3), 'length': round(length, 3), **more})
        cursor += length
    add('hook', HOOK, source=last['tall'], at=max(0, final - HOOK - .25))
    add('rewind', REWIND)
    add('click', CLICK)
    built = scenes[:-1]
    for index, scene in enumerate(built):
        lines = scene.get('lines') or []
        reading = sum(max(1.0, len(line['text']) / READ) for line in lines)
        length = max(BUILD[0], min(BUILD[1], .5 + reading + .5))
        add('build', length, scene=index, count=len(built), source=scene['tall'], dev=scene.get('dev'),
            wide=scene['wide'] if scene.get('wide') and Path(scene['wide']).is_file() else None,
            at=min(.2, max(0, lengths[scene['tall']] - length)))   # from its start: a demo opens on what the scene is about
    for number, (where, length, speed) in enumerate(HIGHLIGHTS):
        take = length * speed
        add('highlight', length, number=number, source=last['tall'], speed=speed, at=max(0, min(final - take - .1, final * where)))
    add('end', END, source=last['tall'], at=max(0, final - END * .5 - .1))
    return parts


# ── footage (ffmpeg) ────────────────────────────────────────────────────────────────────────────────────────────────
COVER = f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1'


def _zoom(expression):
    """A zoom about the middle; the picture is enlarged first so the move does not step pixel by pixel."""
    return (f'scale={W * 3 // 2}:{H * 3 // 2},zoompan=z=\'{expression}\':x=\'iw/2-iw/zoom/2\':y=\'ih/2-ih/zoom/2\''
            f':d=1:s={W}x{H}:fps={FPS}')


def _clip(path, at, seconds):
    return ['-stream_loop', '-1', '-ss', f'{at:.3f}', '-t', f'{seconds:.3f}', '-i', str(path)]


FOCUS = .62          # how much of the editor's window is shown, by width and height: the busiest part of it
THUMB = (192, 108)


def focus_of(path, length, ffmpeg='ffmpeg'):
    """The part of the editor's film where the most happened, as (x, y, width, height) in fractions of the picture:
    an editor window is mostly still panels, and whole it is too small to read on a phone. None when it cannot be told."""
    try:
        done = subprocess.run([ffmpeg, '-v', 'error', '-i', str(path), '-vf', f'fps={16 / max(length, .5):.4f},scale={THUMB[0]}:{THUMB[1]},'
                               'format=gray', '-frames:v', '16', '-f', 'rawvideo', '-'], capture_output=True, timeout=120,
                              creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    size = THUMB[0] * THUMB[1]
    frames = [done.stdout[i:i + size] for i in range(0, len(done.stdout) - size + 1, size)]
    if done.returncode != 0 or len(frames) < 2:
        return None
    heat = [0] * size
    for before, after in zip(frames, frames[1:]):
        for index in range(size):
            if abs(before[index] - after[index]) > 28:
                heat[index] += 1
    if not any(heat):
        return None
    # Sums over every window of the shown size, by a running table.
    wide, high = round(THUMB[0] * FOCUS), round(THUMB[1] * FOCUS)
    table = [[0] * (THUMB[0] + 1) for _ in range(THUMB[1] + 1)]
    for y in range(THUMB[1]):
        row = 0
        for x in range(THUMB[0]):
            row += heat[y * THUMB[0] + x]
            table[y + 1][x + 1] = table[y][x + 1] + row
    best = max(((table[y + high][x + wide] - table[y][x + wide] - table[y + high][x] + table[y][x], -y, -x)
                for y in range(THUMB[1] - high + 1) for x in range(THUMB[0] - wide + 1)))
    return (-best[2] / THUMB[0], -best[1] / THUMB[1], FOCUS, FOCUS)


def footage_command(part, plan, lengths):
    """The ffmpeg inputs and filter for one part's picture, ending in [v]."""
    kind, length = part['kind'], part['length']
    frames = max(1, round(length * FPS))
    grade = 'eq=saturation=1.12:contrast=1.03'
    if kind == 'hook':
        return (_clip(part['source'], part['at'], length),
                f'[0:v]fps={FPS},{COVER},{_zoom(f"1.02+0.12*exp(-on/5)+0.05*on/{frames}")},{grade}[v]')
    if kind == 'rewind':
        scenes = plan['scenes']
        each = 2.4
        inputs, chain = [], ''
        for index, scene in enumerate(scenes):
            inputs += _clip(scene['tall'], min(1.0, max(0, lengths[scene['tall']] - each)), each)
            chain += f'[{index}:v]fps=30,scale=540:960:force_original_aspect_ratio=increase,crop=540:960,setsar=1[r{index}];'
        joined = ''.join(f'[r{i}]' for i in range(len(scenes)))
        speed = each * len(scenes) / length
        return (inputs, f'{chain}{joined}concat=n={len(scenes)}:v=1:a=0,reverse,setpts=PTS/{speed:.4f},fps={FPS},'
                        f'scale={W}:{H}:flags=bilinear,tmix=frames=3:weights=\'1 1 1\',rgbashift=rh=-14:bh=14,'
                        f'noise=alls=22:allf=t+u,eq=saturation=1.3:contrast=1.08[v]')
    if kind == 'click':
        return (['-f', 'lavfi', '-i', f'color=c=0xFFF8F1:s={W}x{H}:r={FPS}:d={length:.3f}'], '[0:v]format=yuv420p[v]')
    if kind == 'build':
        game_height = H - GAME_TOP
        if not part.get('dev'):
            return (_clip(part['source'], part['at'], length), f'[0:v]fps={FPS},{COVER},{grade}[v]')
        # Under the editor the game has a nearly square place: the middle of the wide clip shows it whole there,
        # where the upright clip would lose half its height.
        wide = part.get('wide')
        game = (f'fps={FPS},crop=ih:ih,scale={W}:{W},crop={W}:{game_height}:0:{(W - game_height) // 2},{grade}' if wide else
                f'fps={FPS},{COVER},crop={W}:{game_height}:0:{(H - game_height) * 55 // 100},{grade}')
        whole = lengths[part['dev']]
        speed = max(.5, min(LAPSE_FASTEST, whole / length))
        start = max(0, whole - length * speed)   # its end is where the scene came to be
        x, y, across, down = part.get('focus') or (0, 0, 1, 1)
        crop = f'crop=iw*{across:.4f}:ih*{down:.4f}:iw*{x:.4f}:ih*{y:.4f},' if part.get('focus') else ''
        return (['-f', 'lavfi', '-i', f'color=c=0x17122B:s={W}x{H}:r={FPS}:d={length:.3f}',
                 '-ss', f'{start:.3f}', '-i', str(part['dev']), *_clip(wide or part['source'], part['at'], length)],
                f'[1:v]{crop}setpts=PTS/{speed:.4f},fps={FPS},scale={W}:{EDITOR[1]}:force_original_aspect_ratio=decrease,'
                f'pad={W}:{EDITOR[1]}:(ow-iw)/2:(oh-ih)/2:color=0x17122B,tpad=stop_mode=clone:stop_duration={length:.3f}[d];'
                f'[2:v]{game}[g];[0:v][d]overlay=0:{EDITOR[0]}[b];[b][g]overlay=0:{GAME_TOP}[v]')
    if kind == 'highlight':
        speed = part['speed']
        moves = (f'1.0+0.10*exp(-on/5)+0.04*on/{frames}', f'1.10-0.08*on/{frames}', f'1.0+0.14*on/{frames}')
        slow = f'setpts=PTS/{speed},' if speed != 1 else ''
        return (_clip(part['source'], part['at'], length * speed),
                f'[0:v]{slow}fps={FPS},{COVER},{_zoom(moves[part["number"] % len(moves)])},{grade}[v]')
    return (_clip(part['source'], part['at'], length * .5),
            f'[0:v]setpts=PTS/0.5,fps={FPS},{COVER},gblur=sigma=22,eq=brightness=-0.16:saturation=1.15[v]')


# ── sound ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def sound_events(parts):
    """What is heard where: [(seconds, sound id, loudness)]."""
    events = []
    for part in parts:
        at, kind = part['start'], part['kind']
        if kind == 'hook':
            events += [(at, 'thud', 1.0), (at, 'whoosh1', .7), (at + part['length'] - .62, 'riser', .7)]
        elif kind == 'rewind':
            events += [(at, 'whoosh2', .9)]
        elif kind == 'click':
            events += [(at + .05, 'pop1', .8), (at + PRESS, 'click', 1.0), (at + PRESS + .04, 'sparkle', .8)]
        elif kind == 'build':
            events += [(at, 'whoosh1', .7)]
            events += [(at + when, 'pop1' if index % 2 == 0 else 'pop2', .7) for index, when in enumerate(bubble_times(part))]
            if part.get('tests'):
                events += [(at + part['length'] - BADGE, 'ding', .7)]
        elif kind == 'highlight':
            events += [(at, ('thud', 'whoosh2', 'whoosh1')[part['number'] % 3], .9)]
            if part['number'] == 0:
                events += [(at + .05, 'sparkle', .6)]
        elif kind == 'end':
            events += [(at, 'whoosh2', .7), (at + .45, 'success', .9)]
    return events


def audio_command(parts, plan, total):
    """ffmpeg inputs and filter for the sound, ending in [a]: the music (played backwards through the rewind, lower
    under the quiet card), the sounds on their moments, all at YouTube's loudness."""
    inputs, chains, mixed = [], [], []
    rewind = next(p for p in parts if p['kind'] == 'rewind')
    click = next(p for p in parts if p['kind'] == 'click')
    if plan.get('bgm') and Path(plan['bgm']).is_file():
        r0, r1 = rewind['start'], rewind['start'] + rewind['length']
        c0, c1 = click['start'], click['start'] + click['length']
        level = f"if(between(t,{r0:.3f},{r1:.3f}),0,if(between(t,{c0:.3f},{c1:.3f}),0.5,1))"
        inputs += ['-stream_loop', '-1', '-i', str(plan['bgm']), '-i', str(plan['bgm'])]
        chains.append(f"[0:a]atrim=0:{total:.3f},volume='{level}':eval=frame,volume=0.62,"
                      f"afade=t=out:st={max(0, total - .7):.3f}:d=0.7[music]")
        # The tape running back: what was just heard, backwards and twice as fast.
        chains.append(f'[1:a]atrim=0:{rewind["length"] * 2:.3f},areverse,atempo=2.0,highpass=f=300,volume=0.7,'
                      f'adelay={round(r0 * 1000)}:all=1[tape]')
        mixed += ['[music]', '[tape]']
    sounds = plan.get('sounds') or {}
    for at, name, loud in sound_events(parts):
        path = sounds.get(name)
        if not path or not Path(path).is_file():
            continue
        inputs += ['-i', str(path)]
        index = sum(1 for item in inputs if item == '-i') - 1
        label = f's{index}'
        chains.append(f'[{index}:a]volume={loud:.2f},adelay={max(0, round(at * 1000))}:all=1[{label}]')
        mixed.append(f'[{label}]')
    if not mixed:
        return ['-f', 'lavfi', '-t', f'{total:.3f}', '-i', 'anullsrc=r=48000:cl=stereo'], '[0:a]anull[a]'
    chains.append(f'{"".join(mixed)}amix=inputs={len(mixed)}:normalize=0:duration=longest,atrim=0:{total:.3f},'
                  f'loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]')
    return inputs, ';'.join(chains)


# ── drawing (Pillow) ────────────────────────────────────────────────────────────────────────────────────────────────
PRESS = 1.85     # seconds into the click card the button goes down
BADGE = 1.15     # seconds before a build part ends its tests badge appears


def _font(size, weight='Black'):
    return ImageFont.truetype(str(BUNDLED / f'Pretendard-{weight}.ttf'), size)


def _rgba(color, alpha=255):
    color = color.lstrip('#')
    return (int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16), alpha)


def out_back(p):
    p = max(0.0, min(1.0, p)) - 1
    return 1 + 2.70158 * p ** 3 + 1.70158 * p ** 2


def out_cubic(p):
    return 1 - (1 - max(0.0, min(1.0, p))) ** 3


def wrap(text, font, width):
    """Lines of whole words no wider than width (a word longer than a line is kept whole)."""
    lines, line = [], ''
    for word in text.split():
        trial = f'{line} {word}'.strip()
        if line and font.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + ([line] if line else [])


def balanced(text, font, width):
    """wrap(), then the narrowest width that keeps the same number of lines: no last line of one word."""
    lines = wrap(text, font, width)
    sentences = [piece.strip() for piece in re.split(r'(?<=[.?!])\s+', text) if piece.strip()]
    if 1 < len(sentences) <= len(lines) and all(font.getlength(piece) <= width for piece in sentences):
        return sentences
    low, high = width / max(1, len(lines)), width
    while len(lines) > 1 and high - low > 12:
        middle = (low + high) / 2
        if len(wrap(text, font, middle)) == len(lines):
            high = middle
        else:
            low = middle
    return wrap(text, font, high)


def words(text, size, fill, weight='Black', stroke=0, stroke_fill=INK, shadow=0, spacing=.16, align='center'):
    """A sprite of the text: fill, an outline, a dropped shadow."""
    font = _font(size, weight)
    pad = stroke + shadow + 8
    probe = ImageDraw.Draw(Image.new('RGBA', (8, 8)))
    box = probe.multiline_textbbox((0, 0), text, font=font, stroke_width=stroke, spacing=size * spacing, align=align)
    box = (math.floor(box[0]), math.floor(box[1]), math.ceil(box[2]), math.ceil(box[3]))
    sprite = Image.new('RGBA', (box[2] - box[0] + pad * 2, box[3] - box[1] + pad * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(sprite)
    origin = (pad - box[0], pad - box[1])
    if shadow:
        draw.multiline_text((origin[0], origin[1] + shadow), text, font=font, fill=_rgba(INK, 150), stroke_width=stroke,
                            stroke_fill=_rgba(INK, 150), spacing=size * spacing, align=align)
    draw.multiline_text(origin, text, font=font, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill,
                        spacing=size * spacing, align=align)
    return sprite


def pill(text, size, fill, back, weight='Bold', pad=(30, 16), outline=None, check=False):
    font = _font(size, weight)
    width = round(font.getlength(text))
    mark = size if check else 0
    sprite = Image.new('RGBA', (width + mark + pad[0] * 2 + 8, size + pad[1] * 2 + 16), (0, 0, 0, 0))
    draw = ImageDraw.Draw(sprite)
    box = (4, 4, sprite.width - 4, sprite.height - 12)
    draw.rounded_rectangle((box[0], box[1] + 8, box[2], box[3] + 8), radius=(box[3] - box[1]) // 2, fill=_rgba(INK, 110))
    draw.rounded_rectangle(box, radius=(box[3] - box[1]) // 2, fill=back, outline=outline, width=4 if outline else 0)
    middle = (box[1] + box[3]) // 2
    left = box[0] + pad[0]
    if check:
        draw.line([(left, middle), (left + size * .3, middle + size * .28), (left + size * .78, middle - size * .3)],
                  fill=fill, width=max(6, size // 7), joint='curve')
        left += mark
    draw.text((left, middle), text, font=font, fill=fill, anchor='lm')
    return sprite


def bubble(speaker, text, mine):
    """A speech bubble: the creator's in yellow on the right, the AI's in violet on the left."""
    font, name = _font(50, 'Bold'), _font(34, 'Black')
    lines = balanced(text, font, 720)
    width = round(max([font.getlength(line) for line in lines] + [name.getlength(speaker) + 20])) + 76
    height = 44 + 64 * len(lines) + 56
    sprite = Image.new('RGBA', (width + 16, height + 24), (0, 0, 0, 0))
    draw = ImageDraw.Draw(sprite)
    back, fore = (SUN, INK) if mine else (VIOLET, WHITE)
    draw.rounded_rectangle((8, 18, width + 8, height + 18), radius=38, fill=_rgba(INK, 120))
    draw.rounded_rectangle((4, 4, width + 4, height + 4), radius=38, fill=back, outline=INK, width=5)
    draw.text((42, 22), speaker, font=name, fill=_rgba(INK, 190) if mine else _rgba(WHITE, 215))
    for index, line in enumerate(lines):
        draw.text((42, 70 + 64 * index), line, font=font, fill=fore)
    return sprite


def gradient(height, top_alpha, bottom_alpha, color=NIGHT):
    column = Image.new('L', (1, height))
    column.putdata([round(top_alpha + (bottom_alpha - top_alpha) * (y / max(1, height - 1)) ** 1.4) for y in range(height)])
    shade = Image.new('RGBA', (W, height), _rgba(color))
    shade.putalpha(column.resize((W, height)))
    return shade


def bubble_times(part):
    """When each line's bubble appears, in seconds from the part's start."""
    times, cursor = [], .45
    for line in part.get('lines') or []:
        times.append(cursor)
        cursor += max(1.0, len(line['text']) / READ)
    return times


class Stage:
    """Draws the layer over the footage. frame(t) → an RGBA picture W x H for the second t."""

    def __init__(self, plan, parts):
        self.plan, self.parts = plan, parts
        self.cache = {}
        self.total = parts[-1]['start'] + parts[-1]['length']
        self.stickers = {}
        folder = plan.get('mascot')
        for name, file in STICKERS.items():
            path = Path(folder) / file if folder else None
            if path and path.is_file():
                self.stickers[name] = Image.open(path).convert('RGBA')
        self.top_shade, self.bottom_shade = gradient(760, 215, 0), gradient(620, 0, 225)
        self.lines = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(self.lines)
        for y in range(0, H, 6):
            draw.rectangle((0, y, W, y + 2), fill=(0, 0, 0, 58))

    # sprites are made once and kept
    def sprite(self, key, make):
        if key not in self.cache:
            self.cache[key] = make()
        return self.cache[key]

    def sticker(self, name, height):
        source = self.stickers.get(name)
        if source is None:
            return None
        return self.sprite(('sticker', name, height), lambda: source.resize(
            (round(source.width * height / source.height), height), Image.LANCZOS))

    @staticmethod
    def put(frame, sprite, center, scale=1.0, alpha=1.0, anchor='mm'):
        """Lay a sprite on the frame by its middle (or 'lt' corner), scaled and faded, cut off at the edges."""
        if sprite is None or alpha <= .01 or scale <= .02:
            return
        if abs(scale - 1) > .004:
            sprite = sprite.resize((max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale))), Image.BILINEAR)
        if alpha < .995:
            sprite = sprite.copy()
            sprite.putalpha(sprite.getchannel('A').point(lambda value: round(value * alpha)))
        x, y = round(center[0]), round(center[1])
        if anchor == 'mm':
            x, y = x - sprite.width // 2, y - sprite.height // 2
        elif anchor == 'rt':
            x -= sprite.width
        elif anchor == 'mb':
            x, y = x - sprite.width // 2, y - sprite.height
        elif anchor == 'lb':
            y -= sprite.height
        elif anchor == 'rb':
            x, y = x - sprite.width, y - sprite.height
        left, top = max(0, -x), max(0, -y)
        right, bottom = min(sprite.width, frame.width - x), min(sprite.height, frame.height - y)
        if right <= left or bottom <= top:
            return
        frame.alpha_composite(sprite, (x + left, y + top), (left, top, right, bottom))

    def pop(self, frame, sprite, center, u, start, end=None, anchor='mm', rise=0):
        """A sprite that pops in at `start` (seconds into the part) and fades just before `end`."""
        if u < start or (end is not None and u > end):
            return
        p = (u - start) / .26
        fade = 1.0 if end is None else max(0.0, min(1.0, (end - u) / .12))
        scale = .6 + .4 * out_back(p) if anchor == 'mm' else 1.0
        shift = (1 - out_cubic(p)) * rise
        self.put(frame, sprite, (center[0], center[1] + shift), scale, min(1.0, p * 2.2) * fade, anchor)

    @staticmethod
    def flash(frame, u, strength=.8, fall=.07, color=WHITE):
        alpha = strength * math.exp(-u / fall)
        if alpha > .02:
            frame.alpha_composite(Image.new('RGBA', (W, H), _rgba(color, round(255 * min(1, alpha)))))

    # ── the parts ──
    def frame(self, t):
        frame = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        part = next((p for p in reversed(self.parts) if t >= p['start']), self.parts[0])
        getattr(self, '_' + part['kind'])(frame, t - part['start'], part)
        return frame

    def _hook(self, frame, u, part):
        frame.alpha_composite(self.top_shade)
        frame.alpha_composite(self.bottom_shade, (0, H - self.bottom_shade.height))
        tag = self.sprite('hook-tag', lambda: pill('AI와 만든 진짜 3D 게임', 46, WHITE, VIOLET, outline=INK))
        head = self.sprite('hook-head', lambda: words(self.plan['words'], 132, SUN, stroke=14, shadow=12))
        foot = self.sprite('hook-foot', lambda: words('▶ 진짜 플레이 화면이에요', 46, WHITE, 'Bold', stroke=6))
        shake = 10 * math.exp(-max(0, u - .14) / .09) * math.sin(u * 90) if u > .14 else 0
        self.pop(frame, head, (W / 2 + shake, 470), u, .14, part['length'] - .02)
        self.pop(frame, tag, (W / 2, 250), u, .42, part['length'] - .02)
        self.pop(frame, foot, (W / 2, 1740), u, .8, part['length'] - .02)
        self.flash(frame, u, .9)

    def _rewind(self, frame, u, part):
        frame.alpha_composite(self.lines)
        bar = self.sprite('tape-bar', lambda: Image.new('RGBA', (W, 54), (255, 255, 255, 64)))
        for offset in (0, .55):
            self.put(frame, bar, (0, round(((u * 1.9 + offset) % 1) * (H + 60)) - 60), anchor='lt')
        label = self.sprite('tape-label', lambda: words('◀◀ 되감기', 84, WHITE, stroke=8))
        if int(u * 9) % 3 != 2:
            self.put(frame, label, (64, 150), anchor='lt')
        ask = self.sprite('tape-ask', lambda: words('어떻게\n만들었냐면', 124, WHITE, stroke=14, shadow=10))
        self.pop(frame, ask, (W / 2, 800), u, .12, part['length'] - .02)
        sticker = self.sticker('rewind', 620)
        slide = out_back((u - .1) / .35)
        self.put(frame, sticker, (W - 250, H + 620 - 700 * slide), anchor='mb')
        self.flash(frame, u, .75)

    def _click(self, frame, u, part):
        back = self.sprite('click-back', self._click_back)
        frame.alpha_composite(back)
        title = self.sprite('click-title', lambda: words('시작은 이 한 줄', 100, INK))
        self.pop(frame, title, (W / 2, 330), u, .05)
        # the field, the topic typed into it
        topic = self.plan.get('topic') or ''
        font = _font(54, 'Bold')
        lines = wrap(topic, font, 800)[:3]
        shown = round(len(topic) * max(0.0, min(1.0, (u - .3) / 1.25)))
        field = Image.new('RGBA', (960, 330), (0, 0, 0, 0))
        draw = ImageDraw.Draw(field)
        draw.rounded_rectangle((14, 22, 954, 322), radius=40, fill=_rgba(INK, 60))
        draw.rounded_rectangle((4, 4, 944, 304), radius=40, fill=WHITE, outline=INK, width=6)
        draw.text((56, 36), '만들 게임', font=_font(36, 'Black'), fill=VIOLET)
        left, cursor = shown, (56, 96)
        for index, line in enumerate(lines):
            piece = line[:max(0, left)]
            draw.text((56, 96 + 64 * index), piece, font=font, fill=INK)
            if left >= 0:
                cursor = (56 + font.getlength(piece), 96 + 64 * index)
            left -= len(line) + 1
        if int(u * 4) % 2 == 0 and u < PRESS + .2:
            draw.rectangle((cursor[0] + 6, cursor[1] + 4, cursor[0] + 12, cursor[1] + 60), fill=VIOLET)
        self.pop(frame, field, (W / 2, 640), u, .12)
        # the button and its press
        down = 14 * math.exp(-abs(u - PRESS) / .05) if abs(u - PRESS) < .3 else 0
        button = self.sprite(('button', round(down)), lambda: self._button(round(down)))
        self.pop(frame, button, (W / 2, 1010), u, .2)
        if u >= PRESS:
            v = u - PRESS
            rays = Image.new('RGBA', (900, 900), (0, 0, 0, 0))
            draw = ImageDraw.Draw(rays)
            reach = out_cubic(v / .45)
            for index in range(14):
                angle = index * math.tau / 14
                inner, outer = 250 + 150 * reach, 250 + 150 * reach + 70 * (1 - reach) + 16
                draw.line([(450 + math.cos(angle) * inner, 450 + math.sin(angle) * inner * .55),
                           (450 + math.cos(angle) * outer, 450 + math.sin(angle) * outer * .55)],
                          fill=_rgba((PINK, VIOLET, MINT)[index % 3], round(255 * max(0, 1 - v / .5))), width=16)
            self.put(frame, rays, (W / 2, 1010))
            self.flash(frame, v, .55, .05, SUN)
            after = self.sprite('click-after', lambda: words('나머지는 AI와 딸깍 PD가!', 64, INK))
            self.pop(frame, after, (W / 2, 1210), u, PRESS + .18)
        # the mascot: an idea, then a cheer
        name = 'tada' if u >= PRESS else 'idea'
        hop = -70 * abs(math.sin((u - PRESS) * 9)) * math.exp(-(u - PRESS) / .35) if u >= PRESS else 12 * math.sin(u * 5)
        rise = (1 - out_back((u - .15) / .4)) * 700
        self.put(frame, self.sticker(name, 600), (W / 2, H - 40 + hop + rise), anchor='mb')

    def _click_back(self):
        back = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(back)
        draw.ellipse((W - 420, -220, W + 260, 460), fill=_rgba(SUN, 150))
        draw.ellipse((-320, H - 620, 420, H + 120), fill=_rgba(VIOLET, 46))
        for row in range(12):
            for column in range(8):
                draw.ellipse((90 + column * 130, 1280 + row * 56, 98 + column * 130, 1288 + row * 56), fill=_rgba(INK, 26))
        return back

    @staticmethod
    def _button(down):
        sprite = Image.new('RGBA', (600, 230), (0, 0, 0, 0))
        draw = ImageDraw.Draw(sprite)
        draw.rounded_rectangle((20, 34, 580, 216), radius=88, fill=INK)
        draw.rounded_rectangle((20, 14 + down, 580, 196 + down), radius=88, fill=SUN, outline=INK, width=7)
        draw.text((300, 104 + down), '딸깍!', font=_font(104), fill=INK, anchor='mm')
        return sprite

    def _build(self, frame, u, part):
        number, count, length = part['scene'], part['count'], part['length']
        scene = self.plan['scenes'][number]
        has_dev = bool(part.get('dev'))
        frame.alpha_composite(self.bottom_shade, (0, H - self.bottom_shade.height))
        if not has_dev:
            frame.alpha_composite(self.top_shade)
        # header
        chip = self.sprite(('chip', number), lambda: pill(f'장면 {number + 1}/{count}', 44, INK, SUN, 'Black', outline=INK))
        title = self.sprite(('title', number), lambda: words(scene['title'], 80, WHITE, stroke=8 if not has_dev else 0, align='left'))
        slide = (1 - out_cubic(u / .3)) * -160
        self.put(frame, chip, (54 + slide, 44), alpha=min(1, u / .15), anchor='lt')
        self.put(frame, title, (48 + slide, 122), alpha=min(1, u / .15), anchor='lt')
        # the mascot films it all, from the corner
        self.put(frame, self.sticker('filming', 250), (W - 130, 258 + 5 * math.sin(u * 4) + (1 - out_back(u / .35)) * 260), anchor='mb')
        if int(u * 2) % 2 == 0:
            self.put(frame, self.sprite('rec', lambda: pill('● 촬영 중', 32, WHITE, '#e5484d', 'Black')), (W - 250, 30), anchor='rt')
        if has_dev:
            working = self.sprite('working', lambda: pill('AI가 유니티에서 만드는 중', 38, INK, MINT, 'Black', outline=INK))
            self.pop(frame, working, (26, EDITOR[0] + 16), u, .2, anchor='lt')
            if int(u * 3) % 2 == 0:
                fast = self.sprite('fast', lambda: pill('▶▶ 빨리 감기', 38, WHITE, INK, 'Black'))
                self.put(frame, fast, (W - 26, EDITOR[0] + 16), anchor='rt')
            rule = self.sprite('rule', lambda: Image.new('RGBA', (W, 8), _rgba(SUN)))
            frame.alpha_composite(rule, (0, GAME_TOP - 4))
            now = self.sprite('now', lambda: pill('지금 게임 화면', 36, WHITE, VIOLET, 'Black', outline=INK))
            self.pop(frame, now, (26, GAME_TOP + 22), u, .3, anchor='lt')
        # the lines as bubbles, one at a time under the game's middle: the one before leaves upward as the next arrives
        times = bubble_times({'lines': scene.get('lines') or []})
        for index, when in enumerate(times):
            until = times[index + 1] if index + 1 < len(times) else None
            if u < when or (until is not None and u > until + .2):
                continue
            line = scene['lines'][index]
            sprite = self.sprite(('bubble', number, index), lambda line=line: bubble(line['speaker'], line['text'], line['mine']))
            p = (u - when) / .24
            leaving = 0 if until is None or u < until else (u - until) / .2
            x, anchor = (W - 44, 'rb') if line['mine'] else (44, 'lb')
            self.put(frame, sprite, (x, 1800 + (1 - out_back(p)) * 60 - leaving * 90), alpha=min(1, p * 2.5) * (1 - leaving),
                     anchor=anchor)
        if part.get('tests'):
            badge = self.sprite(('badge', part['tests']), lambda: pill(f'테스트 {part["tests"]}개 통과', 40, INK, MINT, 'Black',
                                                                      outline=INK, check=True))
            self.pop(frame, badge, (W - 26, GAME_TOP + 22 if has_dev else 300), u, length - BADGE, anchor='rt', rise=-30)
        # steps
        gap, left = 14, 54
        each = (W - left * 2 - gap * (count - 1)) / count
        bars = Image.new('RGBA', (W, 30), (0, 0, 0, 0))
        draw = ImageDraw.Draw(bars)
        for index in range(count):
            x = left + index * (each + gap)
            draw.rounded_rectangle((x, 6, x + each, 22), radius=8, fill=_rgba(WHITE, 70))
            filled = 1 if index < number else min(1, u / length) if index == number else 0
            if filled > .02:
                draw.rounded_rectangle((x, 6, x + each * filled, 22), radius=8, fill=SUN)
        frame.alpha_composite(bars, (0, 1846))
        self.flash(frame, u, .6, .05)

    def _highlight(self, frame, u, part):
        number, length = part['number'], part['length']
        frame.alpha_composite(self.bottom_shade, (0, H - self.bottom_shade.height))
        minutes = self.plan.get('minutes')
        tag = self.sprite('done-tag', lambda: pill(f'AI와 {minutes}분 만에 완성 · 진짜 플레이 화면' if minutes else '완성한 게임 · 진짜 플레이 화면',
                                                   40, WHITE, VIOLET, 'Black', outline=INK))
        self.put(frame, tag, (40, 60), anchor='lt')
        tests = self.plan.get('tests')
        texts = ('3D 게임\n완성!', f'테스트 {tests}개\n통과' if tests else '끝까지\n플레이 돼요', '과정은 전부\n영상으로')
        colors = (SUN, MINT, WHITE)
        index = number % 3
        word = self.sprite(('high', index), lambda: words(texts[index], 128, colors[index], stroke=14, shadow=12))
        self.pop(frame, word, (W / 2, 1500), u, .1, length - .02)
        if part['speed'] != 1:
            # the slow part, between two bars
            bar = self.sprite('cine', lambda: Image.new('RGBA', (W, 150), _rgba('#000000')))
            inward = out_cubic(u / .3)
            frame.alpha_composite(bar, (0, round(-150 + 150 * inward)))
            frame.alpha_composite(bar, (0, round(H - 150 * inward)))
            slow = self.sprite('slow', lambda: pill('느린 화면', 38, INK, SUN, 'Black', outline=INK))
            self.pop(frame, slow, (W - 40, 180), u, .2, anchor='rt')
        self.flash(frame, u, .8, .06)

    def _end(self, frame, u, part):
        rise = out_back(max(0, u - .08) / .5)
        top = round(H - (H - 640) * rise)
        card = self.sprite('end-card', self._end_card)
        self.put(frame, card, (0, top), anchor='lt')
        hop = -46 * abs(math.sin(max(0, u - .5) * 7)) * math.exp(-max(0, u - .5) / .7)
        self.put(frame, self.sticker('celebrate', 600), (W / 2, top + 250 + hop), anchor='mb')
        mark = self.sprite('end-mark', lambda: words('딸깍 PD', 170, INK))
        line = self.sprite('end-line', lambda: words(TAGLINE, 56, VIOLET, 'Bold', spacing=.3))
        self.pop(frame, mark, (W / 2, top + 400), u, .45)
        self.pop(frame, line, (W / 2, top + 640), u, .75)
        made = self.sprite('end-made', lambda: words('이 쇼츠는 딸깍 PD가 찍고 편집했어요', 40, _rgba(INK, 170), 'Bold'))
        self.pop(frame, made, (W / 2, top + 830), u, 1.1)
        for index, label in enumerate(('가로 영상', '쇼츠', '썸네일', '제목')):
            chip = self.sprite(('end-chip', index), lambda label=label: pill(label, 40, INK, (SUN, MINT, PINK, WHITE)[index % 4], 'Black',
                                                                             outline=INK, check=True))
            self.pop(frame, chip, (150 + index * 260, top + 980), u, 1.35 + index * .14)
        self.flash(frame, u, .7, .06)

    @staticmethod
    def _end_card():
        card = Image.new('RGBA', (W, H - 640 + 200), (0, 0, 0, 0))
        draw = ImageDraw.Draw(card)
        draw.rounded_rectangle((0, 0, W, card.height + 80), radius=72, fill=PAPER, outline=INK, width=8)
        return card


# ── making ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _run(command, cwd, cancel=None, stdin=None):
    done = subprocess.run(command, cwd=str(cwd), capture_output=True, timeout=1800, creationflags=NO_WINDOW, input=stdin)
    if cancel is not None and cancel.is_set():
        raise RuntimeError('쇼츠 만들기를 멈췄어요.')
    if done.returncode != 0:
        raise RuntimeError('쇼츠 영상 조립에 실패했어요: ' + done.stderr.decode('utf-8', 'replace').strip()[-400:])
    return done


def make(plan, target, work, ffmpeg='ffmpeg', probe=None, progress=None, cancel=None, encoder=X264):
    """Make the Shorts file at `target`. probe(path) → seconds. Returns {'duration', 'parts'}. encoder:
    media.h264_encoder's choice; the parts are joined by copying, so when NVENC fails anywhere the Shorts is made again
    with libx264 from the start."""
    return software_again(lambda chosen: _make(plan, target, work, ffmpeg, probe, progress, cancel, chosen), encoder, cancel)


def _make(plan, target, work, ffmpeg, probe, progress, cancel, encoder):
    work = Path(work) / 'shorts'
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    progress = progress or (lambda fraction, message=None: None)
    paths = {s['tall'] for s in plan['scenes']} | {s['dev'] for s in plan['scenes'] if s.get('dev')}
    lengths = {path: probe(path) for path in paths}
    music = plan.get('bgm') if plan.get('bgm') and Path(plan['bgm']).is_file() else None
    parts = on_beat(timeline(plan, lengths), beat_of(music, ffmpeg) if music else None)
    for part in parts:
        if part['kind'] == 'build':
            scene = plan['scenes'][part['scene']]
            part.update(lines=scene.get('lines') or [], tests=scene.get('tests'),
                        focus=focus_of(part['dev'], lengths[part['dev']], ffmpeg) if part.get('dev') else None)
    total = parts[-1]['start'] + parts[-1]['length']
    # 1. the footage, part by part
    listing = []
    for index, part in enumerate(parts):
        if cancel is not None and cancel.is_set():
            raise RuntimeError('쇼츠 만들기를 멈췄어요.')
        inputs, graph = footage_command(part, plan, lengths)
        name = f'part-{index:02d}.mp4'
        _run([ffmpeg, '-v', 'error', '-y', *inputs, '-filter_complex', graph, '-map', '[v]', '-an', '-t', f'{part["length"]:.3f}',
              '-r', str(FPS), *h264_args(encoder, 14), '-pix_fmt', 'yuv420p', name], work, cancel)
        listing.append(f"file '{name}'")
        progress(.45 * (index + 1) / len(parts))
    (work / 'parts.txt').write_text('\n'.join(listing), encoding='utf-8')
    _run([ffmpeg, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', 'parts.txt', '-c', 'copy', 'footage.mp4'], work, cancel)
    # 2. the sound
    inputs, graph = audio_command(parts, plan, total)
    _run([ffmpeg, '-v', 'error', '-y', *inputs, '-filter_complex', graph, '-map', '[a]', '-t', f'{total:.3f}', '-c:a', 'pcm_s16le',
          'sound.wav'], work, cancel)
    progress(.5)
    # 3. the drawn layer over the footage, with the sound
    stage = Stage(plan, parts)
    count = round(total * DRAWN_FPS)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    log = (work / 'mux.log').open('wb')
    process = subprocess.Popen(
        [ffmpeg, '-v', 'error', '-y', '-i', 'footage.mp4', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(DRAWN_FPS),
         '-i', '-', '-i', 'sound.wav', '-filter_complex', '[0:v][1:v]overlay=0:0:format=auto:eof_action=repeat[v]', '-map', '[v]',
         '-map', '2:a', '-t', f'{total:.3f}', '-r', str(FPS), *h264_args(encoder, 17, 'medium'), '-pix_fmt', 'yuv420p',
         '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(target)],
        cwd=str(work), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, creationflags=NO_WINDOW)
    try:
        for number in range(count):
            if cancel is not None and cancel.is_set():
                raise RuntimeError('쇼츠 만들기를 멈췄어요.')
            process.stdin.write(stage.frame(number / DRAWN_FPS).tobytes())
            if number % 15 == 0:
                progress(.5 + .5 * number / count)
        process.stdin.close()
        process.wait(timeout=900)
    except BaseException:
        process.kill()
        process.wait()  # let go of the files before a second try clears the folder
        raise
    finally:
        try:
            process.stdin.close()
        except OSError:  # ffmpeg is gone: the frames still in the pipe have nowhere to go
            pass
        log.close()
    if process.returncode != 0:
        raise RuntimeError('쇼츠 영상 조립에 실패했어요: ' + (work / 'mux.log').read_text('utf-8', 'replace').strip()[-400:])
    progress(1)
    return {'duration': total, 'parts': parts}
