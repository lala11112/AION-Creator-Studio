# Local media engine delivery

Implemented `studio/media.py`, isolated `studio/media_transcribe_worker.py`, `tests/test_media.py`, and reproducible `media_smoke.py`. No shared commit, upload, API call, recording, or OBS action was performed.

## Behavior

- Contract methods: `MediaEngine(ffmpeg=None, ffprobe=None, config_path=None)`, `probe`, `render`, and `transcribe`.
- Unique immutable export directories, H.264 video/AAC stereo audio, full video/audio decode with FFmpeg `-xerror`, duration/codec checks, source SHA-256 comparison, JSON render metadata. Original assets are only read.
- Included video trims (`videoIn`/`videoOut`) and generated/imported still images; scenes concatenate in order at 30 fps. Default canvas 1920×1080; optional style `outputWidth`/`outputHeight` allows smaller local renders. Images and videos preserve aspect ratio with padding.
- Scene-local ASS captions become timeline offsets. Korean Malgun Gothic, color/font/size/stroke and bottom/center/middle/top placement work. User text cannot insert ASS override commands.
- Original audio, optional narration, adjustable volumes, looping BGM, voice-only sidechain ducking, BGM fades, output limiter. Optional scene `audioStream`/`voiceAudioStream` and project `bgmAudioStream` select audio ordinals. `probe().audioStreams` includes both FFmpeg index and ordinal.
- Actual NVENC capability is checked once by encoding a 256×256 frame (NVENC refuses frames under about 145×49, so the earlier 64×64 check always failed). The episode render and preview, its cuts, drawn cards and Shorts use `h264_nvenc` (preset p2, `-rc vbr -cq` matched to each libx264 CRF by VMAF and PSNR) when it works; unavailable NVENC, or an NVENC encode that fails, makes the same piece again with CPU `libx264`. No GPU requirement for rendering. Python game filming and window recording stay on `libx264`.
- Cancellation kills FFmpeg/ASR subprocesses, does not publish a final export, and progress reports scene encoding, mix, validation and ASR segment progress. Timing, empty timelines, missing tracks, empty BGM, excessive durations and narration that exceeds scene length are rejected.
- Transcription extracts the selected track, invokes installed faster-whisper using only the configured local model (`local_files_only=True`, offline environment), and returns actual draft segments. The worker tries CUDA then CPU for `asrDevice=auto`. Missing model or dependency produces a setup error; no fabricated transcript.

## Commands and verification

From `tools/creator-studio`:

```powershell
python -B -m unittest discover -s tests -p test_media.py
python -B media_smoke.py --config C:\Users\a0102\AppData\Local\Haijak\MediaTools\toolchain.json --transcribe --cpu
python -B media_smoke.py --config C:\Users\a0102\AppData\Local\Haijak\MediaTools\toolchain.json --transcribe
python -B -m unittest discover -s tests
```

Media tests: **15 passed**. Tests use real synthetic FFmpeg media and verify complete decode, input preservation, unique exports, image/video scenes, caption timing and injection escaping, rejected timing/tracks, cancellation, explicit missing-model error, preservation of narration, audible selected track using spectral analysis, visible caption pixels, center placement, real software render after simulated GPU capability absence, and BGM spectral recovery after narration.

Initial media tests were run before implementation and failed because `MediaEngine` was absent. Center-position regression was observed failing before the alias fix. The Windows sandbox-managed temp folder denied file rename; placing test fixtures under the writable app `.runtime` directory resolved it without changing production publication semantics.

The last shared suite ran **51 tests** while other agents were editing: media tests all passed, but `test_server` could not import the not-yet-created `studio.server`, and `test_ai.test_status_uses_normal_account_protocol` failed its image-capability assertion. Parent and AI agent were notified. A prior `test_youtube.test_server_retry_after_pauses_without_resending_early` failure was the YouTube agent's intentional red regression and was subsequently fixed by that agent. Root integration should rerun the full suite after all modules land.

## Actual smoke evidence

Latest smoke root: `.runtime/media-smoke/7d5770ef577e42ab8c2d53c4b39cde69/`.

- Final video: `exports/render-c0781692cb8243be86e6575588dcce78/video.mp4`.
- Metadata: `exports/render-c0781692cb8243be86e6575588dcce78/render.json`.
- Evidence: `smoke.json`; editable synthetic project: `project.json`.
- Reviewed frames: `video-caption-frame.png` (0.5 s), `image-caption-frame.png` (2.3 s). Korean subtitles are visibly legible in both scenes.
- Actual result: **2.8 seconds, H.264/AAC, 640×360, 30 fps, `libx264` automatic fallback, full decode passed, all source hashes unchanged**.
- Final SHA-256: `842bda981ae1dc8c84cb58d043970337c2cc7ecbc34516a6a7fa92f73fc937c6`.
- Faster-whisper **1.2.1, CUDA**, actual 1.5-second tone input: **zero segments**, as expected for a non-speech synthetic signal; local extraction and model inference completed. `audioUploaded=false`.
- The explicitly forced CPU smoke also succeeded under `.runtime/media-smoke/8f2a279f173649d28b7468fe000190d8/`.

Input SHA-256 values (latest smoke):

| Input | SHA-256 |
|---|---|
| Synthetic video | `ecd9b026f37eacf0e5e4239a9ab1c876ac00e125a9cfe8cce30a221705029cdc` |
| Synthetic voice tone | `8b56cbf1369aef11168f6f41f0d5e5a3a90bb2de990f33325590d7ef533316fe` |
| Synthetic BGM tone | `1f56243b021757fd5093176857d5078e880709abb9a000aa69080a4165e0fdd5` |
| Synthetic blue image | `4766dd6158b132883d7f18e214e090e5c900c31f79f3036bfed6f89e2dee4897` |

All fixtures are expressly synthetic: color/test-pattern visuals and sine tones. This is no evidence of human narration, human gameplay, or recording. Speech recognition quality requires a real user-supplied speech fixture; synthetic-tone ASR only verifies the real installed pipeline.

## Integration notes

Inject the real toolchain via `MediaEngine(config_path=...)` or `CREATOR_STUDIO_MEDIA_CONFIG`; sandbox `LOCALAPPDATA` differs from the actual installation. Existing config is read, never modified. Normal launches also discover the normal user's `LOCALAPPDATA/Haijak/MediaTools/toolchain.json`.

The AI image integration can run `python -B media_smoke.py --config <toolchain.json> --image <generated-image-path>`; the helper reads that existing image and checks its hash too. Media scope has no remaining blocker. End-to-end app integration and the actual AI image smoke belong to the parent.
