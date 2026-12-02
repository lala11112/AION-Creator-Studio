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
    from studio.media import MediaEngine
except ImportError:
    MediaEngine = None

FFMPEG = Path(shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe")
FFPROBE = Path(shutil.which("ffprobe") or r"C:\ffmpeg\bin\ffprobe.exe")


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


if __name__ == "__main__":
    unittest.main()
