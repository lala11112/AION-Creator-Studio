"""Real FFmpeg regressions; all fixtures are generated synthetic media."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

try:
    from studio.media import NVENC, NVENC_CQ, X264, MediaEngine, h264_args
except ImportError:
    MediaEngine = None

FFMPEG = Path(shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe")
FFPROBE = Path(shutil.which("ffprobe") or r"C:\ffmpeg\bin\ffprobe.exe")


def real_nvenc():
    """Whether this PC's FFmpeg encodes on an NVIDIA graphics card (asked of FFmpeg itself, not of the engine)."""
    if FFMPEG.is_file():
        done = subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1", "-frames:v", "1",
                               "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True)
        return done.returncode == 0
    return False


def made_by_x264(path):
    # libx264 writes its settings into the stream ("x264 - core ..."); NVENC writes nothing of the kind.
    return b"x264 - core" in Path(path).read_bytes()


@unittest.skipUnless(FFMPEG.is_file(), "real FFmpeg is required")
class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runtime = Path(__file__).resolve().parents[1] / ".runtime"
        runtime.mkdir(exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(dir=runtime)
        cls.root = Path(cls.temp.name)
        cls.config = cls.root / "empty-local-config.json"
        cls.config.write_text("{}", encoding="utf-8")
        cls.assets = {"video": cls.root / "synthetic-video.mp4",
                      "voice": cls.root / "synthetic-voice.wav",
                      "bgm": cls.root / "synthetic-bgm.wav",
                      "image": cls.root / "synthetic-image.bmp"}
        def run(args):
            subprocess.run([str(FFMPEG), "-v", "error", "-n", *args], check=True,
                           capture_output=True)
        run(["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=3",
             "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=3",
             "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=3",
             "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "libx264",
             "-c:a", "aac", "-pix_fmt", "yuv420p", str(cls.assets["video"])])
        for key, frequency in [("voice", 440), ("bgm", 110)]:
            run(["-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=48000:duration=1",
                 str(cls.assets[key])])
        run(["-f", "lavfi", "-i", "color=c=blue:s=320x180", "-frames:v", "1",
             str(cls.assets["image"])])
        cls.assets["mkv"] = cls.root / "synthetic-high-rate-source.mkv"
        cls.assets["silent_mkv"] = cls.root / "synthetic-silent-source.mkv"
        run(["-i", str(cls.assets["video"]), "-vf", "scale=1440:900,fps=60", "-t", "1",
             "-map", "0:v:0", "-map", "0:a:0", "-map", "0:a:1", "-c:v", "ffv1",
             "-c:a", "pcm_s16le", str(cls.assets["mkv"])])
        run(["-i", str(cls.assets["mkv"]), "-map", "0:v:0", "-c:v", "copy", "-an",
             str(cls.assets["silent_mkv"])])
        # Effect fixtures: a white clip, a black clip with a centred white square, a dark still, sine voices.
        cls.assets["white"] = cls.root / "synthetic-white.mp4"
        run(["-f", "lavfi", "-i", "color=c=white:s=320x180:r=30:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             str(cls.assets["white"])])
        cls.assets["square"] = cls.root / "synthetic-square.mp4"
        run(["-f", "lavfi", "-i", "color=c=black:s=640x360:r=30:d=4", "-f", "lavfi", "-i", "color=c=white:s=66x66:r=30:d=4",
             "-filter_complex", "[0][1]overlay=(W-w)/2:(H-h)/2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             str(cls.assets["square"])])
        cls.assets["dark"] = cls.root / "synthetic-dark.bmp"
        run(["-f", "lavfi", "-i", "color=c=0x202020:s=640x360", "-frames:v", "1", str(cls.assets["dark"])])
        for seconds in (2, 3):
            cls.assets[f"tone{seconds}"] = cls.root / f"synthetic-tone-{seconds}.wav"
            run(["-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}",
                 str(cls.assets[f"tone{seconds}"])])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.assertIsNotNone(MediaEngine, "MediaEngine must implement the local contract")
        self.engine = MediaEngine(FFMPEG, FFPROBE, config_path=self.config)
        self.project = {"id": "synthetic-test", "style": {"outputWidth": 320,
                        "outputHeight": 180, "fontSize": 22},
                        "bgmAssetId": "bgm", "scenes": [{"id": "one", "duration": 1.5,
                        "videoAssetId": "video", "videoIn": .5, "audioStream": 1,
                        "voiceAssetId": "voice", "captions": [{"start": 0,
                        "end": 1.3, "text": "합성 테스트 {\\pos(0,0)}\n둘째 줄"}]}]}

    def test_probe_preserves_audio_stream_ordinals(self):
        data = self.engine.probe(self.assets["video"])
        self.assertAlmostEqual(data["duration"], 3, delta=.1)
        self.assertEqual((data["width"], data["height"]), (320, 180))
        self.assertEqual([s["ordinal"] for s in data["audioStreams"]], [0, 1])

    def test_render_fully_decodes_and_preserves_every_input(self):
        before = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in self.assets.items()}
        updates = []
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders",
                                    progress=lambda fraction, message: updates.append(fraction))
        output = Path(result["path"])
        self.assertTrue(output.is_file())
        self.assertAlmostEqual(result["duration"], 1.5, delta=.08)
        self.assertEqual(result["validation"]["fullDecode"], "passed")
        info = self.engine.probe(output)
        self.assertEqual(info["videoCodec"], "h264")
        self.assertEqual(info["audioStreams"][0]["codec"], "aac")
        self.assertEqual(len(info["audioStreams"]), 1)
        self.assertEqual(before, {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in self.assets.items()})
        self.assertEqual(updates[-1], 1)
        self.assertEqual(updates, sorted(updates))
        metadata = json.loads(Path(result["metadataPath"]).read_text(encoding="utf-8"))
        self.assertEqual(metadata["sources"][0]["sha256"], before["video"])

    def test_image_scene_and_video_scene_have_scene_local_captions(self):
        self.project["scenes"].append({"id": "two", "imageAssetId": "image", "duration": .5,
                                       "captions": [{"start": 0, "end": .5, "text": "이미지"}]})
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        self.assertAlmostEqual(result["duration"], 2, delta=.08)
        ass = (Path(result["path"]).parent / "captions.ass").read_text(encoding="utf-8-sig")
        self.assertIn("0:00:01.50,0:00:02.00", ass)
        self.assertNotIn("{\\pos(0,0)}", ass)

    def test_repeated_exports_are_distinct(self):
        self.project["scenes"][0]["captions"] = []
        a = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        b = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        self.assertNotEqual(a["path"], b["path"])
        self.assertTrue(Path(a["path"]).is_file())

    def test_refuses_empty_timeline_invalid_timing_and_audio_track(self):
        for changes, phrase in [({"duration": float("nan")}, "duration"),
                                ({"videoIn": 4}, "range"),
                                ({"audioStream": 99}, "audio"),
                                ({"captions": [{"start": 1, "end": 9, "text": "x"}]}, "caption")]:
            with self.subTest(changes=changes):
                project = json.loads(json.dumps(self.project))
                project["scenes"][0].update(changes)
                with self.assertRaisesRegex(ValueError, phrase):
                    self.engine.render(project, self.assets.__getitem__, self.root / "renders")
        self.project["scenes"][0]["included"] = False
        with self.assertRaisesRegex(ValueError, "included"):
            self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")

    def test_pre_cancel_creates_no_export(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaisesRegex(RuntimeError, "cancel"):
            self.engine.render(self.project, self.assets.__getitem__, self.root / "cancelled", cancel=cancel)
        self.assertFalse((self.root / "cancelled").exists())

    def test_transcription_requires_configured_local_model(self):
        with self.assertRaisesRegex(RuntimeError, "local.*model|model.*local"):
            self.engine.transcribe(self.assets["voice"], self.root / "transcripts")

    def test_transcription_rejects_missing_audio_track_before_model_load(self):
        with self.assertRaisesRegex(ValueError, "audio"):
            self.engine.transcribe(self.assets["video"], self.root / "transcripts", audio_stream=99)

    def test_voice_never_silently_truncates(self):
        self.project["scenes"][0]["duration"] = .5
        self.project["scenes"][0]["captions"] = []
        with self.assertRaisesRegex(ValueError, "Voice duration"):
            self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")

    def test_one_second_voice_is_rejected_in_point_nine_second_scene(self):
        self.assertEqual(self.engine.probe(self.assets["voice"])["duration"], 1.0)
        self.project["scenes"][0]["duration"] = .9
        self.project["scenes"][0]["captions"] = []
        output = self.root / "voice-overrun"
        with self.assertRaisesRegex(ValueError, "Voice duration.*extend the scene"):
            self.engine.render(self.project, self.assets.__getitem__, output)
        self.assertFalse(output.exists())

    def test_one_millisecond_voice_overrun_is_rejected(self):
        self.project["scenes"][0]["duration"] = .999
        self.project["scenes"][0]["captions"] = []
        with self.assertRaisesRegex(ValueError, "Voice duration.*extend the scene"):
            self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")

    def test_one_audio_sample_voice_overrun_is_tolerated(self):
        self.project["scenes"][0]["duration"] = 1 - 1 / 48000
        self.project["scenes"][0]["captions"] = []
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        self.assertEqual(result["validation"]["fullDecode"], "passed")

    def test_unusually_low_sample_rate_cannot_expand_voice_tolerance(self):
        import wave
        voice = self.root / "synthetic-low-sample-rate.wav"
        with wave.open(str(voice), "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(10)
            stream.writeframes(b"\0" * 20)
        self.project["scenes"][0]["duration"] = .9
        self.project["scenes"][0]["captions"] = []
        def resolve(identifier):
            return voice if identifier == "voice" else self.assets[identifier]
        with self.assertRaisesRegex(ValueError, "Voice duration.*extend the scene"):
            self.engine.render(self.project, resolve, self.root / "renders")

    def test_cancel_during_scene_render_publishes_no_video(self):
        cancel = threading.Event()
        output = self.root / "mid-cancel"
        def progress(fraction, message):
            if fraction >= .05:
                cancel.set()
        with self.assertRaisesRegex(RuntimeError, "cancel"):
            self.engine.render(self.project, self.assets.__getitem__, output, progress=progress, cancel=cancel)
        self.assertEqual(list(output.rglob("video.mp4")), [])

    def test_selected_original_audio_track_is_audible(self):
        # Removing the selected source track would erase the 880 Hz spectral peak.
        self.project["bgmAssetId"] = None
        self.project["scenes"][0]["voiceAssetId"] = None
        self.project["scenes"][0]["captions"] = []
        self.project["style"]["originalVolume"] = 1
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        raw = subprocess.run([str(FFMPEG), "-v", "error", "-i", result["path"], "-map", "0:a:0",
                              "-f", "f32le", "-ac", "1", "-ar", "8000", "-"],
                             check=True, capture_output=True).stdout
        import array
        import math
        samples = array.array("f", raw)[800:4800]
        def power(frequency):
            real = sum(v * math.cos(2 * math.pi * frequency * i / 8000) for i, v in enumerate(samples))
            imag = sum(v * math.sin(2 * math.pi * frequency * i / 8000) for i, v in enumerate(samples))
            return real * real + imag * imag
        self.assertGreater(power(880), power(220) * 100)

    def test_captions_are_visibly_burned_into_video(self):
        # If subtitles cease rendering, decoded pixels match the uncaptained export.
        self.project["scenes"][0]["captions"] = [{"start": 0, "end": 1.4, "text": "한글 합성 검증"}]
        captioned = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        self.project["scenes"][0]["captions"] = []
        plain = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        def frame(result):
            return subprocess.run([str(FFMPEG), "-v", "error", "-ss", "0.5", "-i", result["path"],
                                   "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                  check=True, capture_output=True).stdout
        a, b = frame(captioned), frame(plain)
        self.assertEqual(len(a), 320 * 180 * 3)
        self.assertGreater(sum(abs(x - y) for x, y in zip(a, b)), 50000)

    def test_center_caption_position_is_supported(self):
        self.project["style"]["captionPosition"] = "center"
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        self.assertEqual(result["validation"]["fullDecode"], "passed")

    def test_unavailable_nvenc_falls_back_to_real_software_render(self):
        class NoGpuEngine(MediaEngine):
            def _run(self, args, **kwargs):
                if "h264_nvenc" in args and "null" in args:
                    raise RuntimeError("Synthetic unavailable GPU capability")
                return super()._run(args, **kwargs)
        engine = NoGpuEngine(FFMPEG, FFPROBE, config_path=self.config)
        result = engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        self.assertEqual(result["encoder"], "libx264")
        self.assertEqual(result["validation"]["fullDecode"], "passed")
        self.assertTrue(made_by_x264(result["path"]))

    def test_h264_settings_match_each_crf_on_either_encoder(self):
        self.assertEqual(h264_args(X264, 14), ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14"])
        self.assertEqual(h264_args(X264, 17, "medium"), ["-c:v", "libx264", "-preset", "medium", "-crf", "17"])
        # Every libx264 setting the app encodes with (media, assemble, longform, shorts) has its NVENC quality.
        for crf, speed in ((14, "veryfast"), (16, "veryfast"), (17, "medium"), (20, "veryfast"), (23, "veryfast")):
            args = h264_args(NVENC, crf, speed)
            self.assertEqual(args[:2], ["-c:v", "h264_nvenc"])
            self.assertEqual(args[args.index("-rc") + 1], "vbr")  # constant quality, no bitrate target
            self.assertEqual(args[args.index("-cq") + 1], str(NVENC_CQ[crf, speed]))
            self.assertEqual(args[args.index("-b:v") + 1], "0")
        veryfast = [NVENC_CQ[crf, "veryfast"] for crf in (14, 16, 20, 23)]
        self.assertEqual(veryfast, sorted(veryfast))  # a lower CRF, a lower CQ
        # NVENC's numbers are not libx264's: the same number would make a far bigger file than asked for.
        self.assertTrue(all(cq > crf for (crf, _), cq in NVENC_CQ.items()))

    def test_gpu_check_uses_a_frame_nvenc_accepts_and_is_made_once(self):
        checks = []

        class GpuEngine(MediaEngine):
            def _run(self, args, **kwargs):
                if "h264_nvenc" in args and "null" in args:
                    checks.append(args)
                    size = next(a for a in args if str(a).startswith("color=s=")).split("=")[2].split(":")[0]
                    width, height = map(int, size.split("x"))
                    if width < 145 or height < 49:  # what NVENC itself refuses
                        raise RuntimeError("Frame Dimension less than the minimum supported value")
                    return ""
                return super()._run(args, **kwargs)
        engine = GpuEngine(FFMPEG, FFPROBE, config_path=self.config)
        found = []
        threads = [threading.Thread(target=lambda: found.append(engine.h264_encoder())) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        found.append(engine.h264_encoder())
        self.assertEqual(found, [NVENC] * 5)
        self.assertEqual(len(checks), 1)

    def test_nvenc_failing_in_a_render_makes_it_again_with_libx264(self):
        class FailingGpuEngine(MediaEngine):
            tries = []

            def _run(self, args, **kwargs):
                if "h264_nvenc" in args and "null" in args:
                    return ""  # the check passes: a card is there
                if "h264_nvenc" in args:
                    self.tries.append(args)
                    raise RuntimeError("Local media operation failed: Synthetic NVENC failure (OpenEncodeSessionEx failed)")
                return super()._run(args, **kwargs)
        engine = FailingGpuEngine(FFMPEG, FFPROBE, config_path=self.config)
        output = self.root / "gpu-failed"
        result = engine.render(self.project, self.assets.__getitem__, output)
        self.assertEqual(result["encoder"], "libx264")
        self.assertEqual(result["validation"]["fullDecode"], "passed")
        self.assertTrue(made_by_x264(result["path"]))
        self.assertEqual(len(engine.tries), 1)  # NVENC was tried first
        self.assertEqual(list(output.iterdir()), [Path(result["path"]).parent])  # nothing left of the failed try
        preview = engine.preview(self.assets["mkv"], self.root / "gpu-failed-preview")
        self.assertEqual(preview["encoder"], "libx264")
        self.assertEqual(len(engine.tries), 2)
        cancel = threading.Event()
        cancel.set()
        with self.assertRaisesRegex(RuntimeError, "cancel"):  # a cancelled render is not made again
            engine.render(self.project, self.assets.__getitem__, self.root / "gpu-cancelled", cancel=cancel)
        self.assertFalse((self.root / "gpu-cancelled").exists())

    @unittest.skipUnless(real_nvenc(), "an NVIDIA graphics card with NVENC is required")
    def test_render_and_preview_use_nvenc_when_the_card_is_there(self):
        self.assertEqual(self.engine.h264_encoder(), NVENC)
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "gpu-renders")
        self.assertEqual(result["encoder"], NVENC)
        self.assertEqual(result["validation"]["fullDecode"], "passed")
        self.assertEqual(self.engine.probe(Path(result["path"]))["videoCodec"], "h264")
        self.assertFalse(made_by_x264(result["path"]))
        preview = self.engine.preview(self.assets["mkv"], self.root / "gpu-preview")
        self.assertEqual(preview["encoder"], NVENC)
        self.assertFalse(made_by_x264(preview["path"]))

    def test_background_music_ducks_beneath_voice_and_recovers_after_voice(self):
        self.project["scenes"][0]["duration"] = 2.5
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "renders")
        raw = subprocess.run([str(FFMPEG), "-v", "error", "-i", result["path"], "-map", "0:a:0",
                              "-f", "f32le", "-ac", "1", "-ar", "8000", "-"],
                             check=True, capture_output=True).stdout
        import array
        import math
        samples = array.array("f", raw)
        def bgm_amplitude(start):
            window = samples[round(start * 8000):round((start + .2) * 8000)]
            real = sum(v * math.cos(2 * math.pi * 110 * i / 8000) for i, v in enumerate(window))
            imag = sum(v * math.sin(2 * math.pi * 110 * i / 8000) for i, v in enumerate(window))
            return math.hypot(real, imag)
        self.assertGreater(bgm_amplitude(1.25), bgm_amplitude(.65) * 1.5)

    def _preview(self, source, output, **kwargs):
        self.assertTrue(callable(getattr(self.engine, "preview", None)), "MediaEngine.preview must create a browser-compatible proxy")
        return self.engine.preview(source, output, **kwargs)

    def test_mkv_preview_preserves_source_frames_audio_and_hash(self):
        source = self.assets["mkv"]
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        updates = []
        result = self._preview(source, self.root / "proxies", progress=lambda f, m: updates.append(f))
        proxy = Path(result["path"])
        self.assertEqual(proxy.suffix, ".mp4")
        self.assertEqual(result["validation"]["fullDecode"], "passed")
        self.assertEqual(before, hashlib.sha256(source.read_bytes()).hexdigest())
        info = self.engine.probe(proxy)
        self.assertEqual(info["videoCodec"], "h264")
        self.assertEqual(len(info["audioStreams"]), 1)
        self.assertEqual(info["audioStreams"][0]["codec"], "aac")
        self.assertLessEqual(info["width"], 1280)
        self.assertLessEqual(info["height"], 720)
        self.assertLessEqual(info["frameRate"], 30)
        self.assertAlmostEqual(result["duration"], 1, delta=.1)
        self.assertEqual(updates[-1], 1)
        self.assertEqual(updates, sorted(updates))
        def frame(path, filters=None):
            args = [str(FFMPEG), "-v", "error", "-ss", "0.2", "-i", str(path)]
            if filters:
                args += ["-vf", filters]
            return subprocess.run([*args, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                  check=True, capture_output=True).stdout
        expected = frame(source, f"scale={info['width']}:{info['height']},setsar=1,fps=30")
        actual = frame(proxy)
        self.assertEqual(len(actual), len(expected))
        self.assertLess(sum(abs(a-b) for a, b in zip(actual, expected)) / len(actual), 15)
        self.assertGreater(max(actual) - min(actual), 150)

    def test_preview_supports_silent_video(self):
        result = self._preview(self.assets["silent_mkv"], self.root / "proxies")
        self.assertEqual(self.engine.probe(Path(result["path"]))["audioStreams"], [])
        self.assertEqual(result["validation"]["fullDecode"], "passed")

    def test_preview_is_unique_and_does_not_upscale_smaller_video(self):
        a = self._preview(self.assets["video"], self.root / "proxies")
        b = self._preview(self.assets["video"], self.root / "proxies")
        self.assertNotEqual(a["path"], b["path"])
        info = self.engine.probe(Path(a["path"]))
        self.assertEqual((info["width"], info["height"]), (320, 180))

    def test_preview_cancellation_does_not_publish_file(self):
        cancel = threading.Event()
        cancel.set()
        output = self.root / "preview-cancelled"
        with self.assertRaisesRegex(RuntimeError, "cancel"):
            self._preview(self.assets["mkv"], output, cancel=cancel)
        self.assertFalse(output.exists())

    def test_preview_refuses_audio_only_input(self):
        with self.assertRaisesRegex(ValueError, "video"):
            self._preview(self.assets["voice"], self.root / "proxies")

    def _recorded_render(self, project):
        calls = []
        class Recording(MediaEngine):
            def _run(self, args, **kwargs):
                words = [str(a) for a in args]
                found = [words[i + 1] for i, w in enumerate(words) if w in ("-filter_complex", "-vf")]
                if found:
                    calls.append(found)
                return super()._run(args, **kwargs)
        engine = Recording(FFMPEG, FFPROBE, config_path=self.config)
        result = engine.render(project, self.assets.__getitem__, self.root / "renders")
        return calls, (Path(result["path"]).parent / "captions.ass").read_text(encoding="utf-8-sig")

    def test_render_without_effect_data_builds_todays_commands(self):
        self.project["scenes"].append({"id": "two", "imageAssetId": "image", "duration": .5,
                                       "captions": [{"start": 0, "end": .5, "text": "이미지"}]})
        plain = self._recorded_render(self.project)
        self.assertEqual(plain, (TODAYS_FILTERS, TODAYS_ASS))
        empty = json.loads(json.dumps(self.project))
        empty["fx"] = {}
        for scene in empty["scenes"]:
            scene["fx"] = {}
        zeros = json.loads(json.dumps(self.project))
        zeros["fx"] = {"fadeIn": 0, "fadeInAudio": 0, "fadeOut": 0, "fadeOutAudio": 0}
        for scene in zeros["scenes"]:
            scene["fx"] = {"fadeIn": 0, "fadeOut": 0, "zooms": [], "texts": [], "sfx": []}
        for variant in (empty, zeros):
            with self.subTest(fx=variant["fx"]):
                self.assertEqual(self._recorded_render(variant), plain)

    # Effects. Frames are decoded to RGB; brightness is the mean luma on 0..255, bright pixels are above 127.5.
    def _fx_render(self, scenes, fx=None, **style):
        project = {"id": "fx-test", "style": {"outputWidth": 320, "outputHeight": 180, "fontSize": 22, **style},
                   "scenes": scenes}
        if fx is not None:
            project["fx"] = fx
        return self.engine.render(project, self.assets.__getitem__, self.root / "fx-renders")

    @staticmethod
    def _frame(result, seconds):
        return subprocess.run([str(FFMPEG), "-v", "error", "-ss", str(seconds), "-i", result["path"], "-frames:v", "1",
                               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout

    @staticmethod
    def _lumas(frame):
        return [(frame[i] * 299 + frame[i + 1] * 587 + frame[i + 2] * 114) / 1000 for i in range(0, len(frame), 3)]

    def _brightness(self, result, seconds):
        lumas = self._lumas(self._frame(result, seconds))
        return sum(lumas) / len(lumas)

    def _bright_pixels(self, result, seconds):
        return sum(1 for value in self._lumas(self._frame(result, seconds)) if value > 127.5)

    @staticmethod
    def _rms(result, start, end=None):
        import array
        import math
        raw = subprocess.run([str(FFMPEG), "-v", "error", "-i", result["path"], "-map", "0:a:0", "-f", "f32le", "-ac", "1",
                              "-ar", "8000", "-"], check=True, capture_output=True).stdout
        samples = array.array("f", raw)
        window = samples[round(start * 8000):] if end is None else samples[round(start * 8000):round(end * 8000)]
        return math.sqrt(sum(v * v for v in window) / len(window))

    @staticmethod
    def _region_difference(a, b, width, height, left, top, right, bottom):
        # Mean absolute RGB difference inside a box given in fractions of the frame.
        total = count = 0
        for y in range(round(top * height), round(bottom * height)):
            row = y * width * 3
            for i in range(row + round(left * width) * 3, row + round(right * width) * 3):
                total += abs(a[i] - b[i])
                count += 1
        return total / count

    def _white_scene(self, seconds, **fx):
        scene = {"videoAssetId": "white", "videoIn": 0, "videoOut": seconds, "voiceAssetId": f"tone{seconds}", "captions": []}
        if fx:
            scene["fx"] = fx
        return scene

    def test_whole_video_fades(self):
        result = self._fx_render([self._white_scene(3)],
                                 {"fadeIn": .5, "fadeInAudio": .4, "fadeOut": .8, "fadeOutAudio": .35})
        total = result["duration"]
        self.assertLess(self._brightness(result, 0), 16)
        self.assertGreater(self._brightness(result, 1.5), 200)
        self.assertLess(self._brightness(result, total - .04), 40)
        middle = self._rms(result, 1.0, 1.1)
        self.assertLess(self._rms(result, 0, .1), middle * .25)
        self.assertLess(self._rms(result, total - .1), middle * .25)

    def test_sound_fade_also_applies_with_background_music(self):
        self.project["scenes"][0]["captions"] = []
        self.project["fx"] = {"fadeInAudio": .4, "fadeOutAudio": .35}
        result = self.engine.render(self.project, self.assets.__getitem__, self.root / "fx-renders")
        self.assertLess(self._rms(result, 0, .1), self._rms(result, .5, .6) * .25)

    def test_audio_fade_can_be_left_out(self):
        result = self._fx_render([self._white_scene(3)],
                                 {"fadeIn": .5, "fadeInAudio": 0, "fadeOut": .8, "fadeOutAudio": 0})
        middle = self._rms(result, 1.0, 1.1)
        self.assertAlmostEqual(self._rms(result, 0, .1), middle, delta=middle * .2)

    def test_scene_change_darkens_only_the_picture(self):
        result = self._fx_render([self._white_scene(2, fadeOut=.25), self._white_scene(2, fadeIn=.25)])
        self.assertLess(self._brightness(result, 1.97), 60)
        self.assertLess(self._brightness(result, 2.03), 60)
        self.assertGreater(self._brightness(result, 1.0), 200)
        self.assertGreater(self._brightness(result, 3.0), 200)
        middle = self._rms(result, .9, 1.1)
        self.assertAlmostEqual(self._rms(result, 1.9, 2.1), middle, delta=middle * .2)

    def test_zoom_enlarges_the_centre_for_its_window(self):
        size = {"outputWidth": 640, "outputHeight": 360}
        scene = {"videoAssetId": "square", "videoIn": 0, "videoOut": 4, "captions": []}
        plain = self._fx_render([scene], **size)
        zoomed = self._fx_render([{**scene, "fx": {"zooms": [{"start": 1.0, "end": 3.0}]}}], **size)
        before = self._bright_pixels(zoomed, .5)
        self.assertAlmostEqual(self._bright_pixels(zoomed, 2.0), before * 1.2544, delta=before * 1.2544 * .06)
        for seconds in (.5, 3.5):
            expected = self._bright_pixels(plain, seconds)
            self.assertAlmostEqual(self._bright_pixels(zoomed, seconds), expected, delta=expected * .01)
        self.assertTrue(before < self._bright_pixels(zoomed, 1.1) < self._bright_pixels(zoomed, 2.0))
        self.assertAlmostEqual(zoomed["duration"], 4, delta=1 / 30)
        info = self.engine.probe(Path(zoomed["path"]))
        self.assertEqual((info["width"], info["height"]), (640, 360))

    def _text_scenes(self, texts=None):
        second = {"imageAssetId": "dark", "duration": 5, "captions": []}
        if texts is not None:
            second["fx"] = {"texts": texts}
        return [{"imageAssetId": "dark", "duration": 1, "captions": []}, second]

    def test_titles_and_keywords_are_written_and_drawn(self):
        size = {"outputWidth": 640, "outputHeight": 360}
        texts = [{"kind": "title", "start": .2, "end": 2.6, "text": "보스 등장"},
                 {"kind": "keyword", "start": 3.0, "end": 4.2, "text": "진짜 됐다"}]
        plain = self._fx_render(self._text_scenes(), **size)
        shown = self._fx_render(self._text_scenes(texts), **size)
        ass = (Path(shown["path"]).parent / "captions.ass").read_text(encoding="utf-8-sig")
        self.assertRegex(ass, r"\nStyle: fxTitle,")
        self.assertRegex(ass, r"\nStyle: fxKeyword,")
        self.assertRegex(ass, r"\nDialogue: \d+,0:00:01\.20,0:00:03\.60,fxTitle,[^\n]*보스 등장\n")
        self.assertRegex(ass, r"\nDialogue: \d+,0:00:04\.00,0:00:05\.20,fxKeyword,[^\n]*진짜 됐다\n")
        title, before = self._frame(shown, 2.0), self._frame(plain, 2.0)
        self.assertGreater(self._region_difference(title, before, 640, 360, 0, 0, .5, .5), 5)
        self.assertLess(self._region_difference(title, before, 640, 360, .5, .5, 1, 1), .5)
        keyword, before = self._frame(shown, 4.6), self._frame(plain, 4.6)
        self.assertGreater(self._region_difference(keyword, before, 640, 360, 1 / 3, 0, 2 / 3, 1 / 3), 5)

    def test_keyword_moves_down_when_captions_are_on_top(self):
        size = {"outputWidth": 640, "outputHeight": 360, "captionPosition": "top"}
        texts = [{"kind": "keyword", "start": 3.0, "end": 4.2, "text": "진짜 됐다"}]
        plain = self._fx_render(self._text_scenes(), **size)
        shown = self._fx_render(self._text_scenes(texts), **size)
        keyword, before = self._frame(shown, 4.6), self._frame(plain, 4.6)
        self.assertGreater(self._region_difference(keyword, before, 640, 360, 0, .5, 1, 1), 1)
        self.assertLess(self._region_difference(keyword, before, 640, 360, 0, 0, 1, 1 / 3), .5)

    def test_effect_text_cannot_carry_ass_tags(self):
        scenes = self._text_scenes([{"kind": "keyword", "start": 1, "end": 2, "text": "{\\fs200}쾅"}])
        result = self._fx_render(scenes)
        ass = (Path(result["path"]).parent / "captions.ass").read_text(encoding="utf-8-sig")
        dialogue = [line for line in ass.splitlines() if line.startswith("Dialogue:")]
        self.assertEqual(len(dialogue), 1)
        self.assertNotIn("{\\fs200}", dialogue[0])
        self.assertIn("｛＼fs200｝쾅", dialogue[0])

    def test_fixed_point_numbers_never_use_an_exponent(self):
        from studio.media import _fixed
        for value, text in [(1e-05, "0.00001"), (5e-05, "0.00005"), (1234.5, "1234.5"), (0.25, "0.25"), (2, "2")]:
            with self.subTest(value=value):
                self.assertEqual(_fixed(value), text)

    def test_fades_shorter_than_a_frame_are_left_out(self):
        scenes = [{"imageAssetId": "dark", "duration": 1, "captions": []}]
        plain = self._recorded_render({"id": "tiny", "style": {"outputWidth": 320, "outputHeight": 180}, "scenes": scenes})
        tiny_scene = [{**scenes[0], "fx": {"fadeIn": .00001, "fadeOut": .00001,
                                           "zooms": [{"start": .5, "end": .51}],
                                           "texts": [{"kind": "title", "start": .5, "end": .51, "text": "x"}]}}]
        tiny = {"fadeIn": .00001, "fadeOut": .00001, "fadeInAudio": .00001, "fadeOutAudio": .00001}
        for project in [{"id": "tiny", "style": {"outputWidth": 320, "outputHeight": 180}, "scenes": tiny_scene},
                        {"id": "tiny", "style": {"outputWidth": 320, "outputHeight": 180}, "scenes": scenes, "fx": tiny}]:
            with self.subTest(project=project):
                self.assertEqual(self._recorded_render(project), plain)

    def test_sound_fade_with_a_tiny_start_still_renders(self):
        # total - fadeOutAudio = 0.00005 s: the afade start must be written without an exponent.
        result = self._fx_render([{"imageAssetId": "dark", "duration": 1, "captions": []}], {"fadeOutAudio": .99995})
        self.assertEqual(result["validation"]["fullDecode"], "passed")

    def test_bad_effect_data_is_refused(self):
        cases = [({"texts": [{"kind": "title", "start": 4, "end": 6, "text": "x"}]}, "effect text end"),
                 ({"texts": [{"kind": "keyword", "start": 2, "end": 2, "text": "x"}]}, "range"),
                 ({"texts": [{"kind": "sticker", "start": 1, "end": 2, "text": "x"}]}, "kind"),
                 ({"zooms": [{"start": 3, "end": 1}]}, "range"),
                 ({"zooms": [{"start": 1, "end": 9}]}, "zoom end"),
                 ({"fadeOut": 9}, "fade")]
        for fx, phrase in cases:
            with self.subTest(fx=fx):
                scenes = [{"imageAssetId": "dark", "duration": 5, "captions": [], "fx": fx}]
                with self.assertRaisesRegex(ValueError, phrase):
                    self._fx_render(scenes)
        with self.assertRaisesRegex(ValueError, "fade"):
            self._fx_render([{"imageAssetId": "dark", "duration": 5, "captions": []}], {"fadeIn": 6})

    def test_other_output_size_keeps_its_size(self):
        scenes = [{"imageAssetId": "dark", "duration": 2, "captions": [], "fx": {
            "zooms": [{"start": .3, "end": 1.5}], "texts": [{"kind": "title", "start": .2, "end": 1.8, "text": "제목"}]}}]
        result = self._fx_render(scenes, {"fadeIn": .5, "fadeOut": .5}, outputWidth=1280, outputHeight=720)
        self.assertEqual(result["validation"]["fullDecode"], "passed")
        info = self.engine.probe(Path(result["path"]))
        self.assertEqual((info["width"], info["height"], info["videoCodec"]), (1280, 720, "h264"))
        self.assertAlmostEqual(info["frameRate"], 30, delta=.01)

    # The YouTube finish (asked for by the episode flow only; a project without these keys is pinned above).
    def _vertical(self, **layout):
        return {"id": "tall", "style": {"outputWidth": 270, "outputHeight": 480, "fontSize": 18},
                "scenes": [{**self._white_scene(3), "captions": [{"start": .2, "end": 2.8, "text": "자막"}]}],
                "layout": {"picture": {"x": 0, "y": 150, "width": 270, "height": 152}, "background": "#102030", **layout}}

    def test_a_layout_puts_the_picture_in_its_box_with_words_and_a_bar(self):
        project = self._vertical(captionTop=330, headline={"text": "큰 글자", "bottom": 140, "size": 34, "color": "#FFD84D"},
                                 tag={"text": "시리즈 · 1편", "bottom": 80, "size": 12},
                                 progress={"y": 302, "height": 6, "color": "#FFD84D"})
        result = self.engine.render(project, self.assets.__getitem__, self.root / "tall-renders")
        info = self.engine.probe(Path(result["path"]))
        self.assertEqual((info["width"], info["height"]), (270, 480))
        rows = [self._frame(result, 1.5)[y * 270 * 3:(y + 1) * 270 * 3] for y in range(480)]
        mean = lambda row: sum(row) / len(row)
        self.assertGreater(mean(rows[225]), 235)           # the white picture, in its box
        self.assertLess(mean(rows[20]), 60)                # the background colour above the words
        self.assertLess(mean(rows[450]), 60)               # and under the captions
        bar = rows[305]                                    # the bar: yellow as far as the video has played, pale after
        self.assertGreater(bar[40 * 3] - bar[40 * 3 + 2], 100)
        self.assertLess(abs(bar[230 * 3] - bar[230 * 3 + 2]), 60)
        ass = (Path(result["path"]).parent / "captions.ass").read_text(encoding="utf-8-sig")
        self.assertRegex(ass, r"\nStyle: caption,[^\n]*,8,\d+,\d+,330,1\n")   # captions hang down from their line
        self.assertRegex(ass, r"\nDialogue: 2,0:00:00\.00,0:00:03\.00,vHeadline,[^\n]*큰 글자\n")
        self.assertRegex(ass, r"\nDialogue: 2,0:00:00\.00,0:00:03\.00,vTag,[^\n]*시리즈 · 1편\n")
        # The headline is drawn above the picture: yellow there, none in the same rows without it.
        plain = self.engine.render(self._vertical(), self.assets.__getitem__, self.root / "tall-renders")
        shown, bare = self._frame(result, 1.5), self._frame(plain, 1.5)
        self.assertGreater(self._region_difference(shown, bare, 270, 480, .2, .2, .8, .3), 8)

    def test_a_blurred_background_comes_from_the_picture(self):
        project = self._vertical()
        project["layout"]["background"] = "blur"
        result = self.engine.render(project, self.assets.__getitem__, self.root / "tall-renders")
        rows = [self._frame(result, 1.5)[y * 270 * 3:(y + 1) * 270 * 3] for y in (20, 450)]
        self.assertTrue(all(120 < sum(row) / len(row) < 250 for row in rows))  # the white picture, dimmed

    def test_bad_layouts_are_refused(self):
        for layout in ({"picture": None}, {"picture": {"width": 4000, "height": 100}}, {"picture": {"width": 270, "height": 152, "y": 400}},
                       {"picture": {"width": 270, "height": 152}, "background": "red"},
                       {"picture": {"width": 270, "height": 152}, "headline": {"text": "가", "bottom": 9000, "size": 30}}):
            project = self._vertical()
            project["layout"] = layout
            with self.subTest(layout=layout), self.assertRaises(ValueError):
                self.engine.render(project, self.assets.__getitem__, self.root / "tall-renders")

    def test_hook_words_and_a_speakers_name_are_written(self):
        scene = {**self._white_scene(3, texts=[{"kind": "hook", "start": .1, "end": 1.9, "text": "점프가 한\n번뿐이라고요?"}]),
                 "captions": [{"start": .2, "end": 2.8, "text": "만들게요 {\\b1}", "speaker": "Claude{\\an8}", "accent": "#8CF2D9"}]}
        result = self._fx_render([scene], captionBold=True, headlineFont="Pretendard Black", fontFamily="Pretendard")
        ass = (Path(result["path"]).parent / "captions.ass").read_text(encoding="utf-8-sig")
        self.assertRegex(ass, r"\nStyle: caption,Pretendard,22(\.0)?,[^\n]*,-1,0,0,0,")           # bold
        self.assertRegex(ass, r"\nStyle: fxHook,Pretendard Black,")
        self.assertRegex(ass, r"\nDialogue: 1,0:00:00\.10,0:00:01\.90,fxHook,[^\n]*점프가 한\\N번뿐이라고요\?\n")
        # The name in its colour, then the words; neither can carry libass code.
        self.assertIn("{\\c&HD9F28C&}Claude｛＼an8｝{\\c&Hffffff&}  만들게요 ｛＼b1｝\n", ass)
        self.assertNotRegex(ass, r"\nStyle: fxTitle,")

    def test_loudness_brings_a_quiet_voice_up_to_the_target(self):
        quiet = self.root / "synthetic-quiet.wav"
        if not quiet.is_file():
            subprocess.run([str(FFMPEG), "-v", "error", "-n", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                            "-af", "volume=0.4", str(quiet)], check=True, capture_output=True)
        assets = {**self.assets, "quiet": quiet}
        project = {"id": "loud", "style": {"outputWidth": 320, "outputHeight": 180},
                   "scenes": [{"videoAssetId": "white", "videoIn": 0, "videoOut": 3, "voiceAssetId": "quiet", "captions": []}]}
        plain = self.engine.render(project, assets.__getitem__, self.root / "loud-renders")
        result = self.engine.render({**project, "loudness": {"target": -14}}, assets.__getitem__, self.root / "loud-renders")
        self.assertNotIn("loudness", plain)
        self.assertEqual(result["loudness"]["target"], -14)
        self.assertLess(result["loudness"]["measured"], -22)
        self.assertAlmostEqual(result["loudness"]["gain"], -14 - result["loudness"]["measured"], delta=.02)
        self.assertGreater(self._rms(result, 1, 2), self._rms(plain, 1, 2) * 2.5)
        self.assertAlmostEqual(self.engine._loudness(Path(result["path"]), self.root), -14, delta=1.5)
        with self.assertRaises(ValueError):
            self.engine.render({**project, "loudness": {"target": 3}}, assets.__getitem__, self.root / "loud-renders")


TODAYS_FILTERS = [
    ["[0:v:0]setpts=PTS-STARTPTS,scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2,"
     "setsar=1,fps=30,trim=duration=1.5[v];[0:a:1]asetpts=PTS-STARTPTS,aresample=48000,"
     "aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.3,apad,atrim=duration=1.5[orig];[1:a:0]asetpts=PTS-STARTPTS,"
     "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=1.0,apad,atrim=duration=1.5,asplit=2[voice][duck];"
     "[orig][voice]amix=inputs=2:normalize=0:duration=longest[mix]"],
    ["[0:v:0]setpts=PTS-STARTPTS,scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2,"
     "setsar=1,fps=30,trim=duration=0.5[v];anullsrc=r=48000:cl=stereo,atrim=duration=0.5[orig];"
     "anullsrc=r=48000:cl=stereo,atrim=duration=0.5,asplit=2[voice][duck];[orig][voice]amix=inputs=2:normalize=0:duration=longest[mix]"],
    ["[1:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.16,atrim=duration=2.0,afade=t=in:d=1,"
     "afade=t=out:st=1.0:d=1[bg];[bg][0:a:1]sidechaincompress=threshold=0.015:ratio=6:attack=15:release=300[ducked];"
     "[0:a:0][ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=0[a]",
     "subtitles=captions.ass:fontsdir=fonts"],
]
TODAYS_ASS = (
    "[Script Info]\nScriptType: v4.00+\nPlayResX: 320\nPlayResY: 180\nWrapStyle: 0\n[V4+ Styles]\n"
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
    "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
    "Style: caption,Malgun Gothic,22.0,&H00ffffff,&H00ffffff,&H00110C08,&H98110C08,0,0,0,0,100,100,0,0,1,3.0,0,2,11,11,11,1\n"
    "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    "Dialogue: 0,0:00:00.00,0:00:01.30,caption,,0,0,0,,합성 테스트 ｛＼pos(0,0)｝\\N둘째 줄\n"
    "Dialogue: 0,0:00:01.50,0:00:02.00,caption,,0,0,0,,이미지\n"
)


if __name__ == "__main__":
    unittest.main()
