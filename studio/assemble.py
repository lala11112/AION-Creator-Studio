"""Episode assembly: per scene, the lines' audio in script order (silence where a line has no voice yet),
captions timed by those lengths, and a picture made from the scene's cuts. The existing MediaEngine.render
then mixes, burns captions and validates the final MP4.

Cuts share a scene equally. A short capture (a scene clip included) plays again from its start, a short file the
creator attached holds its last frame; the AI's OBS recording is sped up to fit
(at most 16x, keeping its end where the result shows); a cut with no footage yet becomes a "준비 중" card
whose direction text is wrapped to the captions' side margins.

The YouTube finish (on unless switched off in the settings): bigger, bolder captions with the other speaker's name in
colour, the sound brought to YouTube's loudness, music from the app's own set under the voice, a two-second opening
that shows the result first with the hook words over it, and beside the video a vertical one for Shorts and a
thumbnail. Each of these may fail without costing the video.
"""
import math
import shutil
import subprocess
import uuid
from pathlib import Path

from PIL import ImageFont

from . import bgm_library, fx, publish, sfx_library
from .ai import AIError
from .capture import MAX_SECONDS, SCENE_CLIP_SECONDS
from .footage import cut_plan, media_kind
from .fonts import prepare_render_font
from .store import Invalid, now
from .voice import voice_lines

LEAD, GAP, TAIL = .4, .3, .4
CHARS_PER_SECOND = 7
EMPTY_SCENE = 3.0
MAX_SPEEDUP = 16
CAPTURE_SLACK = 1  # seconds filmed on top of the time a cut is expected to be on screen
WIDTH, HEIGHT, FPS = 1920, 1080, 30
CARD_LABELS = {'capture': '자동 촬영', 'recording': '개발 과정', 'file': '직접 고를 영상',
               'screen': '화면 녹화', 'manual': '직접 촬영', 'image': '사진·스크린샷'}
CARD_FONT_SIZE, CARD_LINES = 56, 5
CARD_MARGIN = round(HEIGHT * .063)  # the captions' side margin (media._write_ass)
CARD_WIDTH = WIDTH - 2 * CARD_MARGIN
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# AI 꾸미기: a sound plays at 0.45 of its own level under the voice; one the scene's end cuts fades over its last 0.03 s.
SFX_LEVEL, SFX_EDGE = .45, .03
FX_PICKING = 'AI가 효과 자리를 고르고 있어요'
SFX_MISSING = {'message': '효과음 묶음을 찾지 못했어요.', 'code': 'sfx_missing'}
FX_ENCODE = {'message': '효과를 입히다가 문제가 생겼어요.', 'code': 'fx_encode'}
FX_FAILED = {'message': '효과 자리를 고르다가 문제가 생겼어요.', 'code': 'failed'}
# The YouTube finish.
LOUDNESS = -14                      # LUFS, where YouTube plays a video without turning it down
CAPTION_SIZE, CAPTION_STROKE = 58, 5
ACCENT = '#8CF2D9'                  # the name of a speaker who is not the creator
HEADLINE_FONT = 'Pretendard Black'
# The tracks are levelled to the same loudness as the voice: well under it while someone speaks, up in the gaps.
MUSIC = {'bgmVolume': .34, 'bgmDuck': {'threshold': .03, 'ratio': 5, 'attack': 20, 'release': 350}, 'bgmFadeIn': .15}
HOOK_SECONDS, HOOK_SHORTEST, HOOK_INTO = 2.0, 1.2, .45
HOOK_SOUNDS = (('whoosh1', 0.0), ('thud', .16))
# Shorts: the picture across the middle of a 9:16 frame, the hook words above it, the captions under it, all inside
# the part of the screen YouTube leaves free of its own buttons.
V_WIDTH, V_HEIGHT = 1080, 1920
V_PICTURE = {'x': 0, 'y': 620, 'width': 1080, 'height': 608}
V_HEADLINE = {'bottom': 572, 'size': 98, 'color': '#FFD84D'}
V_TAG_SIZE, V_TAG_GAP = 36, 40
V_BAR = {'y': 1228, 'height': 8, 'color': '#FFD84D'}
V_CAPTION = {'top': 1296, 'side': 96, 'size': 64, 'chars': 26}
V_EFFECT_TEXT = {'title': [40, 656], 'keyword': [540, 924]}
SHORTS_NAME, THUMBNAIL_NAME = 'shorts.mp4', 'thumbnail.jpg'
SHORTS_MESSAGE, THUMBNAIL_MESSAGE = '쇼츠용 세로 영상을 만들고 있어요', '썸네일을 만들고 있어요'
FINISH_FAILED = {'message': '영상 다듬기를 빼고 만들었어요.', 'code': 'finish_failed'}
SHORTS_FAILED = {'message': '쇼츠용 세로 영상은 만들지 못했어요.', 'code': 'shorts_failed'}
THUMBNAIL_FAILED = {'message': '썸네일은 만들지 못했어요.', 'code': 'thumbnail_failed'}


def scene_timeline(lines):
    """Lines in order: [{speaker, text, mine, duration|None}] → scene length, captions and audio placement."""
    if not lines:
        return {'duration': EMPTY_SCENE, 'captions': [], 'parts': []}
    cursor, captions, parts = LEAD, [], []
    for index, line in enumerate(lines):
        length = line['duration'] or max(1.0, len(line['text']) / CHARS_PER_SECOND)
        text = line['text'] if line['mine'] else f'{line["speaker"]}: {line["text"]}'
        captions.append({'start': cursor, 'end': cursor + length, 'text': text})
        parts.append({'index': index, 'start': cursor, 'duration': length})
        cursor += length + GAP
    return {'duration': cursor - GAP + TAIL, 'captions': captions, 'parts': parts}


def wrap_text(text, font_path, size, width, max_lines):
    """Greedy line breaking measured with the render font: at spaces, inside a word only when it alone is too wide.
    Past max_lines the last line ends with '…'."""
    font = ImageFont.truetype(str(font_path), size)
    lines, line = [], ''
    for word in text.split():
        joined = f'{line} {word}' if line else word
        if font.getlength(joined) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        line = ''
        for char in word:
            if line and font.getlength(line + char) > width:
                lines.append(line)
                line = ''
            line += char
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        last = lines[max_lines - 1]
        while last and font.getlength(last + '…') > width:
            last = last[:-1]
        lines = lines[:max_lines - 1] + [last.rstrip() + '…']
    return lines


def frame_slots(duration, count):
    """Frames per cut; a few spare frames so the picture is never shorter than the scene (render trims it)."""
    total = math.ceil(duration * FPS) + 3
    base = total // count
    return [base] * (count - 1) + [total - base * (count - 1)]


def caption_chunks(text, most):
    """A long line as pieces of at most `most` characters, cut at spaces and about as long as each other, so a narrow
    frame shows a few big words at a time. A single word is never cut."""
    words = text.split()
    if len(text) <= most or len(words) < 2:
        return [text]
    count = math.ceil(len(text) / most)
    goal = len(text) / count
    out, line = [], ''
    for word in words:
        joined = f'{line} {word}' if line else word
        if line and (len(joined) > most or (len(line) >= goal and len(out) < count - 1)):
            out.append(line)
            line = word
        else:
            line = joined
    return out + [line]


def finish_switches(settings):
    """The YouTube finish, on unless switched off: {'on', 'bgm', 'hook', 'shorts'}."""
    on = settings.get('videoFinish') is not False
    return {'on': on, **{key: on and settings.get(name) is not False
                         for key, name in (('bgm', 'videoBgm'), ('hook', 'videoHook'), ('shorts', 'videoShorts'))}}


class EpisodeAssembler:
    sfx_folder = None  # the sound set to load; None = the bundled one (tests point it at their own folder)
    bgm_folder = None  # the music set, likewise

    def __init__(self, studio):
        self.studio = studio

    def capture_seconds(self, project, scene_id):
        """How long the demo of a scene about to be built should move, and so how long its clips are filmed: the time
        one automatic cut will be on screen (the scene's lines as they stand, with real voice lengths where there are
        voices, shared by its cuts) plus a second of slack, so the clip need not play twice (real run 2026-12-04: 15 s
        of lines over an 8 s clip). Never under SCENE_CLIP_SECONDS, never over what a capture takes."""
        own = [l for l in voice_lines(project) if l['sceneId'] == scene_id]
        timeline = scene_timeline([{**l, 'duration': l['voice']['duration'] if (l['voice'] or {}).get('assetId') else None}
                                   for l in own])
        count = sum(1 for c in cut_plan(project) if c['sceneId'] == scene_id and c['kind'] != 'skip') or 1
        on_screen = max(frame_slots(timeline['duration'], count)) / FPS
        return max(SCENE_CLIP_SECONDS, min(MAX_SECONDS, math.ceil(on_screen + CAPTURE_SLACK)))

    def _ffmpeg(self, args, cwd, cancel):
        self.studio.check_cancel(cancel)
        done = subprocess.run([self.studio.media.ffmpeg, '-v', 'error', '-y', *args], cwd=str(cwd), capture_output=True,
                              timeout=1800, creationflags=NO_WINDOW)
        if done.returncode != 0:
            raise RuntimeError('영상 조립에 실패했어요: ' + done.stderr.decode('utf-8', 'replace').strip()[-300:])

    def start(self, project_id, data):
        project = self.studio.store.get(project_id)
        if not (project.get('episode') or {}).get('confirmedAt'):
            raise Invalid('대본·화면을 확정해야 MP4를 만들 수 있어요.')
        if not project.get('scenes'):
            raise Invalid('장면이 없어요.')
        refresh = (data or {}).get('fxRefresh') is True
        return self.studio.jobs.submit('episode-render', lambda progress, cancel: self._run(project_id, progress, cancel, refresh),
                                       project_id, 'render')

    def _run(self, project_id, progress, cancel, refresh=False):
        store, media = self.studio.store, self.studio.media
        project = store.get(project_id)
        lines, plan = voice_lines(project, self.studio.creator_of(project)), cut_plan(project)
        exports = store.project_dir(project_id) / 'exports'
        work = exports / ('assemble-' + uuid.uuid4().hex)
        work.mkdir(parents=True)
        font = prepare_render_font('Pretendard', work / 'fonts')
        missing = {'voices': 0, 'cuts': 0}
        try:
            # Every scene's lines, voices, timeline and cuts first: they are pure, and the effects are placed on them.
            parts = []
            for scene in project['scenes']:
                own = [l for l in lines if l['sceneId'] == scene['id']]
                voiced = {l['key']: l['voice'] for l in own if l['voice'] and l['voice'].get('assetId')}
                missing['voices'] += len(own) - len(voiced)
                timeline = scene_timeline([{**l, 'duration': voiced[l['key']]['duration'] if l['key'] in voiced else None} for l in own])
                sources = [store.resolve_asset(project_id, voiced[l['key']]['assetId']) if l['key'] in voiced else None for l in own]
                cuts = [c for c in plan if c['sceneId'] == scene['id'] and c['kind'] != 'skip']
                missing['cuts'] += sum(1 for c in cuts if not (c['footage'] and Path(c['footage']['path']).is_file()))
                parts.append({'scene': scene, 'timeline': timeline, 'sources': sources, 'cuts': cuts, 'lines': own})
            finish = self._finish(project, progress, cancel)
            on = fx.switches(self.studio.settings)
            timelines = [p['timeline'] for p in parts]
            effects = self._effects(project, lines, timelines, on, refresh, progress, cancel) if any(on.values()) else None
            placed = effects['placed'] if effects and effects['placed'] and effects['placed']['items'] else None
            pictures, causes = {}, []
            share = .55 if finish and finish['shorts'] else 1  # of the progress bar; the rest is the vertical video
            # Effects and the finish must never cost the video: when a render fails it is tried once more with no
            # effect at all, then once more with no finish either, reusing the pictures already made.
            tries = [(placed, finish), *([(None, finish)] if placed else []), *([(None, None)] if finish else [])]
            for attempt, (with_fx, with_finish) in enumerate(tries):
                try:
                    made = self._assemble(project, parts, with_fx, effects if with_fx else None, pictures, font, work, exports,
                                          lambda f, m: progress(share * f, m), cancel, with_finish)
                    break
                except Exception as exc:
                    if cancel.is_set() or attempt == len(tries) - 1:
                        raise
                    causes.append(str(exc)[-300:])  # the cause, kept in the project only (never shown)
            result = made['result']
            failed = causes[0] if placed and with_fx is None else None
            extras = self._extras(project, made, parts, finish, with_finish, causes, work, exports,
                                  lambda f, m: progress(share + (1 - share) * f, m), cancel) if finish else {}
            # Only now, with the video made, the project changes (the screen reloads it only after a job that succeeded).
            extra = None
            if effects is not None:
                record = effects['record']
                if failed is not None:
                    stamp = {'lastError': {**FX_ENCODE, 'at': now(), 'detail': failed}}
                    store.mutate(project_id, lambda p: p.update(fx={**(record or p.get('fx') or {}), **stamp}))
                elif record is not None:
                    store.mutate(project_id, lambda p: p.update(fx=record))
                error = FX_ENCODE if failed is not None else effects['error']
                items = placed['items'] if placed and failed is None else []
                if made['hook']:  # the opening comes before everything the effects were timed on, and takes the fade-in's place
                    items = [{**item, 'at': item['at'] + made['hook']['duration']} for item in items if item['kind'] != 'fade_in']
                extra = {'fx': {'items': items, **({'error': error} if error else {})}}
            if finish and finish['asked']:  # the words the AI wrote for this video, or that it was asked and had none
                store.mutate(project_id, lambda p: p.update(publish={**(p.get('publish') or {}), **finish['asked']}))
            record = store.register_export(project_id, result['path'], result['duration'], result.get('validation', {}),
                                           project['revision'], extra={**(extra or {}), **extras} or None)
            return {'export': record, 'metadataPath': result['metadataPath'], 'missing': missing}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _effects(self, project, lines, timelines, on, refresh, progress, cancel):
        """The effects of this render: {'placed', 'record' (new project record or None), 'error', 'files'}."""
        on, sounds, version, folder = dict(on), [], '', None
        state = {'placed': None, 'record': None, 'error': None, 'files': {}}
        if on['sound']:
            try:
                library = sfx_library.load(self.sfx_folder)
                sounds, version, folder = library['sounds'], library['version'], library['folder']
            except Exception:  # anything that breaks the loader counts as a missing set
                if cancel.is_set():
                    raise
                on['sound'], state['error'] = False, SFX_MISSING
        if not any(on.values()):
            return state
        # Effects must never cost the video: whatever goes wrong from here leaves them all out, as an AI failure does.
        try:
            outline = fx.outline(project, lines, timelines)
            mark = fx.fingerprint(outline, on, version)
            kept = project.get('fx') or {}
            if not refresh and kept.get('fingerprint') == mark:
                cues = kept.get('cues') or []
            else:
                progress(0, FX_PICKING)
                picked = fx.pick(self.studio, outline, sounds, on, cancel=cancel)
                cues = picked['cues']
                state['record'] = {'cues': cues, 'fingerprint': mark, 'ai': picked['ai'], 'pickedAt': now(), 'lastError': None}
            placed = fx.place(cues, timelines, sounds, on)
            state['files'] = {s['id']: {'path': folder / s['file'], 'duration': s['duration']} for s in sounds}
            state['placed'] = placed
        except AIError as exc:
            if cancel.is_set():
                raise
            return self._fx_failed(state, {'message': str(exc), 'code': exc.code}, {})
        except Exception as exc:
            if cancel.is_set():
                raise
            return self._fx_failed(state, FX_FAILED, {'detail': str(exc)[-300:]})
        return state

    @staticmethod
    def _fx_failed(state, failure, extra):
        """No effect at all; the project forgets the pick so the next press asks again (extra: kept, never shown)."""
        state['record'] = {'cues': [], 'fingerprint': '', 'ai': '', 'pickedAt': None, 'lastError': {**failure, 'at': now(), **extra}}
        state['placed'], state['files'], state['error'] = None, {}, failure
        return state

    def _assemble(self, project, parts, placed, effects, pictures, font, work, exports, progress, cancel, finish=None):
        """Voice tracks (with the placed sounds), the scene pictures (made once) and the render; no effect when placed is
        None, no finish when finish is None. → {'result', 'project' (what was rendered), 'files', 'hook'}."""
        media, scenes, files = self.studio.media, [], {}
        for number, part in enumerate(parts, 1):
            progress(.4 * (number - 1) / len(parts), f'장면 {number} 조립 중')
            timeline, own_fx = part['timeline'], placed['scenes'][number - 1] if placed else None
            sounds = [{'start': s['start'], **effects['files'][s['sound']]} for s in own_fx['sfx']] if own_fx else []
            audio = work / f'scene-{number}.wav'
            self._audio(audio, timeline, part['sources'], work, cancel, sounds)
            # The written track can run a few samples past the plan; the scene must cover all of it.
            duration = max(timeline['duration'], media.probe(audio)['duration'])
            if number not in pictures:  # kept only once made, so a picture that failed half-way is made again
                picture = work / f'scene-{number}.mp4'
                self._picture(picture, part['cuts'] or [None], duration, font, work, cancel)
                pictures[number] = picture
            files[f'v{number}'], files[f'a{number}'] = pictures[number], audio
            scene = part['scene']
            scenes.append({'id': scene['id'], 'title': scene.get('title', ''), 'duration': duration,
                           'videoAssetId': f'v{number}', 'voiceAssetId': f'a{number}',
                           'captions': self._captions(part) if finish else timeline['captions'],
                           'included': True, 'videoIn': 0, 'videoOut': None, **({'fx': own_fx} if own_fx else {})})
        style = {'fontFamily': 'Pretendard', **(project.get('style') or {})}
        synthetic = {'id': project['id'], 'scenes': scenes, 'style': style, **({'fx': placed['video']} if placed else {})}
        hook = None
        if finish:
            style.update(captionBold=True, headlineFont=HEADLINE_FONT, stroke=max(style.get('stroke', 3), CAPTION_STROKE))
            if style.get('fontSize', 48) == 48:  # the size nobody chose: the old default
                style['fontSize'] = CAPTION_SIZE
            synthetic['loudness'] = {'target': LOUDNESS}
            if finish['bgm']:
                files['bgm'] = finish['bgm']['path']
                synthetic['bgmAssetId'] = 'bgm'
                style.update(MUSIC)
            hook = self._hook(parts, scenes, finish, work, cancel) if finish['hook'] else None
            if hook:
                files['ahook'] = hook['audio']
                scenes.insert(0, hook['scene'])
                if placed:  # an opening that shows the result does not come up out of black
                    synthetic['fx'] = {**placed['video'], 'fadeIn': 0, 'fadeInAudio': 0}
        result = media.render(synthetic, lambda key: files[key], exports, cancel=cancel,
                              progress=lambda f, m: progress(.4 + .6 * f, m))
        return {'result': result, 'project': synthetic, 'files': files, 'hook': hook}

    def _finish(self, project, progress, cancel):
        """What the YouTube finish adds to this episode, or None when it is switched off: the words in force, the
        music track ({..., 'path'} or None), and whether the opening and the vertical video are wanted. The AI is asked
        for the words once per script; 'asked' is what the project keeps of that (None when nobody was asked)."""
        on = finish_switches(self.studio.settings)
        if not on['on']:
            return None
        series, asked = self.studio.series.of_project(project), None
        if publish.unasked(project):
            asked = {'asked': publish.fingerprint(project)}
            progress(0, publish.ASKING)
            try:
                asked['ai'] = publish.written(self.studio, project, cancel, publish.RENDER_ASK_TIMEOUT)
            except Exception:  # no AI, a slow or a wrong answer: the topic's words are used, and the video is made
                if cancel.is_set():
                    raise
            project = {**project, 'publish': {**(project.get('publish') or {}), **asked}}
        words, track = publish.effective(project, series), None
        if on['bgm']:
            try:
                library = bgm_library.load(self.bgm_folder)
                track = bgm_library.pick(library, (project.get('episode') or {}).get('recipe'), words['bgm'])
                track = {**track, 'path': library['folder'] / track['file']} if track else None
            except Exception:  # no music set: the video is made without music
                track = None
        return {'words': words, 'bgm': track, 'hook': on['hook'], 'shorts': on['shorts'], 'asked': asked,
                'series': (series or {}).get('name') or '', 'number': self.studio.publish.number(project)}

    @staticmethod
    def _captions(part, most=None):
        """A scene's captions for the finish: the words alone, the name of a speaker who is not the creator beside
        them in colour; with `most`, long lines in pieces that share the line's time by their length."""
        out = []
        for line, spot in zip(part['lines'], part['timeline']['parts']):
            who = {} if line['mine'] else {'speaker': line['speaker'], 'accent': ACCENT}
            # The name takes room on the first row of every piece.
            room = most and max(10, most - (0 if line['mine'] else len(line['speaker']) + 2))
            pieces = caption_chunks(line['text'], room) if most else [line['text']]
            start, end, total = spot['start'], spot['start'] + spot['duration'], sum(len(p) for p in pieces) or 1
            at = start
            for index, piece in enumerate(pieces):
                until = end if index == len(pieces) - 1 else at + (end - start) * len(piece) / total
                out.append({'start': at, 'end': until, 'text': piece, **who})
                at = until
        return out

    def _payoff(self, parts, scenes):
        """Where the result shows: the last cut with footage of its own (a filmed or attached video before the build
        recording or a still picture), as {'number', 'start', 'length'} inside that scene's picture; None without one."""
        found = None
        for number in range(len(parts), 0, -1):
            cuts = parts[number - 1]['cuts']
            duration = scenes[number - 1]['duration']
            slots = frame_slots(duration, len(cuts) or 1)
            for index in range(len(cuts) - 1, -1, -1):
                cut = cuts[index]
                footage = cut.get('footage')
                if not footage or not Path(footage['path']).is_file():
                    continue
                spot = {'number': number, 'start': sum(slots[:index]) / FPS, 'length': slots[index] / FPS, 'duration': duration}
                moving = cut['kind'] != 'recording' and footage.get('media') != 'image' and media_kind(footage['path']) != 'image'
                if moving:
                    return spot
                found = found or spot
        return found

    def _hook(self, parts, scenes, finish, work, cancel):
        """The opening: two seconds from where the result shows, the hook words big over it, a whoosh and a thud.
        None when the episode has one scene or no footage to show."""
        spot = self._payoff(parts, scenes) if len(parts) > 1 else None
        if not spot or min(HOOK_SECONDS, spot['duration']) < HOOK_SHORTEST:
            return None
        length = min(HOOK_SECONDS, spot['duration'])
        start = spot['start'] + max(0, min(spot['length'] - length, spot['length'] * HOOK_INTO))
        start = max(0, min(start, spot['duration'] - length))
        sounds = []
        try:
            library = sfx_library.load(self.sfx_folder)
            by_id = {sound['id']: sound for sound in library['sounds']}
            sounds = [{'start': at, 'path': library['folder'] / by_id[name]['file'], 'duration': by_id[name]['duration']}
                      for name, at in HOOK_SOUNDS if name in by_id]
        except Exception:  # no sound set: a silent opening
            if cancel.is_set():
                raise
        audio = work / 'hook.wav'
        self._audio(audio, {'duration': length, 'parts': []}, [], work, cancel, sounds)
        length = max(length, self.studio.media.probe(audio)['duration'])
        words = publish.two_lines(finish['words']['hook'])
        scene = {'id': 'hook', 'title': '', 'duration': length, 'videoAssetId': f'v{spot["number"]}', 'voiceAssetId': 'ahook',
                 'captions': [], 'included': True, 'videoIn': start, 'videoOut': start + length,
                 'fx': {'zooms': [{'start': 0, 'end': length}],
                        'texts': [{'kind': 'hook', 'start': .05, 'end': length - .08, 'text': words}] if words else []}}
        return {'scene': scene, 'audio': audio, 'duration': length, 'number': spot['number'], 'at': start + length / 2}

    def _vertical(self, made, parts, finish):
        """The same video for Shorts: 1080 x 1920, the picture across the middle over its own blur, the hook words
        above it for the whole video, the captions under it a few words at a time, a bar that fills as it plays."""
        rendered, scenes, own = made['project'], [], iter(parts)
        for scene in rendered['scenes']:
            if scene['id'] == 'hook':  # the words already stand above the picture
                scenes.append({**scene, 'fx': {**scene['fx'], 'texts': []}})
            else:
                scenes.append({**scene, 'captions': self._captions(next(own), V_CAPTION['chars'])})
        headline = publish.two_lines(finish['words']['hook'])
        lines = headline.count('\n') + 1
        tag = ' · '.join(filter(None, [finish['series'], f'{finish["number"]}편']))
        style = {**rendered['style'], 'outputWidth': V_WIDTH, 'outputHeight': V_HEIGHT, 'fontSize': V_CAPTION['size']}
        layout = {'picture': V_PICTURE, 'background': 'blur', 'captionTop': V_CAPTION['top'], 'captionSide': V_CAPTION['side'],
                  'headline': {**V_HEADLINE, 'text': headline},
                  'tag': {'text': tag, 'size': V_TAG_SIZE, 'color': '#ffffff',
                          'bottom': V_HEADLINE['bottom'] - round(lines * V_HEADLINE['size'] * 1.2) - V_TAG_GAP},
                  'progress': V_BAR, 'effectText': V_EFFECT_TEXT}
        # No fade from or to black: a Short starts on its picture and plays round again.
        return {**{k: v for k, v in rendered.items() if k != 'fx'}, 'scenes': scenes, 'style': style, 'layout': layout}

    def _extras(self, project, made, parts, finish, used, causes, work, exports, progress, cancel):
        """Beside the finished video: the vertical one and the thumbnail (each may fail alone), and what the finish
        did, for the export record. `used`: the finish the video was really made with (None: it had to be left out)."""
        result, folder, errors = made['result'], Path(made['result']['path']).parent, []
        root = self.studio.store.project_dir(project['id'])
        out = {}
        if used is None:
            errors.append({**FINISH_FAILED, 'detail': causes[-1] if causes else ''})
        if used and finish['shorts']:
            try:
                progress(0, SHORTS_MESSAGE)
                vertical = self.studio.media.render(self._vertical(made, parts, finish), lambda key: made['files'][key], exports,
                                                    cancel=cancel, progress=lambda f, m: progress(.95 * f, SHORTS_MESSAGE))
                target = folder / SHORTS_NAME
                shutil.move(vertical['path'], target)
                shutil.rmtree(Path(vertical['path']).parent, ignore_errors=True)
                out['shorts'] = {'name': SHORTS_NAME, 'relativePath': target.relative_to(root).as_posix(),
                                 'duration': vertical['duration'], 'size': target.stat().st_size}
            except Exception as exc:
                if cancel.is_set():
                    raise
                errors.append({**SHORTS_FAILED, 'detail': str(exc)[-300:]})
        if used:
            try:
                progress(.96, THUMBNAIL_MESSAGE)
                hook = made['hook']
                spot = self._payoff(parts, [s for s in made['project']['scenes'] if s['id'] != 'hook'])
                number, at = (hook['number'], hook['at']) if hook else \
                    (spot['number'], spot['start'] + spot['length'] * HOOK_INTO) if spot else (len(parts), 0)
                frame = work / 'thumbnail.png'
                self._ffmpeg(['-ss', f'{at:.3f}', '-i', str(made['files'][f'v{number}']), '-frames:v', '1', str(frame)], work, cancel)
                target = publish.draw_thumbnail(frame, finish['words']['thumbnail'], f'{finish["number"]}편', folder / THUMBNAIL_NAME)
                out['thumbnail'] = {'name': THUMBNAIL_NAME, 'relativePath': target.relative_to(root).as_posix(),
                                    'size': target.stat().st_size}
            except Exception as exc:
                if cancel.is_set():
                    raise
                errors.append({**THUMBNAIL_FAILED, 'detail': str(exc)[-300:]})
        track = finish['bgm'] if used else None
        out['finish'] = {'bgm': {'id': track['id'], 'name': track['name']} if track else None,
                         'hook': finish['words']['hook'] if made['hook'] else None,
                         'loudness': result.get('loudness'), **({'errors': errors} if errors else {})}
        return out

    def _audio(self, target, timeline, sources, work, cancel, sounds=()):
        """The scene's voice track: each line's file placed at its start; unvoiced lines stay silent. Each sound
        ({'start', 'path', 'duration'}) joins at its start, at SFX_LEVEL; the track keeps its length."""
        inputs, chains, labels = [], [], []
        for part, source in zip(timeline['parts'], sources):
            if source is None:
                continue
            n = len(inputs) // 2
            inputs += ['-i', str(source)]
            delay = int(round(part['start'] * 1000))
            chains.append(f'[{n}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={delay}|{delay}[l{n}]')
            labels.append(f'[l{n}]')
        for sound in sounds:
            n = len(inputs) // 2
            inputs += ['-i', str(sound['path'])]
            delay = int(round(sound['start'] * 1000))
            left = timeline['duration'] - delay / 1000
            edge = f',afade=t=out:st={max(0, left - SFX_EDGE):.4f}:d={SFX_EDGE}' if sound['duration'] > left else ''
            chains.append(f'[{n}:a]aresample=48000,aformat=channel_layouts=stereo,volume={SFX_LEVEL}{edge},adelay={delay}|{delay}[l{n}]')
            labels.append(f'[l{n}]')
        base = f'anullsrc=r=48000:cl=stereo,atrim=duration={timeline["duration"]:.4f}[base]'
        graph = ';'.join([base, *chains, f'[base]{"".join(labels)}amix=inputs={len(labels) + 1}:normalize=0:duration=first[out]'])
        self._ffmpeg([*inputs, '-filter_complex', graph, '-map', '[out]', '-c:a', 'pcm_s16le', str(target)], work, cancel)

    def _picture(self, target, cuts, duration, font, work, cancel):
        clips = []
        for i, (cut, frames) in enumerate(zip(cuts, frame_slots(duration, len(cuts)))):
            clip = work / f'{target.stem}-cut-{i}.mp4'
            self._cut(clip, cut, frames / FPS, font, work, cancel)
            clips.append(clip)
        listing = work / f'{target.stem}.txt'
        listing.write_text(''.join(f"file '{c.name}'\n" for c in clips), encoding='utf-8')
        self._ffmpeg(['-f', 'concat', '-safe', '0', '-i', listing.name, '-c', 'copy', str(target)], work, cancel)

    def _cut(self, target, cut, seconds, font, work, cancel):
        size = (f'scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,'
                f'setsar=1,fps={FPS}')
        out = ['-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ar', '48000', '-ac', '2',
               '-t', f'{seconds:.4f}', str(target)]
        silence = ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
        footage = cut and cut['footage'] if cut else None
        if not footage or not Path(footage['path']).is_file():
            card = work / f'{target.stem}.txt'
            label = (CARD_LABELS.get(cut.get('source')) or CARD_LABELS.get(cut['kind'], '화면')) if cut else '화면'
            # A file still to record shows its shot-list code, the name to give it in the materials folder.
            if cut and cut['kind'] == 'file' and cut.get('code'):
                label += f' · {cut["code"]}'
            direction = wrap_text((cut or {}).get('content', ''), font, CARD_FONT_SIZE, CARD_WIDTH, CARD_LINES)
            card.write_text('\n'.join([f'준비 중 · {label}', *direction]), encoding='utf-8')
            # expansion=none: the card prints the cut text as written ("체력 50%" would otherwise fail the render).
            text = (f"drawtext=fontfile='{Path(font).relative_to(work).as_posix()}':textfile='{card.name}':expansion=none:fontcolor=white:"
                    f"fontsize={CARD_FONT_SIZE}:line_spacing=18:x=(w-text_w)/2:y=(h-text_h)/2")
            self._ffmpeg(['-f', 'lavfi', '-i', f'color=c=0x2b2540:s={WIDTH}x{HEIGHT}:r={FPS}', *silence,
                          '-vf', text, '-map', '0:v', '-map', '1:a', *out], work, cancel)
            return
        source = footage['path']
        if footage.get('media') == 'image' or media_kind(source) == 'image':
            # A photo or screenshot holds for the whole slot, under the scene's voice.
            self._ffmpeg(['-loop', '1', '-framerate', str(FPS), '-i', source, *silence, '-vf', size,
                          '-map', '0:v', '-map', '1:a', *out], work, cancel)
            return
        info = self.studio.media.probe(Path(source))
        if cut['kind'] == 'recording':
            # The build recording is minutes long: fast-forward it into the slot, keeping its end.
            speed = min(MAX_SPEEDUP, max(1.0, info['duration'] / seconds))
            start = max(0.0, info['duration'] - seconds * speed)
            self._ffmpeg(['-ss', f'{start:.3f}', '-i', source, *silence, '-vf', f'setpts=PTS/{speed:.4f},{size}',
                          '-map', '0:v', '-map', '1:a', *out], work, cancel)
            return
        # A short capture plays again from its start: half a scene of one still picture reads as a broken video.
        # A scene's clips are filmed for as long as its lines were expected to keep them on screen when it was built
        # (capture_seconds), so this is for a voice slower than estimated, lines that grew afterwards and the 8 s
        # clips of scenes built before that. A short file the creator attached holds its last frame as before.
        # Either way its own sound (game audio) stays under the voice.
        loop = footage.get('source') == 'capture' and 0 < info['duration'] < seconds
        audio = ['-map', '0:a:0', '-af', 'apad'] if info['audioStreams'] else ['-map', '1:a']
        self._ffmpeg([*(['-stream_loop', '-1'] if loop else []), '-i', source, *silence,
                      '-vf', size if loop else f'{size},tpad=stop_mode=clone:stop_duration={seconds:.4f}',
                      '-map', '0:v', *audio, *out], work, cancel)
