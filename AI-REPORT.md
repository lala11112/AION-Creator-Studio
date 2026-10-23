# AI implementation evidence

2026-10-13. Owned files: `studio/ai.py`, `tests/test_ai.py`, this report. Smoke outputs are ignored runtime artifacts, not source media.

## Delivered interface

`AIService(config, data_root)` implements `status`, `plan_scene`, `generate_image`, and `suggest_highlights` from CONTRACT.md. Codex uses the official app-server JSON-RPC stdio transport, normal `account/read`, and `modelProvider/capabilities/read`. Installed Windows app package discovery prefers the compatible bundled native binary over an older PATH CLI. No authentication files or tokens are read, extracted, copied, or printed by this service. No global config, models, MCP registrations, or persistent permission grants are changed. No new login was performed.

Confirmed native binary: `C:\Program Files\WindowsApps\OpenAI.Codex_26.1007.2314.0_x64__2p2nqsd0c76g0\app\resources\codex.exe`, version `0.162.0-alpha.17.2`. Normal own-account availability and image capability both reported true. The old PATH CLI 0.146 is not used when this package is discoverable. Existing configured model is used unless a model override is explicitly supplied per run.

Operations expose progress, accept cancellation events, enforce timeouts, terminate and reap their owned app-server process, and validate structured results. Plans preserve the supplied script. Highlight timestamps must remain within the supplied transcript. Native image generation must emit a completed `imageGeneration` event; otherwise it fails without saving a placeholder. Authoritative native `savedPath`/image bytes take precedence. A fallback accepts only the exact final saved path inside the unique job directory, excluding original references; arbitrary directory image selection is forbidden. Outputs have unique filenames and originals are preserved.

PNG validation checks IHDR, chunk CRCs, bounded decompression, exact pixel-row sizes/filter bytes and, where installed, Pillow verification/full decoding. **Pillow==12.3.0** is the tested optional decoder version and recommended packaging pin (`python -m pip install Pillow==12.3.0` in the app environment). It is already installed on this PC. JPEG/WebP and indexed/interlaced PNG validation require Pillow; missing dependency fails clearly. The stdlib PNG path supports ordinary noninterlaced grayscale/RGB/RGBA native PNG output without Pillow. Explicit dependency-absence tests confirm valid RGB PNG acceptance and reject unsupported indexed PNG. A missing-pixel-row regression bypasses Pillow and still rejects the compressed/CRC-valid malformed raster.

API mode is explicit, never a fallback. The implemented OpenAI adapter supports structured scene/highlight responses, image generation, and reference edits. It restricts the base to `https://api.openai.com/v1`, rejects redirects before forwarding the key, and keeps keys in memory. **No real paid API call was made.** API transport tests use fake in-memory responses. Cancelling a submitted API request returns promptly, but an already submitted remote request may still be billed; the error message states this limitation.

## Actual Codex smoke evidence

The native account smoke used only an original generic desk image and a user-approved generic Korean script. No personal source-media files were sent.

| Evidence | Runtime artifact |
|---|---|
| Original desk frame; real native event completed | `.runtime/ai-smoke/original/d262135c0cdd41d6a8d26b94eb5b4353.png` |
| Separate reference edit; amber lamp/red notebook visibly added | `.runtime/ai-smoke/edited/76effdbdd53646a0876c7cbc383718cf.png` |
| Generation metadata | `.runtime/ai-smoke/original-result.json`, `.runtime/ai-smoke/edited-result.json` |
| Korean plan, with `sourcePreserved: true` | `.runtime/ai-smoke/planning-result.json` |
| Provider highlight invocation on **clearly synthetic test transcript** | `.runtime/ai-smoke/highlight-result.json` |

Both PNGs are 1672×941 and passed Pillow verification/full decoding and final service validation. Original: 1,899,784 bytes, SHA256 `3173e797aaa0ca0b780d70b45befce3e8b8647f7baf7869384882ec34365ae09`. Edit: 1,802,546 bytes, SHA256 `4651ebcff7e3e2dcf12ff9b6f3f18e4de1d81e95ddb6b8739861b53d81bc39d2`. The original hash was checked after editing and remains unchanged. Both images were visually inspected.

Scene source: `오늘은 새로 만든 회피 동작을 보여드릴게요. 먼저 실패한 시도를 보고, 바꾼 뒤의 차이를 비교해 보겠습니다.` Actual Codex plan describes a fixed-camera failed/successful dodge comparison and preserves that narration. Actual highlight provider result selected 4–16 seconds from the synthetic 0–16 second test transcript; this is invocation evidence, not transcription of actual media or editorial approval.

Smoke commands from this app directory: `python .runtime/ai-smoke/smoke.py`, then `python .runtime/ai-smoke/smoke.py edit`, and `python .runtime/ai-smoke/planning-smoke.py`. These were run outside the shell filesystem sandbox through normal approved execution because Codex needs its own session/temp state. No sandbox policies or global permissions were changed.

## Tests and integration notes

`python -m unittest discover -s tests -p test_ai.py -v`: **23 passed**. Tests were introduced before implementation or fixes and observed failing. Coverage includes official account metadata, bundled discovery, script preservation, final-answer JSON parsing despite commentary, actual process cancellation/reaping and timeout, unique edit outputs, native receipt precedence, bad-checksum/missing-row PNG, decoder absence, unreadable JPEG/WebP, missing-image refusal, usage-limit reporting, highlight bounds, and fake API structured/image requests with redirect protection.

Shared suite in the restricted shell: 69 tests, 3 loopback server test errors with `WinError 10013` (local socket access blocked by the execution sandbox). The same shared suite with approved normal loopback execution subsequently passed 70 tests. Final fresh `python -m unittest discover -s tests` run after the last image-validation fix: **74 tests passed in 12.433 seconds**, exit 0. Final original/edit service validation and SHA256 preservation checks also passed.

No AI-specific blocker remains on this PC. Normal desktop launch must have its ordinary user-account access to Codex session state; running the native account backend inside a shell filesystem sandbox that denies Codex's own profile writes reports unavailable. A machine without native image capability fails explicitly; it never substitutes a fake image or silently uses a paid API.
