# Desktop implementation ledger
Plan: docs/superpowers/plans/2026-10-23-desktop.md
Base: 4d2c2b8a9d380cfe1e40c73bb7eeaebef8185325
Ruling: User explicitly requests implementation and chose Pretendard. Build the concrete local app; no redundant approval gate.
Ruling: Electron + frozen Python engine; existing source/exports/data preserved. This is a local PC build using installed subscription CLIs and media tools.
Pre-flight: chat context is text-only and bounded, fontFamily already exists in project style and ASS rendering. Settings are app-global; chat and draft application are project-scoped with document-version conflict checking.

Task 1 complete: tests/test_desktop_planning initially RED missing modules, then GREEN. Original 91 tests plus new tests passed. Actual Codex gpt-6-astra, Claude claude-opus-5-5 (explicit max request), Gemini gemini-4-argon-high (explicit high request, guard verified) returned real small planning responses. No tokens read/copied or fallback used.
Task 2 complete: native Electron UI verified by Playwright/CDP including real Pretendard glyphs, independent UI/caption font controls, real Codex chat, editable proposal, app restart recovery and explicit document application. Packaged exe also passed the same six paths before final review fixes.
Final review: independent Codex reviewer using gpt-6-astra/high found two P2 draft-loss bugs. The reviewer did not modify code or make AI calls. Claude separately reviewed architecture only, via the existing Opus5.5/max subscription bridge.
Final fixed: new project while scratch save pending — native regression RED then GREEN; creation disabled until save completes, plus handler guard.
Final fixed: reselect/switch/archive loses edited proposals — Python archive regression and three native regressions RED then GREEN; preserve editedDraft per proposal and keep originals, wait for pending persistence before switching/archiving.
Final runtime finding: Electron launch PID differs from the actual main PID in the Windows test launcher. Corrected crash test to use Electron process.pid. Added a stable Windows parent process handle watch and a kill-on-close job for sidecar descendants. Actual main crash cleanup verified in native dev build.
Final Ruling: reviewer's deferred runtime judgments are owned by the executor; actual packaged UI, real provider outputs, 30-second Pretendard render with full decode/input hash verification, and shutdown/crash checks are recorded under ../reports. They are not inferred from source review.
Ruling: local Windows executable uses this PC's existing subscription CLI bridges and installed FFmpeg. Cross-PC installation/signing/automatic CLI setup is not claimed; portability would require installer work.
Task 3 complete: final packaged executable passed all three draft regression cases and actual-main crash cleanup. Python 102/102 green. Existing native and packaged six-path checks included real Codex response, real Pretendard rendering and restart restoration; all three subscription bridges returned live responses. Real 30s render decoded fully and preserved inputs. Shortcut and launcher now target the exe; live production-data window opened successfully. Existing demo caption font was explicitly changed from its previous default to the user's chosen Pretendard after JSON backup, with original source assets retained.

## 2026-10-26 · 장면 초안 · 채널 기획 불러오기

Plan: 구현 지시서(Claude 확정 설계). 코드: `studio/channel_setup.py`, `studio/scene_split.py`, `web/src/ChannelSetupPanel.tsx`, `web/src/aionRules.ts`.
Ruling: 원본 폴더는 읽기만 합니다. AI 호출은 기존 Codex 로그인 경로(`AIService.structured`)만 사용합니다. 전역 `~/.codex/config.toml`의 모델은 바꾸지 않았습니다.
Ruling: 선택한 폴더 자체가 정션·심볼릭 링크이면 그 선택 한 번만 실제 위치로 풀어 씁니다(HaijakYoutube가 정션). 폴더 안의 링크·정션은 계속 따라가지 않습니다.
Task A (완료, 개발 실행으로 검증): 기획 문서 → 장면 초안(`scene-split` job, 덧붙이기·빈 기본 장면만 대체, 문서 변경 시 차단), 장면 삭제(확인 단계, 마지막 장면 보호), 출력 포함 토글, MP4 사전 검사(한국어 장면별 안내), 구도 제안 요청 전달(600자), 새 영상 → 기획 채팅, 마지막 프로젝트 기억, 날짜 제목·수정일 표시, 적용 값 표시, 트림 Enter·현재 위치 버튼, 저장 전 프로젝트 전환 안내.
Task B (완료, 개발 실행으로 검증; 패키지 미재빌드): 로컬 스캔(비밀·링크·크기·바이너리·오래된 문서 규칙, 열기 전 경로 판정), 분석 job(서버 재검증, map 12회·reduce 1회·150,000자 상한, 인용 검증), 버전 있는 채널 프로필, 검토·앱 세팅(스타일 프리셋·활성 채널·기획 채팅 요약 1,200자·새 영상 구조 템플릿).
Electron: `aion:choose-folder` IPC 추가(ownsSender 검사, openDirectory). 실행 파일에서는 아직 실행하지 않았습니다.
Verification: Python 132개(기존 102 + 신규 30) 통과, 프런트엔드 15개(기존 7 + 신규 8) 통과, `npm run build` 통과. 실제 Codex: 채널 분석 1회(가짜 기획 3개), 장면 초안 1회. UI: `web/scripts/aion-2026-10-26-smoke.mjs` 13개 검사 통과(QA 데이터 폴더만 사용).

2026-10-26 follow-up: 작은 기획 파일은 12,000자 조각 하나에 묶어 map 호출을 줄이고(파일 수가 아니라 글자 수에 비례), 인용은 항목이 가리키는 파일에서 검증합니다. 기본 선택은 60,000자와 map 12회 이하를 함께 지킵니다. 추천 가중치에 제작·production·guide·가이드·skill.md(가점), implementation·pipeline(감점)을 더했습니다. HaijakYoutube AI-free 재스캔: 추천 23개, 59,788자, map 6회 + reduce 1회.

## 2026-10-30 · AI 연결 · Codex 모델 · fal.ai 콘티 영상 · YouTube

Plan: docs/2026-10-30-HANDOFF.md (Claude 확정 인계). 결과와 미검증 항목: docs/2026-10-30-DELIVERY.md.
Ruling: Codex 모델은 `model/list`로 실시간 목록을 받고, 모든 Codex 요청에 모델을 명시합니다. 거부되면 자동 전환 없이 안내합니다. 전역 `~/.codex/config.toml`은 수정하지 않았습니다.
Ruling: fal.ai는 콘티 이미지 → 영상(image-to-video)만 지원합니다. 실제 호출은 사용자가 키를 넣고 금액을 확인한 뒤에만 합니다. 개발·검증 중 fal 실제 호출 0회.
Ruling: 요청 id와 URL은 폴링 전에 저장합니다. 제출이 불확실하면 `uncertain`으로 두고 자동 재제출하지 않습니다.
Ruling: 할인 단가(h3 계열)는 2026-10-31까지입니다. 가격은 해상도별로 계산하고 날짜로 전환합니다. 핸드오프 표의 0.01625·0.0325는 480P 할인가라서, 기본 768P 예상은 5초 기준 약 $0.13입니다.
Fix: YouTube DPAPI는 존재하지 않는 `codex yes/youtube_admin.py`를 읽고 있었습니다. 앱 안의 `studio/secret_store.py`(CryptProtectData, 사용자 범위)로 옮겼습니다.
Fix: 기존 Codex 테스트 픽스처의 `model/list` 응답에 `isDefault`를 넣었습니다(실제 응답 형식과 맞춤, 기대값 불변).
Changed: studio/fal.py(신규), studio/secret_store.py(신규), studio/ai.py, studio/subscriptions.py, studio/planning.py, studio/jobs.py, studio/youtube.py, studio/store.py, studio/server.py, desktop/main.cjs, desktop/preload.cjs, web/src/{AiConnections.tsx, VideoClipPanel.tsx, YouTubeReferencePanel.tsx, YouTubeUploadPanel.tsx, connectionRules.ts, connections.css, SettingsPanel.tsx, PlanningPanel.tsx, AionApp.tsx, types.ts}, verify_fal_video.py(미실행).
Tests: `app\.venv\Scripts\python.exe -B -m unittest discover -s tests` → 181 통과(140 + fal 20 + fal routes 3 + codex models 5 + youtube/planning/store 13). `npm test`(web) → 22 통과(16 + 6). `tsc --noEmit`, `npm run build` 통과.
Build: `app\build-desktop.ps1` 종료 코드 0(두 번). exe: `app/desktop/dist/AION Creator Studio-win32-x64/AION Creator Studio.exe`, backend: `resources/backend/AionBackend.exe`.
Smoke: 패키지 백엔드 + Playwright, QA 폴더 `app/.runtime/qa-20261030-smoke`·`qa-20261030-empty`. 17개 검사 통과. 캡처 `captures/AION-2026-10-30-01…09.png`, Electron 창 `captures/AION-2026-10-30-electron-window.png`.
Real calls: Codex 모델 목록 1회(무료) + 기획 메시지 1회(`gpt-6-luna` 명시, evidence 확인). fal 0회, YouTube 0회.
Open: fal 이미지 데이터 URI 수용 여부(실호출 필요), 연결 확인 응답 해석(401/404 미확인), Kling 단가(미확인), 결과 호스트 `storage.googleapis.com/falserverless` 허용 여부, QA Electron 창 종료 대화상자 대기(사용자 조작 필요).

## 2026-10-30 · 리뷰 수정 1·2단계 (fal 비용 안전 · 신뢰·보안)

Plan: `docs/2026-10-30-FIX-HANDOFF.md`. 결과와 미검증 항목: `docs/2026-10-30-DELIVERY.md` 9절. 리뷰 원문: `reviews/2026-10-30-REVIEW.md`.
Ruling: 앱 종료는 fal 생성에 취소를 보내지 않습니다. 기록은 `submitted/queued/running`으로 남기고 다음 실행에서 결과 가져오기로 회수합니다(`CancelSignal.closing`). 사용자가 누른 취소만 원격 취소를 보냅니다.
Ruling: fal 취소 응답은 공식 문서로 확인했습니다(2026-10-30). 200 `OK`만 `cancelled`입니다. 400 `ALREADY_COMPLETED`는 결과를 받고, 202 `CANCELLATION_REQUESTED`와 그 밖의 응답은 `uncertain`으로 두어 결과 가져오기가 가능합니다.
Ruling: 요청 키 재전송은 기존 기록을 돌려주며 새 과금을 만들지 않습니다. 같은 장면에 미확정(`preparing/uncertain` 포함) 요청이 있으면 새 요청을 거절합니다.
Ruling: 제출 도중 종료된 `preparing` 기록과 `uncertain` 기록은 fal 대시보드 확인 체크 후에만 지웁니다. 지운 기록의 금액은 `aiVideoLedger`에 남깁니다.
Ruling: Codex 텍스트 호출은 `read-only`, 셸·웹 검색·MCP 커넥터 끔(`text_only_command`). 이미지 생성만 `workspace-write`입니다. 읽기 범위는 미확인입니다.
Ruling: 연결 상태 판정은 `summarizeConnections` 한 곳에서만 합니다. 첫 부트스트랩 전에는 "미연결"을 쓰지 않습니다.
Fix: 401/403 응답 전에 요청 본문을 읽어 버립니다(`discard_body`). 원래 간헐 실패(C-15)는 이 환경에서 재현되지 않아 원인은 추정입니다.
Fix: YouTube 연결 해제가 `upload-*` 재개 체크포인트를 지우지 않습니다.
Changed: studio/jobs.py, studio/fal.py, studio/server.py, studio/ai.py, studio/subscriptions.py, studio/store.py, studio/youtube.py, desktop/main.cjs, web/src/{AionApp.tsx, VideoClipPanel.tsx, AiConnections.tsx, SettingsPanel.tsx, YouTubeUploadPanel.tsx, connectionRules.ts, videoRules.ts, dialogRules.ts, types.ts, connections.css, rawSource.d.ts}, 테스트 6개 Python 모듈과 3개 web 테스트 파일.
Tests: Python 202 통과(181 + 21). web 43 통과(22 + 21). `npx tsc -b`, `npm run build` 통과. C-15 대상 테스트 10회 연속 통과.
Packaging: AION 프로세스 4개 실행 중(PID 26748·34524·38812·9352). 패키지 재빌드와 패키지 스모크는 건너뛰었습니다. 개발 서버 스모크(QA 폴더 `app/.runtime/qa-20261030-fix`)로 대신했습니다.
Real calls: fal 0회, YouTube 0회, Codex 텍스트·생성 0회. Codex `model/list`(무료) 자동 조회만 있었습니다.
Open: fal 5xx·네트워크 취소 응답 의미, `check_key`의 200·404 의미, Codex 텍스트 호출 읽기 범위, 장면 삭제 후 기록의 화면 표시, 원화 환산(보류).
