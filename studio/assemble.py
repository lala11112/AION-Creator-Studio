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

from .capture import MAX_SECONDS, SCENE_CLIP_SECONDS
from .footage import cut_plan, media_kind
from .fonts import prepare_render_font
from .store import Invalid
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
        return self.studio.jobs.submit('episode-render', lambda progress, cancel: self._run(project_id, progress, cancel),
                                       project_id, 'render')

    def _run(self, project_id, progress, cancel):
        store, media = self.studio.store, self.studio.media
        project = store.get(project_id)
        lines, plan = voice_lines(project, self.studio.creator_of(project)), cut_plan(project)
        exports = store.project_dir(project_id) / 'exports'
        work = exports / ('assemble-' + uuid.uuid4().hex)
        work.mkdir(parents=True)
        font = prepare_render_font('Pretendard', work / 'fonts')
        missing = {'voices': 0, 'cuts': 0}
        scenes, files = [], {}
        try:
            for number, scene in enumerate(project['scenes'], 1):
                progress(.4 * (number - 1) / len(project['scenes']), f'장면 {number} 조립 중')
                own = [l for l in lines if l['sceneId'] == scene['id']]
                voiced = {l['key']: l['voice'] for l in own if l['voice'] and l['voice'].get('assetId')}
                missing['voices'] += len(own) - len(voiced)
                timeline = scene_timeline([{**l, 'duration': voiced[l['key']]['duration'] if l['key'] in voiced else None} for l in own])
                audio = work / f'scene-{number}.wav'
                self._audio(audio, timeline, [store.resolve_asset(project_id, voiced[l['key']]['assetId']) if l['key'] in voiced else None
                                              for l in own], work, cancel)
                # The written track can run a few samples past the plan; the scene must cover all of it.
                duration = max(timeline['duration'], media.probe(audio)['duration'])
                cuts = [c for c in plan if c['sceneId'] == scene['id'] and c['kind'] != 'skip']
                missing['cuts'] += sum(1 for c in cuts if not (c['footage'] and Path(c['footage']['path']).is_file()))
                picture = work / f'scene-{number}.mp4'
                self._picture(picture, cuts or [None], duration, font, work, cancel)
                files[f'v{number}'], files[f'a{number}'] = picture, audio
                scenes.append({'id': scene['id'], 'title': scene.get('title', ''), 'duration': duration,
                               'videoAssetId': f'v{number}', 'voiceAssetId': f'a{number}', 'captions': timeline['captions'],
                               'included': True, 'videoIn': 0, 'videoOut': None})
            synthetic = {'id': project_id, 'scenes': scenes, 'style': {'fontFamily': 'Pretendard', **(project.get('style') or {})}}
            result = media.render(synthetic, lambda key: files[key], exports, cancel=cancel,
                                  progress=lambda f, m: progress(.4 + .6 * f, m))
            record = store.register_export(project_id, result['path'], result['duration'], result.get('validation', {}),
                                           project['revision'])
            return {'export': record, 'metadataPath': result['metadataPath'], 'missing': missing}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _audio(self, target, timeline, sources, work, cancel):
        """The scene's voice track: each line's file placed at its start; unvoiced lines stay silent."""
        inputs, chains, labels = [], [], []
        for part, source in zip(timeline['parts'], sources):
            if source is None:
                continue
            n = len(inputs) // 2
            inputs += ['-i', str(source)]
            delay = int(round(part['start'] * 1000))
            chains.append(f'[{n}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={delay}|{delay}[l{n}]')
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
