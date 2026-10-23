"""Reproducible synthetic local media smoke; never records or uploads anything."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import uuid

from studio.media import MediaEngine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--transcribe", action="store_true", help="Check actual local ASR on a synthetic tone; no human speech is claimed")
    parser.add_argument("--image", type=Path, help="Optional existing generated image to add as an image scene")
    parser.add_argument("--cpu", action="store_true", help="Exercise software H.264 encoding")
    args = parser.parse_args()
    engine = MediaEngine(config_path=args.config)
    if args.cpu:
        engine._encoder = "libx264"
    root = Path(__file__).resolve().parent / ".runtime/media-smoke" / uuid.uuid4().hex
    root.mkdir(parents=True)
    assets = {"video": root / "synthetic-test-pattern.mp4", "voice": root / "synthetic-voice-tone.wav",
              "bgm": root / "synthetic-bgm-tone.wav", "image": args.image or root / "synthetic-blue-image.bmp"}
    def generate(args):
        subprocess.run([engine.ffmpeg, "-v", "error", "-n", *map(str, args)], check=True, capture_output=True)
    generate(["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=3",
              "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=3",
              "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", assets["video"]])
    for key, frequency, duration in [("voice", 440, 1.5), ("bgm", 110, 5)]:
        generate(["-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=48000:duration={duration}", assets[key]])
    if not args.image:
        generate(["-f", "lavfi", "-i", "color=c=blue:s=640x360", "-frames:v", "1", assets["image"]])
    hashes = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in assets.items()}
    project = {"id": "synthetic-media-smoke", "title": "Synthetic pipeline smoke; no human speech or recording",
               "style": {"outputWidth": 640, "outputHeight": 360, "fontSize": 30}, "bgmAssetId": "bgm",
               "scenes": [{"id": "video", "videoAssetId": "video", "videoIn": .5, "duration": 2,
                           "voiceAssetId": "voice", "captions": [{"start": 0, "end": 1.9, "text": "합성 테스트 · 실제 촬영 아님"}]},
                          {"id": "image", "imageAssetId": "image", "duration": .8,
                           "captions": [{"start": 0, "end": .8, "text": "이미지 장면 · 한글 자막"}]}]}
    with (root / "project.json").open("x", encoding="utf-8") as handle:
        json.dump(project, handle, ensure_ascii=False, indent=2)
    result = engine.render(project, assets.__getitem__, root / "exports",
                           progress=lambda fraction, message: print(f"{fraction:.0%} {message}", flush=True))
    after = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in assets.items()}
    if after != hashes:
        raise RuntimeError("Smoke input preservation failed")
    evidence = {"synthetic": True, "humanRecorded": False, "voiceIsTone": True, "audioUploaded": False,
                "inputHashes": hashes, "inputHashesPreserved": True, "render": result}
    for name, at in [("video-caption-frame.png", .5), ("image-caption-frame.png", 2.3)]:
        frame = root / name
        generate(["-ss", at, "-i", result["path"], "-frames:v", "1", frame])
        evidence.setdefault("frames", []).append(str(frame))
    if args.transcribe:
        evidence["transcription"] = engine.transcribe(assets["voice"], root / "transcripts",
                                                       progress=lambda f, m: print(f"ASR {f:.0%} {m}", flush=True))
    with (root / "smoke.json").open("x", encoding="utf-8") as handle:
        json.dump(evidence, handle, ensure_ascii=False, indent=2)
    print(json.dumps({"path": result["path"], "duration": result["duration"], "encoder": result["encoder"],
                      "validation": result["validation"], "evidence": str(root / "smoke.json")}))


if __name__ == "__main__":
    main()
