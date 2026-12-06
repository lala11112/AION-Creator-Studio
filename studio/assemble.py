"""Episode assembly: per scene, the lines' audio in script order (silence where a line has no voice yet),
captions timed by those lengths, and a picture made from the scene's cuts. The existing MediaEngine.render
then mixes, burns captions and validates the final MP4.

Cuts share a scene equally. A short capture (a scene clip included) plays again from its start, a short file the
creator attached holds its last frame; the AI's OBS recording is sped up to fit
(at most 16x, keeping its end where the result shows); a cut with no footage yet becomes a "준비 중" card
whose direction text is wrapped to the captions' side margins.
"""
import math
import shutil
import subprocess
import uuid
from pathlib import Path

from PIL import ImageFont

from . import fx, sfx_library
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


class EpisodeAssembler:
    sfx_folder = None  # the sound set to load; None = the bundled one (tests point it at their own folder)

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
                parts.append({'scene': scene, 'timeline': timeline, 'sources': sources, 'cuts': cuts})
            on = fx.switches(self.studio.settings)
            timelines = [p['timeline'] for p in parts]
            effects = self._effects(project, lines, timelines, on, refresh, progress, cancel) if any(on.values()) else None
            placed = effects['placed'] if effects and effects['placed'] and effects['placed']['items'] else None
            pictures, failed = {}, None
            try:
                result = self._assemble(project, parts, placed, effects, pictures, font, work, exports, progress, cancel)
            except Exception as exc:
                if cancel.is_set() or not placed:
                    raise
                # Effects must never cost the video: once more with no effect at all, reusing the pictures already made.
                failed = str(exc)[-300:]  # the cause, kept in the project only (never shown)
                result = self._assemble(project, parts, None, None, pictures, font, work, exports, progress, cancel)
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
                extra = {'fx': {'items': placed['items'] if placed and failed is None else [], **({'error': error} if error else {})}}
            record = store.register_export(project_id, result['path'], result['duration'], result.get('validation', {}),
                                           project['revision'], extra=extra)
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

    def _assemble(self, project, parts, placed, effects, pictures, font, work, exports, progress, cancel):
        """Voice tracks (with the placed sounds), the scene pictures (made once) and the render; no effect when placed is None."""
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
                           'videoAssetId': f'v{number}', 'voiceAssetId': f'a{number}', 'captions': timeline['captions'],
                           'included': True, 'videoIn': 0, 'videoOut': None, **({'fx': own_fx} if own_fx else {})})
        synthetic = {'id': project['id'], 'scenes': scenes, 'style': {'fontFamily': 'Pretendard', **(project.get('style') or {})},
                     **({'fx': placed['video']} if placed else {})}
        return media.render(synthetic, lambda key: files[key], exports, cancel=cancel,
                            progress=lambda f, m: progress(.4 + .6 * f, m))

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
