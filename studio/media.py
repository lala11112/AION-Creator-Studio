"""Local, source-preserving media editing using FFmpeg and optional faster-whisper.

All renders have a unique directory and a verified H.264/AAC final file. Narration
is retained as a separate temporary sidechain so BGM ducks beneath voice only.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid


def _sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _number(value, name, minimum=0, maximum=43200):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {name}") from None
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"Invalid {name}: expected {minimum} to {maximum}")
    return number


def _track(value, streams):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < len(streams):
        raise ValueError("Selected audio track is unavailable")
    return value


def _cancelled(cancel):
    if cancel is not None and cancel.is_set():
        raise RuntimeError("Media job cancelled")


def _timecode(value):
    cents = round(value * 100)
    return f"{cents // 360000}:{cents // 6000 % 60:02d}:{cents // 100 % 60:02d}.{cents % 100:02d}"


def _caption_text(text):
    # User text is literal, never libass override code. Avoid caption injection.
    return str(text).replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\r", "").replace("\n", r"\N")


_FRAME = 1 / 30


def _fixed(value):
    # Fixed-point text for ffmpeg options: Python writes values under 1e-4 as "1e-05", which ffmpeg refuses.
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _fade_length(value, name, maximum):
    # A fade shorter than one frame is no fade (and a zero-length fade is never written).
    length = _number(value or 0, name, 0, maximum)
    return length if length >= _FRAME else 0


def _scene_effects(scene, seconds):
    """Check a scene's effect data (scene-local seconds) the way captions are checked; unknown keys are ignored."""
    fx = scene.get("fx") or {}
    effects = {"fadeIn": _fade_length(fx.get("fadeIn"), "scene fade in", seconds),
               "fadeOut": _fade_length(fx.get("fadeOut"), "scene fade out", seconds), "zooms": [], "texts": []}
    for zoom in fx.get("zooms") or []:
        start = _number(zoom.get("start"), "zoom start", 0, seconds)
        end = _number(zoom.get("end"), "zoom end", 0, seconds)
        if end <= start:
            raise ValueError("Invalid zoom range")
        if end - start >= _FRAME:
            effects["zooms"].append((start, end))
    for item in fx.get("texts") or []:
        if item.get("kind") not in ("title", "keyword", "hook"):
            raise ValueError("Invalid effect text kind")
        start = _number(item.get("start"), "effect text start", 0, seconds)
        end = _number(item.get("end"), "effect text end", 0, seconds)
        if end <= start:
            raise ValueError("Invalid effect text range")
        if end - start >= _FRAME:
            effects["texts"].append((item["kind"], start, end, item.get("text", "")))
    return effects


def _zoom_filter(windows, width, height):
    # Per-frame size, then a fixed-size centre crop: 1.12x, 0.2 s in and 0.2 s out at each window's edges.
    level = None
    for start, end in windows:
        ramp = f"clip(min((t-{_fixed(start)})/0.2,({_fixed(end)}-t)/0.2),0,1)"
        level = ramp if level is None else f"max({level},{ramp})"
    zoom = f"(1+0.12*{level})"
    return (f"scale=w='trunc({width}*{zoom}/2)*2':h='trunc({height}*{zoom}/2)*2':eval=frame,"
            f"crop={width}:{height},setsar=1")


def _fade_out(seconds, duration):
    # Counted in frames so the last frame at 30 fps is already black (a timed fade-out stops a frame or two short).
    frames = max(1, round(duration * 30))
    return f"fade=t=out:s={max(0, math.ceil(seconds * 30 - 1e-6) - 1 - frames)}:n={frames}"


# Pop in (grow to a little over full size, settle), fade out over the last 0.2 s.
_POP = r"{\fscx60\fscy60\t(0,120,\fscx115\fscy115)\t(120,220,\fscx100\fscy100)\fad(0,200)}"


def _bgr(value, name):
    """'#rrggbb' as the 'bbggrr' an ASS colour is written with (the letters keep their case)."""
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError(f"Invalid {name}")
    return value[5:7] + value[3:5] + value[1:3]


def _font_name(value, name):
    font = str(value)
    if any(c in font for c in ",\r\n") or len(font) > 128:
        raise ValueError(f"Invalid {name}")
    return font


def _layout(value, width, height):
    """A checked copy of project["layout"] (output pixels), or None: the picture fills the frame as it always did.

    picture {x, y, width, height, border?, borderColor?}: where each scene's picture goes, over `background` ("blur":
    the picture itself, enlarged and blurred; or "#rrggbb"). captionTop: captions hang down from this line instead of
    standing on the bottom margin. headline / tag {text, bottom, size, color?}: words that stay for the whole video,
    standing on `bottom`. progress {y, height, color}: a bar that fills from left to right as the video plays.
    effectText {title: [x, y], keyword: [x, y]}: where the effect words pop up."""
    if value is None:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("picture"), dict):
        raise ValueError("Invalid layout")
    box = value["picture"]
    picture = {"width": int(_number(box.get("width"), "picture width", 16, width)) // 2 * 2,
               "height": int(_number(box.get("height"), "picture height", 16, height)) // 2 * 2,
               "border": int(_number(box.get("border", 0), "picture border", 0, 40)),
               "borderColor": _bgr(box.get("borderColor", "#ffffff"), "picture border colour")}
    picture["x"] = int(_number(box.get("x", 0), "picture x", 0, width - picture["width"]))
    picture["y"] = int(_number(box.get("y", 0), "picture y", 0, height - picture["height"]))
    background = value.get("background", "blur")
    if background != "blur":
        background = _bgr(background, "layout background")
    out = {"picture": picture, "background": background, "words": [], "progress": None, "effectText": {},
           "captionTop": None, "captionSide": None}
    if value.get("captionTop") is not None:
        out["captionTop"] = int(_number(value["captionTop"], "caption top", 0, height))
        out["captionSide"] = int(_number(value.get("captionSide", round(width * .06)), "caption side", 0, width / 2))
    for key in ("tag", "headline"):
        words = value.get(key)
        if not words or not str(words.get("text") or "").strip():
            continue
        out["words"].append({"kind": key, "text": str(words["text"]).strip(),
                             "bottom": int(_number(words.get("bottom"), key + " bottom", 0, height)),
                             "size": _number(words.get("size"), key + " size", 8, 400),
                             "color": _bgr(words.get("color", "#ffffff"), key + " colour")})
    bar = value.get("progress")
    if bar:
        out["progress"] = {"y": int(_number(bar.get("y"), "progress y", 0, height - 2)),
                           "height": int(_number(bar.get("height", 8), "progress height", 2, 64)) // 2 * 2,
                           "color": _bgr(bar.get("color", "#ffffff"), "progress colour")}
    for kind in ("title", "keyword"):
        spot = (value.get("effectText") or {}).get(kind)
        if spot is not None:
            out["effectText"][kind] = (int(_number(spot[0], "effect text x", 0, width)),
                                       int(_number(spot[1], "effect text y", 0, height)))
    return out


def _write_ass(path, scenes, style, width, height, layout=None):
    primary = "&H00" + _bgr(style.get("captionColor", "#ffffff"), "caption color")
    font = _font_name(style.get("fontFamily", "Malgun Gothic"), "caption font")
    heavy = _font_name(style.get("headlineFont", font), "headline font")
    font_size = _number(style.get("fontSize", 48), "font size", 8, 240)
    stroke = _number(style.get("stroke", 3), "caption stroke", 0, 20)
    alignment = {"bottom": 2, "center": 5, "middle": 5, "top": 8}.get(style.get("captionPosition", "bottom"))
    if alignment is None:
        raise ValueError("Invalid caption position")
    margin = max(10, round(height * .063))
    side = below = margin
    if layout and layout["captionTop"] is not None:
        alignment, side, below = 8, layout["captionSide"], layout["captionTop"]
    bold = -1 if style.get("captionBold") is True else 0
    text = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: caption,{font},{font_size},{primary},{primary},&H00110C08,&H98110C08,{bold},0,0,0,100,100,0,0,1,{stroke},0,{alignment},{side},{side},{below},1\n")
    kinds = {kind for scene in scenes for kind, *_ in _scene_effects(scene, scene["seconds"])["texts"]}
    if kinds - {"hook"}:
        keyword = 2 if alignment == 8 else 8
        text += (f"Style: fxTitle,{font},72,&H00FFFFFF,&H00FFFFFF,&H00110C08,&H64110C08,-1,0,0,0,100,100,0,4,1,7,3,7,{margin},{margin},{margin},1\n"
                 f"Style: fxKeyword,{font},96,&H0033D7FF,&H0033D7FF,&H00110C08,&H64110C08,-1,0,0,0,100,100,0,0,1,8,3,{keyword},{margin},{margin},{margin},1\n")
    if "hook" in kinds:
        # The opening words: big, in the middle, yellow on a dark outline.
        size = round(height * .12)
        text += (f"Style: fxHook,{heavy},{size},&H004DD8FF,&H004DD8FF,&H003A1B1B,&H96000000,-1,0,0,0,100,100,0,0,1,"
                 f"{max(4, round(size * .09))},{max(2, round(size * .05))},5,{margin},{margin},{margin},1\n")
    total = sum(scene["seconds"] for scene in scenes)
    for words in (layout["words"] if layout else []):
        name = "vHeadline" if words["kind"] == "headline" else "vTag"
        colour, lift = "&H00" + words["color"], height - words["bottom"]
        if words["kind"] == "headline":
            text += (f"Style: {name},{heavy},{words['size']},{colour},{colour},&H003A1B1B,&H96000000,-1,0,0,0,100,100,0,0,1,"
                     f"{max(3, round(words['size'] * .09))},{max(2, round(words['size'] * .05))},2,{side},{side},{lift},1\n")
        else:  # a label: its words on a dark box
            text += (f"Style: {name},{font},{words['size']},{colour},{colour},&H003A1B1B,&H003A1B1B,-1,0,0,0,100,100,0,0,3,"
                     f"{max(4, round(words['size'] * .3))},0,2,{side},{side},{lift},1\n")
    text += "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    for words in (layout["words"] if layout else []):
        name = "vHeadline" if words["kind"] == "headline" else "vTag"
        text += f"Dialogue: 2,{_timecode(0)},{_timecode(total)},{name},,0,0,0,,{_caption_text(words['text'])}\n"
    spots = layout["effectText"] if layout else {}
    cursor = 0
    for scene in scenes:
        for caption in scene.get("captions", []):
            start = _number(caption.get("start"), "caption start", 0, scene["seconds"])
            end = _number(caption.get("end"), "caption end", 0, scene["seconds"])
            if end <= start:
                raise ValueError("Invalid caption range")
            said = _caption_text(caption.get('text', ''))
            if caption.get("speaker"):
                # Who speaks, in that speaker's colour, before the words (never libass code from the name itself).
                accent = _bgr(caption.get("accent", "#ffffff"), "caption accent")
                said = f"{{\\c&H{accent}&}}{_caption_text(caption['speaker'])}{{\\c{primary[:2]}{primary[4:]}&}}  {said}"
            text += f"Dialogue: 0,{_timecode(cursor + start)},{_timecode(cursor + end)},caption,,0,0,0,,{said}\n"
        for kind, start, end, words in _scene_effects(scene, scene["seconds"])["texts"]:
            name = {"title": "fxTitle", "hook": "fxHook"}.get(kind, "fxKeyword")
            place = f"{{\\an{7 if kind == 'title' else 5}\\pos({spots[kind][0]},{spots[kind][1]})}}" if kind in spots else ""
            text += f"Dialogue: 1,{_timecode(cursor + start)},{_timecode(cursor + end)},{name},,0,0,0,,{place}{_POP}{_caption_text(words)}\n"
        cursor += scene["seconds"]
    with path.open("x", encoding="utf-8-sig", newline="\n") as handle:
        handle.write(text)


NVENC, X264 = "h264_nvenc", "libx264"
# NVENC's fast p2 preset: a 3:40 episode (video, Shorts and thumbnail) rendered in 96 s where libx264 took 134-139 s,
# on a Ryzen 7 9700X with an RTX 4080 SUPER (FFmpeg 9.0.2, 2026-12-10). The slower presets make smaller files but win
# less (p4: 111 s), and p5 was slower than libx264 veryfast itself.
NVENC_PRESET = "p2"
# Each libx264 setting the app encodes with (CRF, preset) → the largest p2 constant quality that still scored at least
# libx264's VMAF and PSNR on every sample of the app's own pictures: Unity game footage, the editor's fast-forward
# film, a drawn card and the 60 fps Shorts. NVENC's scale is not CRF's, and for a picture that is never worse its files
# come out larger: that episode's video by 25 %, its Shorts by 80 %.
NVENC_CQ = {(14, "veryfast"): 20, (16, "veryfast"): 22, (17, "medium"): 21, (20, "veryfast"): 25, (23, "veryfast"): 29}


def h264_args(encoder, crf, speed="veryfast"):
    """FFmpeg's H.264 video settings at about libx264's `crf` and `speed`: libx264 itself, or NVENC at the constant
    quality measured to match it."""
    if encoder == NVENC:
        # No bitrate target (-b:v 0): the quality alone decides, whatever an FFmpeg version's default bitrate is.
        return ["-c:v", NVENC, "-preset", NVENC_PRESET, "-tune", "hq", "-rc", "vbr", "-cq", str(NVENC_CQ[crf, speed]),
                "-b:v", "0"]
    return ["-c:v", X264, "-preset", speed, "-crf", str(crf)]


def software_again(make, encoder, cancel=None):
    """make(encoder), and when NVENC fails at it, make(libx264) once more: the graphics card may make a render faster,
    never fail it. A file put together from parts (concat -c copy) must have every part from one encoder, so make()
    is the whole of such a file."""
    try:
        return make(encoder)
    except (RuntimeError, OSError):
        if encoder != NVENC or (cancel is not None and cancel.is_set()):
            raise
        return make(X264)


class MediaEngine:
    def __init__(self, ffmpeg=None, ffprobe=None, config_path=None):
        self.config = {}
        config_path = config_path or os.environ.get("CREATOR_STUDIO_MEDIA_CONFIG")
        if not config_path and os.environ.get("LOCALAPPDATA"):
            candidate = Path(os.environ["LOCALAPPDATA"]) / "Haijak/MediaTools/toolchain.json"
            if candidate.is_file():
                config_path = candidate
        if config_path:
            self.config = json.loads(Path(config_path).read_text(encoding="utf-8-sig"))
        self.ffmpeg = str(ffmpeg or self.config.get("ffmpeg") or shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe")
        self.ffprobe = str(ffprobe or self.config.get("ffprobe") or shutil.which("ffprobe") or r"C:\ffmpeg\bin\ffprobe.exe")
        self._encoder = None
        self._encoder_lock = threading.Lock()

    def _run(self, args, *, cwd=None, cancel=None, progress=None, duration=None, progress_range=(0, 1), report_path=None):
        _cancelled(cancel)
        command = [str(a) for a in args]
        progress_path = Path(report_path) if report_path else None
        if not progress_path and duration and cwd and command[0] == self.ffmpeg:
            progress_path = Path(cwd) / ("progress-" + uuid.uuid4().hex + ".txt")
            command[1:1] = ["-progress", str(progress_path), "-nostats"]
        try:
            process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       encoding="utf-8", errors="replace",
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except FileNotFoundError:
            raise RuntimeError("Local FFmpeg/ffprobe or transcription Python is missing; configure the installed media toolchain") from None
        last = -1
        try:
            while True:
                try:
                    stdout, stderr = process.communicate(timeout=.2)
                    break
                except subprocess.TimeoutExpired:
                    _cancelled(cancel)
                    if progress and progress_path and progress_path.exists():
                        try:
                            report = progress_path.read_text(encoding="utf-8", errors="replace")
                            matches = re.findall(r"out_time_us=(\d+)", report)
                            fraction = min(.99, int(matches[-1]) / 1_000_000 / duration) if matches else 0
                            if fraction > last:
                                low, high = progress_range
                                progress(low + fraction * (high - low), "Processing local media")
                                last = fraction
                        except OSError:
                            pass
            _cancelled(cancel)
            if process.returncode:
                raise RuntimeError("Local media operation failed: " + stderr[-3500:].strip())
            return stdout
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
            if progress_path:
                progress_path.unlink(missing_ok=True)

    def probe(self, path: Path) -> dict:
        path = Path(path)
        if not path.is_file():
            raise ValueError("Media source file does not exist")
        raw = json.loads(self._run([self.ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
        streams = raw.get("streams", [])
        videos = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
        video = videos[0] if videos else {}
        audio = []
        for stream in streams:
            if stream.get("codec_type") == "audio":
                tags = stream.get("tags", {})
                audio.append({"index": stream["index"], "ordinal": len(audio), "codec": stream.get("codec_name"),
                              "channels": stream.get("channels"), "sampleRate": int(stream.get("sample_rate", 0)),
                              "language": tags.get("language"), "title": tags.get("title")})
        duration = raw.get("format", {}).get("duration")
        if duration is None:
            durations = [float(s["duration"]) for s in streams if s.get("duration") not in (None, "N/A")]
            duration = max(durations, default=0)
        frame_rate = 0
        for value in [video.get("avg_frame_rate"), video.get("r_frame_rate")]:
            try:
                candidate = float(Fraction(value))
                if math.isfinite(candidate) and candidate > 0:
                    frame_rate = candidate
                    break
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        return {"duration": _number(duration or 0, "media duration", 0, 864000),
                "width": video.get("width"), "height": video.get("height"), "videoCodec": video.get("codec_name"),
                "audioStreams": audio, "frameRate": frame_rate, "size": path.stat().st_size}

    def _loudness(self, path, cwd, cancel=None):
        """Integrated loudness (LUFS) of a file's first audio track; None when it cannot be measured."""
        _cancelled(cancel)
        try:
            done = subprocess.run([self.ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
                                   "-af", "ebur128=framelog=quiet", "-f", "null", "-"], cwd=cwd, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=900,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            return None
        _cancelled(cancel)
        found = re.findall(r"\bI:\s+(-?\d+(?:\.\d+)?) LUFS", done.stderr or "")
        return float(found[-1]) if done.returncode == 0 and found else None

    def h264_encoder(self, cancel=None):
        """NVENC when this PC's FFmpeg can encode on an NVIDIA graphics card, else libx264. Found once per engine (one
        real frame through NVENC: listing encoders alone does not establish that a working GPU exists) and kept for
        every render after it; parallel jobs wait for the one look."""
        with self._encoder_lock:
            if self._encoder is None:
                # NVENC refuses pictures under about 145 x 49, so the test frame is well over that (a 64 x 64 frame
                # failed on an RTX 4080 SUPER and kept every render on the processor).
                try:
                    self._run([self.ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1",
                               "-frames:v", "1", "-c:v", NVENC, "-f", "null", "-"], cancel=cancel)
                    self._encoder = NVENC
                except RuntimeError:
                    _cancelled(cancel)
                    self._encoder = X264
            return self._encoder

    def preview(self, path: Path, output_dir: Path, progress=None, cancel=None) -> dict:
        """Create a browser proxy from the actual source picture, never from a scene.

        The first audio stream is retained when available. Proxies have no captions,
        narration substitution, timeline edits, or relationship to render readiness.
        """
        return software_again(lambda encoder: self._preview(path, output_dir, progress, cancel, encoder),
                              self.h264_encoder(cancel), cancel)

    def _preview(self, path, output_dir, progress, cancel, encoder):
        _cancelled(cancel)
        source = Path(path).resolve()
        if progress:
            progress(0, "Checking preview source")
        info = self.probe(source)
        if not info["width"] or not info["height"] or info["duration"] <= 0:
            raise ValueError("Preview requires a video source with a duration")
        duration = _number(info["duration"], "preview duration", .01, 43200)
        source_hash = _sha(source)
        fps = min(30, info["frameRate"] or 30)
        _cancelled(cancel)
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        work = output_dir / ("preview-" + uuid.uuid4().hex)
        work.mkdir()
        partial, final = work / "preview.partial.mp4", work / "preview.mp4"
        try:
            # Dynamic iw/ih refer to the source after FFmpeg's automatic rotation.
            # This fits inside 1280x720 without enlarging smaller sources.
            filters = ("scale=w='min(1280,iw)':h='min(720,ih)':"
                       f"force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1,fps={fps}")
            command = [self.ffmpeg, "-v", "error", "-n", "-i", source, "-map", "0:v:0",
                       "-vf", filters, *h264_args(encoder, 20), "-pix_fmt", "yuv420p"]
            if info["audioStreams"]:
                command += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2"]
            else:
                command += ["-an"]
            command += ["-t", str(duration), "-movflags", "+faststart", partial]
            if progress:
                progress(.03, "Creating browser preview from source frames")
            self._run(command, cwd=work, cancel=cancel, progress=progress, duration=duration,
                      progress_range=(.03, .86))
            if progress:
                progress(.87, "Validating complete preview decode")
            self._run([self.ffmpeg, "-v", "error", "-xerror", "-i", partial,
                       "-map", "0:v:0", "-map", "0:a:0?", "-f", "null", "-"], cwd=work,
                      cancel=cancel, progress=progress, duration=duration, progress_range=(.87, .98))
            encoded = self.probe(partial)
            if (encoded["videoCodec"] != "h264" or not encoded["width"] or not encoded["height"]
                    or encoded["width"] > 1280 or encoded["height"] > 720 or encoded["frameRate"] > 30.01
                    or abs(encoded["duration"] - duration) > max(.15, 1/fps)
                    or len(encoded["audioStreams"]) != int(bool(info["audioStreams"]))
                    or any(s["codec"] != "aac" for s in encoded["audioStreams"])):
                raise RuntimeError("Browser preview validation failed")
            _cancelled(cancel)
            if _sha(source) != source_hash:
                raise RuntimeError("Source changed while creating preview")
            partial.rename(final)
            result = {"path": str(final), "duration": encoded["duration"],
                      "validation": {"fullDecode": "passed", "inputHashesPreserved": True},
                      "sourceSha256": source_hash, "sha256": _sha(final), "encoder": encoder,
                      "width": encoded["width"], "height": encoded["height"], "frameRate": encoded["frameRate"],
                      "metadataPath": str(work / "preview.json")}
            with (work / "preview.json").open("x", encoding="utf-8") as handle:
                json.dump({**result, "createdAt": datetime.now(timezone.utc).isoformat(),
                           "sourceName": source.name, "proxy": True}, handle, ensure_ascii=False, indent=2)
            if progress:
                progress(1, "Browser preview validated")
            return result
        except BaseException:
            partial.unlink(missing_ok=True)
            final.unlink(missing_ok=True)
            if encoder == NVENC:  # made again with libx264 (or cancelled): nothing of this try is kept
                shutil.rmtree(work, ignore_errors=True)
            raise

    def render(self, project: dict, resolve_asset, output_dir: Path, progress=None, cancel=None) -> dict:
        return software_again(lambda encoder: self._render(project, resolve_asset, output_dir, progress, cancel, encoder),
                              self.h264_encoder(cancel), cancel)

    def _render(self, project, resolve_asset, output_dir, progress, cancel, encoder):
        _cancelled(cancel)
        if progress:
            progress(0, "Checking local media")
        selected = [dict(s) for s in project.get("scenes", []) if s.get("included", True)]
        if not selected:
            raise ValueError("No included scenes to render")
        if len(selected) > 1000:
            raise ValueError("Too many scenes to render")
        style = dict(project.get("style") or {})
        width = int(_number(style.get("outputWidth", 1920), "output width", 64, 3840)) // 2 * 2
        height = int(_number(style.get("outputHeight", 1080), "output height", 64, 2160)) // 2 * 2
        volumes = {name: _number(style.get(name, default), name, 0, 3) for name, default in
                   [("voiceVolume", 1), ("originalVolume", .3), ("bgmVolume", .16)]}
        sources = {}
        def asset(identifier):
            _cancelled(cancel)
            if identifier not in sources:
                path = Path(resolve_asset(identifier)).resolve()
                sources[identifier] = {"assetId": identifier, "path": path, "probe": self.probe(path), "sha256": _sha(path)}
            return sources[identifier]
        total = 0
        for scene in selected:
            seconds = _number(scene.get("duration", 6), "scene duration", .1, 3600)
            video_id, image_id = scene.get("videoAssetId"), scene.get("imageAssetId")
            if not video_id and not image_id:
                position = next((i for i, s in enumerate(project.get("scenes", []), 1) if s.get("id") == scene.get("id")), 0)
                title = str(scene.get("title") or "제목 없는 장면")
                raise ValueError(f"{position}번 장면 '{title}'에 촬영 영상이나 콘티 이미지가 없어요. 장면을 열어 연결해 주세요.")
            visual = asset(video_id or image_id)
            if not visual["probe"]["width"]:
                raise ValueError("Scene visual asset has no video or image")
            start = _number(scene.get("videoIn", 0), "video range start") if video_id else 0
            if video_id:
                available = visual["probe"]["duration"]
                if scene.get("videoOut") is not None:
                    end = _number(scene["videoOut"], "video range end")
                    seconds = _number(end - start, "scene duration", .1, 3600)
                if start + seconds > available + .05:
                    raise ValueError("Scene video range exceeds source duration")
                if visual["probe"]["audioStreams"]:
                    scene["track"] = _track(scene.get("audioStream", 0), visual["probe"]["audioStreams"])
                elif scene.get("audioStream") not in (None, 0):
                    raise ValueError("Selected audio track is unavailable")
            scene.update(seconds=seconds, start=start, visual=visual, isVideo=bool(video_id))
            if scene.get("voiceAssetId"):
                voice = asset(scene["voiceAssetId"])
                voice_track = _track(scene.get("voiceAudioStream", 0), voice["probe"]["audioStreams"])
                sample_rate = voice["probe"]["audioStreams"][voice_track]["sampleRate"] or 48000
                # Permit one sample plus ffprobe rounding, capped at one millisecond.
                # A frame-sized allowance can silently remove spoken syllables.
                tolerance = min(.001, 1 / sample_rate + .000001)
                if voice["probe"]["duration"] > seconds + tolerance:
                    raise ValueError("Voice duration exceeds scene duration; extend the scene to preserve narration")
                scene["voice"] = voice
            # Validate captions before invoking the renderer.
            for caption in scene.get("captions", []):
                a = _number(caption.get("start"), "caption start", 0, seconds)
                b = _number(caption.get("end"), "caption end", 0, seconds)
                if b <= a:
                    raise ValueError("Invalid caption range")
            scene["effects"] = _scene_effects(scene, seconds)
            total += seconds
        _number(total, "project duration", .1, 43200)
        fx = project.get("fx") or {}
        fades = {name: _fade_length(fx.get(name), "video " + label, total) for name, label in
                 [("fadeIn", "fade in"), ("fadeInAudio", "sound fade in"), ("fadeOut", "fade out"), ("fadeOutAudio", "sound fade out")]}
        bgm = asset(project["bgmAssetId"]) if project.get("bgmAssetId") else None
        if bgm:
            _track(project.get("bgmAudioStream", 0), bgm["probe"]["audioStreams"])
            if bgm["probe"]["duration"] <= 0:
                raise ValueError("BGM duration is empty")
        layout = _layout(project.get("layout"), width, height)
        # Asked for only by the episode flow; a project without these keys renders exactly as before.
        loudness = project.get("loudness")
        target = _number(loudness.get("target", -14), "loudness target", -40, -5) if loudness else None
        duck = {name: _number((style.get("bgmDuck") or {}).get(name, default), "music ducking " + name, low, high)
                for name, default, low, high in [("threshold", .015, .001, 1), ("ratio", 6, 1, 20),
                                                 ("attack", 15, .01, 2000), ("release", 300, .01, 9000)]}
        _cancelled(cancel)
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        work = output_dir / ("render-" + uuid.uuid4().hex)
        work.mkdir()
        final = work / "video.mp4"
        partial = work / "video.partial.mp4"
        try:
            _write_ass(work / "captions.ass", selected, style, width, height, layout)
            from .fonts import prepare_render_fonts
            prepare_render_fonts(style.get('fontFamily', 'Pretendard'), work / 'fonts')
            video = h264_args(encoder, 20)
            clips = []
            for index, scene in enumerate(selected):
                _cancelled(cancel)
                seconds = scene["seconds"]
                low = .05 + .55 * index / len(selected)
                high = .05 + .55 * (index + 1) / len(selected)
                if progress:
                    progress(low, f"Rendering scene {index + 1} of {len(selected)}")
                command = [self.ffmpeg, "-v", "error", "-n"]
                if scene["isVideo"]:
                    command += ["-ss", str(scene["start"]), "-i", scene["visual"]["path"]]
                else:
                    command += ["-loop", "1", "-framerate", "30", "-i", scene["visual"]["path"]]
                if scene.get("voice"):
                    command += ["-i", scene["voice"]["path"]]
                effects = scene["effects"]
                box = layout["picture"] if layout else {"width": width, "height": height}
                picture_fx = dims = ""
                if effects["zooms"]:
                    picture_fx += "," + _zoom_filter(effects["zooms"], box["width"], box["height"])
                if effects["fadeIn"]:
                    dims += f",fade=t=in:d={_fixed(effects['fadeIn'])}"
                if effects["fadeOut"]:
                    dims += "," + _fade_out(seconds, effects["fadeOut"])
                fitted = (f"[0:v:0]setpts=PTS-STARTPTS,scale={box['width']}:{box['height']}:force_original_aspect_ratio=decrease,"
                          f"pad={box['width']}:{box['height']}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,trim=duration={seconds}{picture_fx}")
                if not layout:
                    filters = [fitted + dims + "[v]"]
                else:
                    # The picture sits in its box over a background; a zoom moves only the picture, a fade the whole frame.
                    edge = box["border"]
                    frame = f",pad={box['width'] + 2 * edge}:{box['height'] + 2 * edge}:{edge}:{edge}:color=0x{box['borderColor'][4:6]}{box['borderColor'][2:4]}{box['borderColor'][0:2]}" if edge else ""
                    spot = f"overlay={box['x'] - edge}:{box['y'] - edge}{dims}[v]"
                    if layout["background"] == "blur":
                        small = (width // 8 * 2, height // 8 * 2)
                        filters = [fitted + ",split[fg0][far]",
                                   f"[far]scale={small[0]}:{small[1]}:force_original_aspect_ratio=increase,crop={small[0]}:{small[1]},"
                                   f"gblur=sigma=7,eq=brightness=-0.16:saturation=1.25,scale={width}:{height},setsar=1[bg]",
                                   f"[fg0]null{frame}[fg]", "[bg][fg]" + spot]
                    else:
                        tone = layout["background"]
                        filters = [fitted + frame + "[fg]",
                                   f"color=c=0x{tone[4:6]}{tone[2:4]}{tone[0:2]}:s={width}x{height}:r=30,trim=duration={seconds}[bg]",
                                   "[bg][fg]" + spot]
                audio_format = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
                if scene["isVideo"] and "track" in scene:
                    filters += [f"[0:a:{scene['track']}]asetpts=PTS-STARTPTS,{audio_format},"
                                f"volume={volumes['originalVolume']},apad,atrim=duration={seconds}[orig]"]
                else:
                    filters += [f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds}[orig]"]
                if scene.get("voice"):
                    filters += [f"[1:a:{scene.get('voiceAudioStream', 0)}]asetpts=PTS-STARTPTS,{audio_format},"
                                f"volume={volumes['voiceVolume']},apad,atrim=duration={seconds},asplit=2[voice][duck]"]
                else:
                    filters += [f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds},asplit=2[voice][duck]"]
                filters += ["[orig][voice]amix=inputs=2:normalize=0:duration=longest[mix]"]
                clip = work / f"scene-{index:04d}.mp4"
                command += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[mix]", "-map", "[duck]",
                            *video, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                            "-t", str(seconds), clip]
                self._run(command, cwd=work, cancel=cancel, progress=progress, duration=seconds, progress_range=(low, high))
                clips.append(clip)
            with (work / "concat.txt").open("x", encoding="utf-8", newline="\n") as handle:
                handle.write("\n".join(f"file '{p.name}'" for p in clips) + "\n")
            picture = work / "timeline.mp4"
            self._run([self.ffmpeg, "-v", "error", "-n", "-f", "concat", "-safe", "1", "-i", "concat.txt",
                       "-map", "0", "-c", "copy", picture], cwd=work, cancel=cancel)
            command = [self.ffmpeg, "-v", "error", "-n", "-i", picture]
            # Whole-video fades: the sound before the limiter, the picture after the captions so they darken too.
            sound_fx = video_fx = ""
            if fades["fadeInAudio"]:
                sound_fx += f"afade=t=in:d={_fixed(fades['fadeInAudio'])},"
            if fades["fadeOutAudio"]:
                sound_fx += f"afade=t=out:st={_fixed(total - fades['fadeOutAudio'])}:d={_fixed(fades['fadeOutAudio'])},"
            if fades["fadeIn"]:
                video_fx += f",fade=t=in:d={_fixed(fades['fadeIn'])}"
            if fades["fadeOut"]:
                video_fx += "," + _fade_out(total, fades["fadeOut"])
            # Loudness: the voice track (voice, game sound, effect sounds) is measured, then brought to the target with
            # one fixed gain, so the music keeps the same place under any voice; the limiter takes the peaks.
            measured = gain = None
            program, key, lift, limit = "[0:a:0]", "[0:a:1]", "", "0.95"
            if target is not None:
                measured = self._loudness(picture, work, cancel)
                gain = 0.0 if measured is None or measured < -55 else round(max(-20.0, min(24.0, target - measured)), 2)
                if gain:
                    lift = f"[0:a:0]volume={_fixed(gain)}dB[prog];[0:a:1]volume={_fixed(gain)}dB[key];"
                    program, key = "[prog]", "[key]"
                limit = "0.89"
            if bgm:
                command += ["-stream_loop", "-1", "-i", bgm["path"]]
                fade = min(1, total / 2)
                fade_in = min(fade, _number(style["bgmFadeIn"], "music fade in", .01, 10)) if style.get("bgmFadeIn") is not None else fade
                graph = (f"{lift}[1:a:{project.get('bgmAudioStream', 0)}]{audio_format},volume={volumes['bgmVolume']},"
                         f"atrim=duration={total},afade=t=in:d={fade_in},afade=t=out:st={total-fade}:d={fade}[bg];"
                         f"[bg]{key}sidechaincompress=threshold={_fixed(duck['threshold'])}:ratio={_fixed(duck['ratio'])}"
                         f":attack={_fixed(duck['attack'])}:release={_fixed(duck['release'])}[ducked];"
                         f"{program}[ducked]amix=inputs=2:duration=first:normalize=0,{sound_fx}alimiter=limit={limit}:level=0[a]")
            else:
                graph = f"{lift.split(';')[0] + ';' if lift else ''}{program}{sound_fx}alimiter=limit={limit}:level=0[a]"
            picture_filter = "subtitles=captions.ass:fontsdir=fonts" + video_fx
            if layout and layout["progress"]:
                # A bar as wide as the frame slides in from the left, so its right end marks how far the video is.
                bar = layout["progress"]
                colour = f"0x{bar['color'][4:6]}{bar['color'][2:4]}{bar['color'][0:2]}"
                picture_filter = (f"[in]drawbox=x=0:y={bar['y']}:w=iw:h={bar['height']}:color=white@0.28:t=fill[base];"
                                  f"color=c={colour}:s={width}x{bar['height']}:r=30[bar];"
                                  f"[base][bar]overlay=x='-w+w*t/{_fixed(total)}':y={bar['y']}:shortest=1," + picture_filter)
            command += ["-filter_complex", graph, "-map", "0:v:0", "-map", "[a]", "-vf", picture_filter,
                        *video, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                        "-t", str(total), "-movflags", "+faststart", partial]
            if progress:
                progress(.6, "Mixing voice and background music; burning captions")
            self._run(command, cwd=work, cancel=cancel, progress=progress, duration=total, progress_range=(.6, .9))
            if progress:
                progress(.9, "Validating complete video and audio decode")
            self._run([self.ffmpeg, "-v", "error", "-xerror", "-i", partial, "-map", "0:v:0", "-map", "0:a:0",
                       "-f", "null", "-"], cwd=work, cancel=cancel, progress=progress,
                      duration=total, progress_range=(.9, .98))
            info = self.probe(partial)
            if (info["videoCodec"] != "h264" or len(info["audioStreams"]) != 1
                    or info["audioStreams"][0]["codec"] != "aac"
                    or abs(info["duration"] - total) > max(.12, len(selected) / 30)):
                raise RuntimeError("Rendered media validation failed (codec or duration mismatch)")
            _cancelled(cancel)
            for source in sources.values():
                if _sha(source["path"]) != source["sha256"]:
                    raise RuntimeError("Source changed during rendering; export is not verified")
            partial.rename(final)
            result = {"path": str(final), "duration": info["duration"], "sha256": _sha(final),
                      "validation": {"fullDecode": "passed", "inputHashesPreserved": True},
                      "encoder": encoder, "metadataPath": str(work / "render.json"),
                      **({"loudness": {"target": target, "measured": measured, "gain": gain}} if target is not None else {})}
            metadata = {**result, "createdAt": datetime.now(timezone.utc).isoformat(), "projectId": project.get("id"),
                        "width": width, "height": height, "fps": 30, "sceneCount": len(selected),
                        "sources": [{"assetId": s["assetId"], "sha256": s["sha256"], "size": s["probe"]["size"]}
                                    for s in sources.values()]}
            with (work / "render.json").open("x", encoding="utf-8") as handle:
                json.dump(metadata, handle, ensure_ascii=False, indent=2)
            # Keep edit manifest/captions and the immutable final; discard internal encoded scratch.
            for path in [*clips, picture, work / "concat.txt"]:
                path.unlink(missing_ok=True)
            if progress:
                progress(1, "Export validated")
            return result
        except BaseException:
            partial.unlink(missing_ok=True)
            final.unlink(missing_ok=True)
            if encoder == NVENC:  # made again with libx264 (or cancelled): nothing of this try is kept
                shutil.rmtree(work, ignore_errors=True)
            raise

    def transcribe(self, path: Path, output_dir: Path, progress=None, cancel=None, audio_stream=0) -> dict:
        _cancelled(cancel)
        path = Path(path).resolve()
        info = self.probe(path)
        _track(audio_stream, info["audioStreams"])
        model = Path(self.config.get("asrModel", ""))
        if not (model / "model.bin").is_file():
            raise RuntimeError("A configured local faster-whisper model is required; set CREATOR_STUDIO_MEDIA_CONFIG to the installed toolchain.json")
        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="transcribe-", dir=output_dir))
        if progress:
            progress(0, "Extracting selected local audio track")
        try:
            wav = work / "audio.wav"
            source_hash = _sha(path)
            self._run([self.ffmpeg, "-v", "error", "-n", "-i", path, "-map", f"0:a:{audio_stream}",
                       "-vn", "-ac", "1", "-ar", "16000", wav], cwd=work, cancel=cancel,
                      progress=progress, duration=info["duration"], progress_range=(0, .15))
            result_path = work / "transcript.json"
            if progress:
                progress(.15, "Transcribing locally with faster-whisper; model loading may take a moment")
            worker = Path(__file__).with_name("media_transcribe_worker.py")
            report_path = work / "asr-progress.txt"
            self._run([self.config.get("python", sys.executable), "-B", worker, wav, model, result_path,
                       self.config.get("asrDevice", "auto"), report_path], cwd=work, cancel=cancel,
                      progress=progress, duration=info["duration"], progress_range=(.15, .99), report_path=report_path)
            result = json.loads(result_path.read_text(encoding="utf-8"))
            _cancelled(cancel)
            if _sha(path) != source_hash:
                raise RuntimeError("Source changed during transcription")
            result.update(path=str(result_path), audioStream=audio_stream, sourceSha256=source_hash)
            with result_path.open("w", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False, indent=2)
            if progress:
                progress(1, "Local draft transcription complete")
            return result
        finally:
            (work / "audio.wav").unlink(missing_ok=True)
