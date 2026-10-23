"""Isolated, cancellable local ASR process. Never downloads models or uploads media."""
import importlib.metadata
import json
import os
from pathlib import Path
import sys


def main():
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise RuntimeError("Local transcription needs faster-whisper in the configured Python environment") from None
    audio, model_path, output, requested, progress_path = sys.argv[1:]
    devices = ["cuda", "cpu"] if requested == "auto" else [requested]
    last_error = None
    for device in devices:
        try:
            compute = "float16" if device == "cuda" else "int8"
            model = WhisperModel(model_path, device=device, compute_type=compute, local_files_only=True)
            stream, info = model.transcribe(audio, language="ko", beam_size=5, word_timestamps=True,
                                           vad_filter=True, condition_on_previous_text=False)
            segments = []
            for segment in stream:
                segments.append({"start": segment.start, "end": segment.end, "text": segment.text.strip(),
                                 "words": [{"start": word.start, "end": word.end, "word": word.word,
                                            "probability": word.probability} for word in segment.words or []]})
                Path(progress_path).write_text(f"out_time_us={round(segment.end * 1_000_000)}\n", encoding="utf-8")
            result = {"segments": segments, "engine": "faster-whisper",
                      "engineVersion": importlib.metadata.version("faster-whisper"), "device": device,
                      "duration": info.duration, "language": info.language,
                      "audioUploaded": False, "captionReviewStatus": "unreviewed-draft"}
            with Path(output).open("x", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False, indent=2)
            return
        except Exception as error:
            last_error = error
    raise RuntimeError(f"Local transcription failed: {last_error}")


if __name__ == "__main__":
    main()
