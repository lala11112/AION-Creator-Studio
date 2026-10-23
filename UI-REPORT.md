# Creator Studio UI delivery

2026-10-13. Owned scope: `web/**` and this report. React 19.2.8, TypeScript 5.9.3, Vite 8.2.1. Dependency installation and package lock are isolated from the old editor. No commits, persistent development server, existing OAuth configuration changes, or real uploads were performed by this UI agent.

## Implemented

- Korean home with two entry routes (방송 하이라이트 / 대본·내레이션) and actual recently saved projects. Warm cream/ink, muted coral, editorial desktop layout. No demo projects, generated placeholder media, or fabricated success states.
- Scene cards, large actual media preview, complete script and speaker editing, filming description/prompt, status, add/reorder/archive/restore. Explicit revision-aware save and reopen. On conflict, retain local input and offer reload or text-only copy. Edits made while a save, asset upload, or background job runs are merged without replacing the local script.
- Real raw-byte file upload for video/audio/image/BGM; native video/audio controls; scene-local captions with timing/text edits and live overlay; trim, duration, track selection, volumes, caption style; named style save/apply. Track selection is applied to rendering and transcription. Browser media controls preview the default audio track, with a visible note explaining this limitation. Narration longer than its scene gets a clear length warning.
- Personal cut/composition/caption/reference notes and reusable selected reference images. Presets retain the notes and image list; a new name saves a duplicate. Uploading or removing a selected reference is explicit. The UI explains that generation transmits those selected images to AI.
- Unsupported video formats have real proxy preparation jobs, a pending state, errors/retry, and native media reload after completion. Retry changes the media source/key so browser playback actually retries.
- AI scene planning, initial/revised storyboard generation, previous storyboard retention and selection, honest provider status. Codex/API selection, optional executable/model, password API-key input and execution-only key storage explanation. No automatic provider fallback.
- Highlight source upload/selection, audio-track choice, real transcription text, AI candidate intervals and reasons, candidate preview, editable start/end, scene adoption.
- Real job polling with cleanup, progress, errors, cancellation; MP4 render/export selection, play/download. Progress and cancellation also appear inside the export dialog.
- YouTube actual connection status and inventory refresh, video statistics, explicit OAuth connection action, app-scoped disconnect. Metadata includes private default and required explicit children/synthetic choices. Prepare review shows channel and metadata before the separate final upload click; submitted requests lock that click. Completed upload receipts link to the returned real URL.
- Responsive desktop/tablet/phone layouts, labeled fields/buttons, native modal focus/Escape behavior, Ctrl/Cmd+S, dirty-navigation warning.

## Verification

- `npm test`: 5/5 Vitest state tests passed. Covers full-script/board retention on reorder; exact highlight source trim adoption; caption time boundaries; required upload disclosure choices/private default; merging a new AI board/prompt while preserving a locally edited script.
- `npm run build`: TypeScript and Vite production build passed. Output in `web/dist` (served by backend), 244.82 KB JavaScript and 29.10 KB CSS before compression.
- `npm run test:e2e`: 4/4 actual Chromium workflows passed in 14.8 seconds after final source formatting. Each run starts its own ephemeral-port Python server with isolated API/no-key settings and synthetic media, then stops only its owned server. Browser regression imports a previously verified AI image when available; a clean checkout falls back to a plainly synthetic FFmpeg image. No live AI/OAuth/upload calls occur.
- Browser checks cover full Korean script/speaker save-reopen; file uploads; alternate audio track; trims; caption overlay; BGM; style notes/reference upload/save/reapply; actual render/play/download; both desktop/390px routes; mocked candidate trim/adopt/archive/restore; revision conflict retention; session-only key hint; disconnected YouTube; actual MKV-to-H264 proxy; actual retry job after a deliberately simulated playback response failure; actual render cancellation.
- Final evidence directory: `.runtime/browser-qa-1791870071105`. Screenshots: `home-desktop.png`, `script-desktop.png`, `image-scene-desktop.png`, `export-desktop.png`, `script-mobile.png`, `highlight-desktop.png`, `highlight-mobile.png`, `revision-conflict.png`, `youtube-disconnected.png`, `render-cancelled.png`. Desktop and mobile screenshots were visually inspected; mobile document width is verified at 390px.
- `render-browser-evidence.json`: actual 1.8-second 1920×1080 MP4, 682,618 download bytes, full decode passed, source hashes preserved, Chromium playback time advances. Test input is synthetic video/tone audio plus an imported earlier AI image. This is not recorded human narration or live AI generation through the browser.
- `preview-browser-evidence.json`: original FFV1/PCM MKV retained, actual H.264 proxy ready, retry job succeeded, render cancelled. The initial failed playback HTTP response was deliberately simulated in the browser regression and is labeled in the evidence.
- Owned QA server PID 39612 confirmed stopped after final suite.
- Playwright is pinned exactly to 1.62.1 and Prettier to 3.6.2, isolated under this UI. Sources/config/tests are formatted; `web/README.md` documents reproducible browser verification and runtime evidence boundaries.

## Remaining verification boundaries

No browser-QA blockers remain. This agent did not invoke real AI generation, OAuth approval, or YouTube upload. Actual provider support and network outcomes are displayed from service responses; no test result is presented as real generation/upload completion. Native browser playback cannot select the chosen render audio track across all browsers; rendering/transcription honor the selected track. Runtime launch/session JSON contains ephemeral local authorization data and is not a sharing deliverable.
