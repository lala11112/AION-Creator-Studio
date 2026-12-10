"""The long-video finish: what a video of several minutes needs on top of the YouTube finish to read as an edited
video and not as scenes put end to end.

  a chapter card   before every scene: which scene of how many and its title, over that scene's own picture
  the materials    once, after the opening: the series' 3D models as the pictures they were made from, beginning with
                   the line of words one of them started as
  a closing card   what this episode made (scenes, the AI's minutes, tests passed, 3D models), the mascot, the tagline
  the build cuts   show the busiest part of the editor's window and not all its still panels, and wear a badge
                   saying the AI is at work and how long it really took, under a bar that fills
  the preview      right after the opening: a flash of a few other scenes, each where its picture moves most
  the music        changes with the story when the mood was left to the app: the picked mood opens, the second half
                   turns tense and the last scene is proud, each track fading into the next at a chapter card

Every card is drawn here frame by frame with Pillow (1920 x 1080) and piped to ffmpeg, as the Shorts' drawn layer is.
The assembler (assemble.EpisodeAssembler._long) puts the cards between the scenes as scenes of their own, each with
the sounds listed here; any of them may fail without costing the video.
"""
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .media import X264, h264_args, software_again
from .shorts import (INK, MINT, NIGHT, PAPER, PINK, SUN, VIOLET, WHITE, Stage, _font, _rgba, balanced, out_back, out_cubic,
                     pill, words, wrap)

W, H, FPS = 1920, 1080, 30
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
LEAST_SCENES = 3              # fewer scenes than this and the video gets no chapter cards
CHAPTER = 2.2                 # seconds a chapter card stays
CLOSING = 5.6
TYPE, SHOW = 2.7, 1.5         # the materials card: the words being typed, then the first picture alone
TILE_EVERY, GRID_HOLD = .17, 2.3
MODELS_MOST = 10
DRIFT = 72                    # pixels a card's backdrop slides while it shows
TAGLINE = '클릭 한번으로 당신의 모든 과정을 영상으로 기록하세요!'
CLOSING_STICKER = '11-celebrate-1.png'
BADGE_NAME = 'build-badge.png'
BAR = {'height': 10, 'color': SUN}
YOUTUBE_CHAPTER = 10          # seconds: YouTube shows no chapters when one is shorter
TEASE = .8                    # seconds each flash of the preview stays
TEASE_MOST, TEASE_LEAST = 4, 2  # how many scenes the preview flashes at most, and under how many there is none
TEASE_INTO = .45              # where a flash begins when the picture's movement cannot be measured
MUSIC = {'climax': 'tense', 'ending': 'proud'}  # the moods a long video's second half and its last scene turn to
MUSIC_FADE = 1.8              # seconds one track takes to give way to the next
put = Stage.put


# ── what goes where ─────────────────────────────────────────────────────────────────────────────────────────────────
def chapter_sounds():
    return [('whoosh1', 0.0), ('thud', .16)]


def tease_sounds():
    return [('whoosh1', 0.0)]


def tease_picks(spots, most=TEASE_MOST):
    """Which of the scenes that have something to flash the preview shows: at most `most`, spread over the episode
    and in its order."""
    spots = list(spots)
    if len(spots) <= most:
        return spots
    return [spots[round(number * (len(spots) - 1) / (most - 1))] for number in range(most)]


def materials_sounds(count):
    """Keys tapped while the words are typed, a pop for the picture, one for every tile of the grid."""
    typed = [('click', round(.3 + .21 * n, 2)) for n in range(10)]
    tiles = [('pop2' if n % 2 else 'pop1', round(TYPE + SHOW + .12 + TILE_EVERY * n, 2)) for n in range(count)]
    return [*typed, ('pop1', TYPE + .05), ('whoosh2', TYPE + SHOW - .12), *tiles, ('sparkle', round(TYPE + SHOW + .3 + TILE_EVERY * count, 2))]


def closing_sounds(rows):
    return [('thud', 0.0), *[('pop1', round(.55 + .28 * n, 2)) for n in range(rows)], ('sparkle', round(.75 + .28 * rows, 2))]


def materials_length(count):
    return TYPE + SHOW + TILE_EVERY * count + GRID_HOLD


def stats(scenes, minutes, tests, models):
    """The closing card's rows, biggest claims only where there is something to claim: [(figure, what it counts)]."""
    rows = [(f'{scenes}개', '장면을 만들었어요')] if scenes else []
    if minutes:
        rows.append((f'{minutes}분', 'AI가 게임을 만든 시간'))
    if tests:
        rows.append((f'{tests}개', '테스트를 통과했어요'))
    if models:
        rows.append((f'{models}개', '3D 모델이 들어갔어요'))
    return rows


def youtube_chapters(starts, titles):
    """The chapter list YouTube reads from a description: [{'at': seconds, 'title'}], the first at 0:00. `starts` is
    where each scene (its card) begins in the finished video. An opening shorter than YouTube's shortest chapter joins
    the first scene; None when YouTube would not show the list (under three chapters, or one too short)."""
    marks = [{'at': start, 'title': ' '.join(str(title or '').split()) or f'장면 {number}'}
             for number, (start, title) in enumerate(zip(starts, titles), 1)]
    if not marks:
        return None
    if marks[0]['at'] >= YOUTUBE_CHAPTER:
        marks.insert(0, {'at': 0, 'title': '미리 보기'})
    else:
        marks[0]['at'] = 0
    gaps = [after['at'] - before['at'] for before, after in zip(marks, marks[1:])]
    if len(marks) < 3 or any(gap < YOUTUBE_CHAPTER for gap in gaps):
        return None
    return [{'at': int(mark['at']), 'title': mark['title']} for mark in marks]


def chapter_text(chapters):
    return '\n'.join(f'{mark["at"] // 60}:{mark["at"] % 60:02d} {mark["title"]}' for mark in chapters or [])


def music_arc(marks, total, picked, known):
    """The music of a long video, so that one short loop is not heard from end to end: [(track id, start, end)].
    The picked mood opens, from the middle scene on the music turns tense, and the last scene (the result) is proud.
    `marks` is where each scene (its card) begins in the finished video and `known` the tracks there are. None when
    the video has too few scenes or the stretches come to one track."""
    count = len(marks)
    if count < LEAST_SCENES:
        return None
    middle, last = marks[count // 2], marks[-1]
    wanted = [(picked, 0.0, middle), (MUSIC['climax'] if MUSIC['climax'] in known else picked, middle, last),
              (MUSIC['ending'] if MUSIC['ending'] in known else picked, last, total)]
    arc, start = [], 0.0
    for track, _, end in wanted:
        if arc and (arc[-1][0] == track or end - start < MUSIC_FADE * 2):
            arc[-1] = (arc[-1][0], arc[-1][1], end)  # the same track goes on; a stretch too short to hear joins it
        elif end - start >= MUSIC_FADE * 2:
            arc.append((track, start, end))
        else:
            continue  # too short an opening: the next track starts where it would have
        start = end
    return arc if len(arc) > 1 else None


def music_filter(arc):
    """The filter graph laying the arc's tracks end to end, each fading into the next over MUSIC_FADE seconds.
    Input n is the n-th stretch's track, looped; the last runs a little long so the bed is never the shorter one."""
    parts = []
    for number, (_, start, end) in enumerate(arc):
        first, last = number == 0, number == len(arc) - 1
        length = end - start + (2 if last else MUSIC_FADE)
        fades = ('' if first else f',afade=t=in:d={MUSIC_FADE}') + ('' if last else f',afade=t=out:st={end - start:.3f}:d={MUSIC_FADE}')
        delay = '' if first else f',adelay={round(start * 1000)}:all=1'
        parts.append(f'[{number}:a:0]aformat=sample_rates=48000:channel_layouts=stereo,atrim=duration={length:.3f},'
                     f'asetpts=N/SR/TB{fades}{delay}[m{number}]')
    mixed = ''.join(f'[m{number}]' for number in range(len(arc)))
    return ';'.join(parts) + f';{mixed}amix=inputs={len(arc)}:duration=longest:normalize=0[a]'


def music(arc, paths, target, ffmpeg='ffmpeg', cwd=None):
    """The arc as one sound file. paths: {track id: its file}."""
    command = [ffmpeg, '-v', 'error', '-y']
    for track, _, _ in arc:
        command += ['-stream_loop', '-1', '-i', str(paths[track])]
    done = subprocess.run([*command, '-filter_complex', music_filter(arc), '-map', '[a]', '-c:a', 'pcm_s16le', str(target)],
                          cwd=str(cwd) if cwd else None, capture_output=True, timeout=600, creationflags=NO_WINDOW)
    if done.returncode != 0:
        raise RuntimeError('배경 음악을 잇지 못했어요: ' + done.stderr.decode('utf-8', 'replace').strip()[-300:])
    return Path(target)


# ── drawing ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def backdrop(picture=None):
    """A card's background: the scene's own picture out of focus and dark (a little wider than the frame, to slide),
    or the night colours when there is no picture."""
    size = (W + DRIFT, round((W + DRIFT) * H / W))
    if picture is not None:
        try:
            with Image.open(picture) as opened:
                small = opened.convert('RGB').resize((size[0] // 8, size[1] // 8), Image.BILINEAR)
            back = small.filter(ImageFilter.GaussianBlur(5)).resize(size, Image.BICUBIC).convert('RGBA')
            back.alpha_composite(Image.new('RGBA', size, _rgba(NIGHT, 150)))
            return back
        except OSError:
            pass
    back = Image.new('RGBA', size, _rgba(NIGHT))
    glow = Image.new('L', (size[0] // 8, size[1] // 8), 0)
    ImageDraw.Draw(glow).ellipse((glow.width * .2, glow.height * .05, glow.width * .8, glow.height * .95), fill=120)
    glow = glow.filter(ImageFilter.GaussianBlur(22)).resize(size, Image.BICUBIC)
    light = Image.new('RGBA', size, _rgba(VIOLET))
    light.putalpha(glow)
    back.alpha_composite(light)
    return back


def _view(back, p):
    """The frame-sized part of a backdrop, slid along by how far the card is through (0..1)."""
    left = round((back.width - W) * max(0.0, min(1.0, p)))
    top = (back.height - H) // 2
    return back.crop((left, top, left + W, top + H))


def _pop(frame, sprite, center, u, start, anchor='mm', rise=0, slide=0):
    """A sprite that pops in at `start` seconds: grows (by its middle), rises or slides into its place."""
    if sprite is None or u < start:
        return
    p = (u - start) / .28
    scale = .62 + .38 * out_back(p) if anchor == 'mm' else 1.0
    ease = 1 - out_cubic(p)
    put(frame, sprite, (center[0] - slide * ease, center[1] + rise * ease), scale, min(1.0, p * 2.4), anchor)


def _flash(frame, u, strength=.75, fall=.07):
    alpha = strength * math.exp(-u / fall)
    if alpha > .02:
        frame.alpha_composite(Image.new('RGBA', frame.size, _rgba(WHITE, round(255 * min(1, alpha)))))


def _fit(text, size, width, lines, weight='Black', least=44):
    """The text as at most `lines` balanced lines no wider than `width`, the size taken down until it fits."""
    while True:
        font = _font(size, weight)
        rows = balanced(text, font, width)
        if (len(rows) <= lines and all(font.getlength(row) <= width for row in rows)) or size <= least:
            return '\n'.join(rows[:lines]), size
        size -= 8


def chapter(number, count, title, back):
    """A chapter card → (seconds, draw(u) → picture)."""
    title, size = _fit(' '.join(str(title or '').split()) or f'장면 {number}', 124, 1180, 2)
    figure = words(f'{number:02d}', 330, SUN, stroke=10, shadow=12)
    name = words(title, size, WHITE, stroke=6, shadow=8, align='left')
    tag = pill(f'장면 {number} / {count}', 40, INK, MINT, 'Black', outline=INK)
    line = Image.new('RGBA', (name.width - 24, 14), _rgba(SUN))
    left = 250 + figure.width // 2 + 70          # where the title begins, beside the figure
    gap = 58
    dots = Image.new('RGBA', (gap * count + 20, 60), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dots)
    for index in range(1, count + 1):
        x, r = 10 + gap * (index - 1) + gap // 2, 15 if index == number else 9
        fill = _rgba(SUN) if index <= number else _rgba(WHITE, 90)
        draw.ellipse((x - r, 30 - r, x + r, 30 + r), fill=fill, outline=_rgba(INK) if index == number else None, width=3)

    def frame(u):
        picture = _view(back, u / CHAPTER)
        _pop(picture, figure, (250, H / 2 - 10), u, .02, slide=160)
        _pop(picture, tag, (left + 6, H / 2 - name.height / 2 - 78), u, .26, anchor='lt', rise=24)
        _pop(picture, name, (left - 8, H / 2 - name.height / 2 - 6), u, .14, anchor='lt', slide=-90)
        grown = out_cubic((u - .4) / .45)
        if grown > .01:
            put(picture, line.crop((0, 0, max(1, round(line.width * grown)), line.height)),
                (left + 6, H / 2 + name.height / 2 + 4), anchor='lt')
        put(picture, dots, (W / 2, H - 120), alpha=out_cubic((u - .35) / .3))
        _flash(picture, u)
        return picture
    return CHAPTER, frame


def _square(path, side):
    """A picture cut to a square around its middle, with round corners and a white edge; None when it cannot be read."""
    try:
        with Image.open(path) as opened:
            source = opened.convert('RGB')
    except OSError:
        return None
    short = min(source.size)
    box = ((source.width - short) // 2, (source.height - short) // 2)
    source = source.crop((box[0], box[1], box[0] + short, box[1] + short)).resize((side, side), Image.LANCZOS)
    tile = Image.new('RGBA', (side + 24, side + 36), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    radius = side // 9
    draw.rounded_rectangle((12, 24, side + 12, side + 24), radius=radius, fill=_rgba(INK, 130))
    draw.rounded_rectangle((6, 6, side + 18, side + 18), radius=radius + 6, fill=_rgba(WHITE))
    mask = Image.new('L', (side, side), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, side, side), radius=radius, fill=255)
    tile.paste(source, (12, 12), mask)
    return tile


def _grid(count):
    """Where the tiles of the grid stand: [(middle x, top y)], and how wide a tile is."""
    rows = [count] if count <= 5 else [math.ceil(count / 2), count // 2]
    side = 300 if len(rows) == 1 else 272
    step = side + 44
    tops = [400] if len(rows) == 1 else [286, 656]
    spots = []
    for row, top in zip(rows, tops):
        first = W / 2 - step * (row - 1) / 2
        spots += [(first + step * index, top) for index in range(row)]
    return spots, side


def materials(models):
    """The series' models, from the line of words to the pictures → (seconds, draw(u) → picture).
    models: [{'label', 'prompt', 'image': path}] (the first is the one whose words are typed)."""
    models = [m for m in models if m.get('image')][:MODELS_MOST]
    back = backdrop()
    first = models[0]
    font = _font(56, 'Bold')
    typed = wrap(' '.join(str(first.get('prompt') or first.get('label') or '').split()), font, 1300)
    if len(typed) > 2:
        last = typed[1]
        while last and font.getlength(last + '…') > 1300:
            last = last[:-1]
        typed = [typed[0], last.rstrip() + '…']
    letters = sum(len(row) for row in typed) or 1
    head = pill('시작은 글 한 줄', 46, INK, SUN, 'Black', outline=INK)
    box = Image.new('RGBA', (1480, 250), (0, 0, 0, 0))
    ImageDraw.Draw(box).rounded_rectangle((8, 20, 1472, 244), radius=44, fill=_rgba(INK, 130))
    ImageDraw.Draw(box).rounded_rectangle((4, 4, 1468, 228), radius=44, fill=PAPER, outline=INK, width=6)
    big = _square(first['image'], 520)
    drawn = pill('그림 한 장으로', 42, INK, MINT, 'Black', outline=INK)
    title = words(f'이번 게임의 3D 모델 {len(models)}개', 92, SUN, stroke=8, shadow=8)
    spots, side = _grid(len(models))
    tiles = []
    for model in models:
        label, size = _fit(' '.join(str(model.get('label') or '').split()) or '모델', 32, side - 30, 1, 'Bold', 20)
        tiles.append((_square(model['image'], side), pill(label, size, INK, PAPER, 'Bold', pad=(22, 10), outline=INK)))
    length = materials_length(len(models))

    def typing(u):
        """The box with as many letters as have been typed by u, a cursor after them."""
        sheet = box.copy()
        draw = ImageDraw.Draw(sheet)
        shown = round(letters * max(0.0, min(1.0, (u - .25) / (TYPE - .9))))
        for index, row in enumerate(typed):
            part = row[:max(0, shown)]
            shown -= len(row)
            draw.text((84, 62 + 78 * index if len(typed) > 1 else 100), part, font=font, fill=INK)
            if shown <= 0:
                if int(u * 2.6) % 2 == 0:
                    x = 84 + font.getlength(part) + 6
                    y = 62 + 78 * index if len(typed) > 1 else 100
                    draw.rectangle((x, y + 4, x + 8, y + 62), fill=_rgba(VIOLET))
                break
        return sheet

    def frame(u):
        picture = _view(back, u / length)
        if u < TYPE + SHOW:
            # the words, then the words gone small above the picture they became
            moved = out_cubic((u - TYPE) / .4)
            _pop(picture, head, (W / 2, 300 - 150 * moved), u, .05)
            put(picture, typing(u), (W / 2, 520 - 240 * moved), 1 - .38 * moved, min(1.0, u / .2))
            if u >= TYPE:
                _pop(picture, big, (W / 2, 690), u, TYPE + .05)
                _pop(picture, drawn, (W / 2 + 270, 430), u, TYPE + .3)
                _flash(picture, u - TYPE, .6)
            return picture
        v = u - TYPE - SHOW
        _pop(picture, title, (W / 2, 150), u, TYPE + SHOW + .02, rise=-40)
        for index, ((x, top), (tile, label)) in enumerate(zip(spots, tiles)):
            at = TYPE + SHOW + .12 + TILE_EVERY * index
            _pop(picture, tile, (x, top + side / 2 + 12), u, at)
            _pop(picture, label, (x, top + side + 44), u, at + .1)
        _flash(picture, v, .7)
        return picture
    return length, frame


def closing(rows, back, sticker=None):
    """The closing card → (seconds, draw(u) → picture). rows: stats(); sticker: the mascot's picture, or None."""
    mascot = None
    if sticker is not None:
        try:
            with Image.open(sticker) as opened:
                source = opened.convert('RGBA')
            mascot = source.resize((round(source.width * 600 / source.height), 600), Image.LANCZOS)
        except OSError:
            mascot = None
    left = 830 if mascot is not None else 330
    head = words('이번 편에서 한 일', 80, WHITE, stroke=6, shadow=8)
    lines = [(words(figure, 100, SUN, stroke=7, shadow=8), words(what, 54, WHITE, 'Bold', stroke=4, shadow=6)) for figure, what in rows]
    widest = max([figure.width for figure, _ in lines] or [0])
    mark = words('딸깍 PD', 84, WHITE, stroke=6, shadow=8)
    line = pill(TAGLINE, 40, INK, PAPER, 'Bold', pad=(36, 20), outline=INK)
    top = 250 if len(lines) <= 3 else 222
    step = min(132, (760 - top) // max(1, len(lines)))

    def frame(u):
        picture = _view(back, u / CLOSING)
        if mascot is not None:
            hop = -54 * abs(math.sin(max(0, u - .35) * 6.5)) * math.exp(-max(0, u - .35) / .8)
            _pop(picture, mascot, (430, 900 + hop), u, .1, anchor='mb', rise=260)
        _pop(picture, head, (left - 14, 96), u, .3, anchor='lt', slide=-70)
        for index, (figure, what) in enumerate(lines):
            at, y = .55 + .28 * index, top + step * index
            _pop(picture, figure, (left - 14 + widest - figure.width, y), u, at, anchor='lt', slide=-90)
            _pop(picture, what, (left + widest + 6, y + figure.height - what.height - 8), u, at + .08, anchor='lt', slide=-60)
        after = .75 + .28 * len(lines)
        _pop(picture, mark, (left - 14, 790), u, after, anchor='lt', rise=40)
        _pop(picture, line, (W / 2, 990), u, after + .2)
        _flash(picture, u)
        return picture
    return CLOSING, frame


def build_badge(target, minutes=None):
    """The badge a build cut wears, as a picture the size of the frame: the AI is at work, and for how long it really was."""
    sheet = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    label = pill('AI가 만드는 중', 44, WHITE, _rgba(INK, 235), 'Black', pad=(34, 18), outline=_rgba(WHITE, 200))
    dot = Image.new('RGBA', (30, 30), (0, 0, 0, 0))
    ImageDraw.Draw(dot).ellipse((0, 0, 29, 29), fill=_rgba(PINK), outline=_rgba(WHITE), width=3)
    put(sheet, label, (56, 44), anchor='lt')
    put(sheet, dot, (56 + label.width + 14, 44 + label.height // 2 - 20), anchor='lt')
    speed = pill(f'실제 {minutes}분 · 빨리 감기 ▶▶' if minutes else '빨리 감기 ▶▶', 38, INK, SUN, 'Black', pad=(28, 16), outline=INK)
    # Under the label and not beside it: the top middle of the frame is where a scene's keyword pops up.
    put(sheet, speed, (56, 44 + label.height + 14), anchor='lt')
    target = Path(target)
    sheet.save(target)
    return target


SLOWEST = .4          # a build film shorter than its slot plays slower, this much at most
LAPSE_LONGEST = 90    # a build film up to this long is the editor's own fast-forward film: its empty pictures are left out
DULL = .5             # a picture with less than this much of the film's usual colour shows nothing
DULL_MOST = .5        # ... unless that would leave out more than this much of the film


def build_pace(length, seconds, fastest):
    """How a build film of `length` seconds fills a slot of `seconds`, as (speed, the second it starts at). A long film
    is fast-forwarded and keeps its end, where the scene came to be. A film shorter than its slot (the editor's own
    fast-forward film is ten seconds or so) plays slower instead: at full speed it ran out and the cut stood on its
    last picture, often the empty scene the tests leave, for the rest of the slot."""
    speed = min(fastest, max(SLOWEST, length / max(seconds, .1)))
    return speed, max(0.0, length - seconds * speed)


def _crop(focus):
    return f'crop=iw*{focus[2]:.4f}:ih*{focus[3]:.4f}:iw*{focus[0]:.4f}:ih*{focus[1]:.4f},' if focus else ''


def build_filter(speed, size, seconds, focus=None, lively=None):
    """The filter graph of a dressed build cut. Inputs: 0 the recording, 2 the badge (a looped picture), 3 the bar
    (a plain colour as wide as the frame, slid in from the left as the cut plays). focus: the part of the editor's
    window to show (shorts.focus_of: x, y, width, height as fractions), the whole of it when None. lively: from
    lively_part, with the second to start at in place of the length: (level, rate, start) leaves out the pictures
    with less colour than `level` and starts `start` seconds into what is left."""
    if lively:
        level, rate, start = lively
        film = (f'{_crop(focus)}signalstats,metadata=mode=select:key=lavfi.signalstats.SATAVG:value={level:.3f}:function=greater,'
                f'setpts=N/{rate:.4f}/TB,trim=start={start:.3f},setpts=(PTS-STARTPTS)/{speed:.4f},{size}')
    else:
        film = f'setpts=PTS/{speed:.4f},{_crop(focus)}{size}'
    return (f'[0:v]{film}[film];[film][2:v]overlay=0:0[worn];'
            f"[worn][3:v]overlay=x='-W+W*min(1,t/{seconds:.4f})':y=0:eval=frame[v]")


def lively_part(path, length, focus=None, ffmpeg='ffmpeg', cwd=None):
    """What to leave out of the editor's fast-forward film: the pictures that show nothing. While tests run the editor
    stands on an empty scene, and in a fast-forward film those pictures flash by grey between the ones where the game
    is. They are told by their colour, beside the film's usual: (level, rate, seconds) is the colour a picture needs
    to stay in, the film's pictures a second, and how long the film is without the others. None when nothing is to be
    left out: every picture has its colour, too many have not (the film is what it is), or it cannot be measured."""
    try:
        done = subprocess.run(
            [str(ffmpeg), '-v', 'error', '-i', str(path), '-an', '-vf',
             f'{_crop(focus)}scale=160:90,signalstats,metadata=print:key=lavfi.signalstats.SATAVG:file=-', '-f', 'null', '-'],
            cwd=str(cwd) if cwd else None, capture_output=True, timeout=180, creationflags=NO_WINDOW)
        colours = [float(line.split('=', 1)[1]) for line in done.stdout.decode('utf-8', 'replace').splitlines()
                   if line.startswith('lavfi.signalstats.SATAVG=')]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if done.returncode != 0 or len(colours) < 8 or length <= 0:
        return None
    level = sorted(colours)[len(colours) * 3 // 4] * DULL
    kept = sum(1 for colour in colours if colour > level)
    if kept == len(colours) or kept < len(colours) * (1 - DULL_MOST):
        return None
    return level, len(colours) / length, length * kept / len(colours)


def liveliest(path, start, length, seconds, ffmpeg='ffmpeg', cwd=None):
    """Where a stretch of a video moves most: the second (of the video) at which the `seconds` that change most from
    frame to frame begin. The stretch is `length` seconds from `start`; a little under its middle when the movement
    cannot be measured."""
    room = max(0.0, length - seconds)
    fallback = start + room * TEASE_INTO
    rate = 5
    try:
        done = subprocess.run(
            [ffmpeg, '-v', 'error', '-ss', f'{max(0, start):.3f}', '-t', f'{length:.3f}', '-i', str(path), '-an', '-vf',
             f'fps={rate},scale=160:90,tblend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-',
             '-f', 'null', '-'], cwd=str(cwd) if cwd else None, capture_output=True, timeout=120, creationflags=NO_WINDOW)
        moved = [float(line.split('=', 1)[1]) for line in done.stdout.decode('utf-8', 'replace').splitlines()
                 if line.startswith('lavfi.signalstats.YAVG=')]
    except (OSError, ValueError, subprocess.SubprocessError):
        return fallback
    span = max(1, round(seconds * rate))
    if done.returncode != 0 or len(moved) <= span:
        return fallback
    sums = [sum(moved[at:at + span]) for at in range(len(moved) - span + 1)]
    return start + min(room, sums.index(max(sums)) / rate)


def bar_source():
    return f'color=c=0x{BAR["color"].lstrip("#")}:s={W}x{BAR["height"]}:r={FPS}'


# ── making ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def grab(source, at, target, ffmpeg='ffmpeg', cwd=None):
    """One frame of a video as a picture; None when it cannot be taken (the card then stands on the night colours)."""
    try:
        done = subprocess.run([ffmpeg, '-v', 'error', '-y', '-ss', f'{max(0, at):.3f}', '-i', str(source), '-frames:v', '1', str(target)],
                              cwd=str(cwd) if cwd else None, capture_output=True, timeout=120, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(target) if done.returncode == 0 and Path(target).is_file() else None


def write(target, seconds, draw, ffmpeg='ffmpeg', cwd=None, cancel=None, encoder=X264):
    """A card as a video file: draw(u) for every frame, a few frames past `seconds` so it is never the shorter one.
    encoder: media.h264_encoder's choice; when NVENC fails, the card is drawn again for libx264."""
    return software_again(lambda chosen: _write(target, seconds, draw, ffmpeg, cwd, cancel, chosen), encoder, cancel)


def _write(target, seconds, draw, ffmpeg, cwd, cancel, encoder):
    count = math.ceil(seconds * FPS) + 3
    target = Path(target)
    log = target.with_suffix('.log').open('wb')
    process = subprocess.Popen(
        [ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-an',
         *h264_args(encoder, 16), '-pix_fmt', 'yuv420p', str(target)],
        cwd=str(cwd) if cwd else None, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, creationflags=NO_WINDOW)
    try:
        for number in range(count):
            if cancel is not None and cancel.is_set():
                raise RuntimeError('영상 만들기를 멈췄어요.')
            process.stdin.write(draw(min(number / FPS, seconds)).convert('RGB').tobytes())
        process.stdin.close()
        process.wait(timeout=600)
    except BaseException:
        process.kill()
        process.wait()
        raise
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        log.close()
    if process.returncode != 0:
        raise RuntimeError('카드 영상을 만들지 못했어요: ' + target.with_suffix('.log').read_text('utf-8', 'replace').strip()[-300:])
    return target
