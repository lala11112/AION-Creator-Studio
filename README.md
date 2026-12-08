# 딸깍 PD · 게임 개발 영상 메이커

AI와 함께 게임 개발 영상을 기획하고 MP4로 만드는 Windows 데스크톱 앱입니다 (Electron 창 + 이 PC에서 도는 Python 엔진 + React 화면). 저장소와 실행 파일의 이름은 AION Creator Studio입니다.

## 한 편을 만들면 나오는 것

완성 단계의 **[MP4 만들기]** 한 번에 세 가지가 같이 나옵니다 (0.4.0부터).

- 가로 영상(1920×1080), 쇼츠용 세로 영상(1080×1920), 썸네일(1280×720)
- 큰 자막, 분위기에 맞춘 배경 음악, 완성된 장면을 먼저 보여 주는 첫 2초, 유튜브 소리 크기(−14 LUFS) 맞춤
- AI가 쓴 첫 화면 글자·썸네일 글자·제목 3개·설명·태그 (완성 화면의 ‘유튜브에 올릴 때’에서 고치고 복사합니다. 올리는 것은 직접 합니다)

설정의 ‘영상 다듬기’에서 하나씩 끌 수 있고, 모두 끄면 0.3.1과 같은 영상이 나옵니다. 배경 음악의 출처는 `assets/bgm/SOURCES.md`에 있습니다.

## 설치 (Windows 10·11, 64비트)

PowerShell을 열고 아래 한 줄을 붙여 넣습니다. Python·Node·Git은 필요 없습니다.

```powershell
$f = "$env:TEMP\install-ddalkkak-pd.ps1"; iwr -useb https://github.com/lala11112/AION-Creator-Studio/releases/latest/download/install.ps1 -OutFile $f; powershell -ExecutionPolicy Bypass -File $f
```

- 최신 [릴리스](https://github.com/lala11112/AION-Creator-Studio/releases/latest)의 앱을 `%LOCALAPPDATA%\Programs\AION Creator Studio`에 풀고, 바탕화면과 시작 메뉴에 **딸깍 PD** 바로가기를 만듭니다.
- 같은 줄을 다시 실행하면 최신 버전으로 바뀝니다. 프로젝트와 설정은 `%APPDATA%\AION Creator Studio`에 따로 있어서 그대로 남습니다.
- 직접 하려면 릴리스의 `AION-Creator-Studio-win-x64.zip`을 받아 풀고 폴더 안의 `AION Creator Studio.exe`를 엽니다. exe만 따로 꺼내면 열리지 않으니 폴더째 두세요.
- 지우려면 설치 폴더와 바로가기를 지웁니다. 만든 프로젝트까지 지우려면 `%APPDATA%\AION Creator Studio`도 지웁니다.
- 열 때 **편집 엔진을 시작하지 못했습니다**가 나오면 창에 적힌 이유와 파일을 보고, 백신이나 Windows 보안의 보호 기록에서 그 파일이 막혔는지 확인합니다. 0.3.0은 서명 없는 엔진 exe 때문에 일부 PC에서 `spawn UNKNOWN`으로 열리지 않았습니다. 0.3.1부터 엔진은 서명된 공식 Python으로 돕니다. 설치 줄을 다시 실행하면 바뀝니다.

### 함께 있어야 하는 것

빠진 것이 있으면 로비에 **[딸깍 준비하기]**가 나옵니다. 누르면 열리는 **준비물 챙기기**에서 버튼 하나로 설치합니다([설정] 안의 [준비물 챙기기]로도 열립니다). 설치는 각 프로그램을 만든 곳의 공식 설치 프로그램으로 하고(AI는 만든 곳의 설치 스크립트, 나머지는 winget), AI는 설치 뒤에 로그인 창을 열어 줍니다. 로그인은 그 창에서 직접 합니다. 직접 설치해도 됩니다.

- **FFmpeg** — 영상을 만들 때 씁니다. 직접 설치하려면 `winget install Gyan.FFmpeg`. 앱은 PATH, `C:\ffmpeg\bin`, winget이 설치한 자리에서 찾습니다.
- **AI 하나 이상** — Claude Code, Codex, Antigravity(Gemini) 가운데 이 PC에 설치되어 있고 로그인된 것을 씁니다. 앱은 계정 토큰을 복사하지 않고 설치된 공식 프로그램을 부릅니다. AI를 아직 고르지 않았으면 처음 연결된 AI를 앱이 골라 두고, 설정에서 바꿀 수 있습니다.
- **유니티 게임 시리즈일 때만** — Git, uv, OBS Studio. 같은 화면에서 설치합니다.

## 소스에서 빌드

Python 3.11 이상(python.org 설치판), Node.js 20.19 이상, Git, FFmpeg가 필요합니다. 지금 개발 브랜치는 `feat/ai-choice-python-manual`입니다. 앱에 넣는 엔진은 빌드한 PC의 Python과 이 저장소의 소스 그대로입니다(`tools/build_engine.py`). Microsoft Store의 Python은 폴더 구성이 달라 엔진으로 넣을 수 없습니다.

```powershell
git clone -b feat/ai-choice-python-manual https://github.com/lala11112/AION-Creator-Studio.git
cd AION-Creator-Studio
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-desktop-build.txt
cd web; npm ci; cd ..
cd desktop; npm ci; cd ..
powershell -ExecutionPolicy Bypass -File build-desktop.ps1
```

- 결과는 `desktop\dist\AION Creator Studio-win32-x64\AION Creator Studio.exe`입니다. 이렇게 만든 앱은 저장소 상위 폴더의 `.runtime\demo-data`에 데이터를 둡니다.
- 앱이 열려 있으면 마지막 단계가 실패합니다. 앱을 닫고 빌드하거나 `cd desktop; node package.cjs <다른 폴더>`로 다른 곳에 만듭니다.
- 다른 PC에 줄 앱은 `node package.cjs <폴더> --release`로 만듭니다. 만든 PC의 폴더 경로를 넣지 않아서 어느 PC에서나 `%APPDATA%\AION Creator Studio`를 씁니다. 릴리스에는 이 폴더를 묶은 zip과 `install.ps1`을 올립니다.
- 검사: `.venv\Scripts\python.exe -B -m unittest discover -s tests`, `cd web; npm test`, `cd desktop; npm test`.

---

# 이전 개발 기록 (AION Creator Studio · 멘토링 데모)

아래는 개발 도중에 쓴 기록입니다. 여기 나오는 상위 폴더의 문서와 실행 파일은 이 저장소에 들어 있지 않습니다.

> 제품 형태: **Windows 데스크톱 앱**입니다(Electron 셸 + 로컬 Python 엔진). 아래의 브라우저 실행은 개발용입니다. 2026-10-30 확장: AI 연결 설정, Codex 모델 선택, fal.ai 콘티 영상 생성, YouTube 업로드·성과/검색 참고 (`../docs/2026-10-30-DELIVERY.md`).

## Windows PC 앱 (현재)

상위 폴더 `AION Creator Studio.lnk` 또는 `Start-AION.cmd`로 실행합니다. `desktop/dist/AION Creator Studio-win32-x64/AION Creator Studio.exe`가 별도 앱 창과 Python 엔진을 관리합니다. 기본 데이터는 계속 상위 `.runtime/demo-data`입니다.

프리텐다드 기본, 화면·영상 자막 글꼴 별도 선택, 기존 Codex/Claude/Antigravity 구독 기획 채팅을 제공합니다. AI 초안은 직접 검토한 뒤 문서 새 버전으로 반영합니다. 연결 브리지는 이 PC의 기존 설치를 사용하며 계정 토큰을 복사하지 않습니다.

다시 빌드하려면 `build-desktop.ps1`: UI → Python 엔진 → Electron 패키지 순서입니다. 개발 의존성은 `requirements-desktop-build.txt`, `web/package-lock.json`, `desktop/package-lock.json`에 고정했습니다. 네이티브 UI 검사는 `web/scripts/desktop-smoke.mjs`(실제 Codex 사용량 소비), 초안 회귀 검사는 `desktop-draft-regressions.mjs`(AI 호출 없음), 강제 종료 검사는 `desktop-lifecycle.mjs`입니다. 모두 별도 QA 데이터 폴더를 사용합니다.

실행 파일/로그인/검증 범위의 상세 내용은 상위 `docs/2026-10-23-DESKTOP-DELIVERY.md`를 봅니다. 아래는 이전 브라우저 개발 실행 및 엔진 설명입니다.

2026-10-23 별도 개발본입니다. 상위 폴더의 `Start-AION.cmd`로 실행합니다. 기본 데이터는 상위 `.runtime/demo-data`이며 기존 HaijakCreatorStudio 데이터와 분리됩니다.

현재 UI: TXT/Markdown/붙여넣기 → 실제 AI 스타일 후보·원문 근거 → 확인 적용·재사용 → 장면 대본·실제 촬영본·트림·자막 → 실제 MP4 렌더·재생·저장. PDF 직접 입력은 아직 제공하지 않습니다.

`prepare_demo.py`는 기존 실제 개발 녹화를 새 데모 프로젝트에 복사하는 최초 1회 준비 스크립트입니다. 이미 준비된 데모를 덮어쓰지 않습니다. `verify_demo_ai.py`는 실제 Codex 요청을 사용하므로 일반 시작 때 자동 실행하지 않습니다.

검증: `.venv/Scripts/python.exe -B -m unittest discover -s tests`, `cd web && npm test && npm run build`. 이번 UI의 실제 브라우저 검증은 `node scripts/aion-smoke.mjs`입니다. 이 검증은 준비된 데모를 수정·복원하고 새 영상 파일을 만듭니다. 기존 `npm run test:e2e`는 보존된 구 UI 시험입니다.

이하 내용은 가져온 엔진의 기존 기능 설명입니다. 현재 AION의 세 화면에 노출되지 않은 YouTube·방송 하이라이트 등은 이번 데모의 검증 범위가 아닙니다.

## 기존 엔진 참고

내 대본·콘티·새 촬영 파일과 방송 하이라이트를 한 작업 공간에서 편집하는 로컬 앱입니다. 모든 원본은 앱 프로젝트에 복사하며, 출력은 새 MP4로 저장합니다.

## 실행

Windows에서 Python 3.11+, FFmpeg/ffprobe가 필요합니다. UI는 Node.js 20.19+ 또는 22.12+로 한 번 빌드합니다.

1. 처음 한 번 `setup.cmd`를 실행합니다. 앱 폴더의 `.venv`에 이미지 검증용 Pillow와 `web/node_modules`에 UI 의존성을 설치합니다. 다른 프로젝트나 전역 Python 패키지는 바꾸지 않습니다.
2. `start.cmd`를 실행합니다. 사용 가능한 `127.0.0.1` 포트를 골라 브라우저를 엽니다.
3. 실행 창을 닫거나 Ctrl+C를 누르면 이 앱의 작업을 정리합니다. 다른 앱이나 서버를 종료하지 않습니다.

기본 저장 위치는 `%LOCALAPPDATA%\HaijakCreatorStudio`입니다. 경로를 직접 고르려면 `python launch.py --data-dir D:\MyCreatorProjects`로 실행합니다. 실행 중인 앱은 하나의 데이터 폴더를 사용하세요.

기존 로컬 미디어 설정 `%LOCALAPPDATA%\Haijak\MediaTools\toolchain.json`을 자동으로 읽습니다. 다른 위치라면 `--media-config <path>` 또는 `CREATOR_STUDIO_MEDIA_CONFIG`로 지정합니다. CPU 인코딩을 지원하며, 자동자막은 로컬 faster-whisper와 다운로드된 모델이 있어야 동작합니다. 앱은 모델을 몰래 다운로드하지 않습니다.

## 제작 흐름

- **대본·내레이션:** 장면 카드를 만들고 대본을 입력합니다. 촬영 계획과 이미지 콘티를 생성·수정한 뒤, 새로 촬영한 영상과 녹음 음성을 장면에 연결합니다. 콘티 이전 버전은 남습니다. AI나 전사는 작성한 대본을 덮어쓰지 않습니다.
- **방송 하이라이트:** 로컬 영상을 연결하고 AI 후보를 찾습니다. 실제 로컬 전사 결과를 바탕으로 추천 구간과 이유를 받습니다. 후보를 미리 보고 채택한 장면의 앞뒤를 다듬습니다.
- **편집·출력:** 장면별 길이·자막 시간을 조정하고, 음성·원본·BGM 음량과 자막 스타일을 바꿉니다. MP4 만들기 후 완성본을 재생하고 다운로드합니다.
- **내 스타일:** 컷·구도·자막 설명과 예시 이미지를 저장합니다. 다른 이름으로 저장해 복사하거나 다른 프로젝트에 적용할 수 있습니다. 콘티 생성 버튼을 누르면 선택한 참고 이미지를 AI에 전달합니다.
- **재생 호환성:** MKV·AVI·HEVC 등 브라우저에서 바로 재생하기 어려운 입력은 로컬 H.264/AAC 미리보기를 따로 만듭니다. 원본은 그대로 보존하고 최종 편집은 원본을 사용합니다. 미리보기는 기본 오디오 트랙을 재생하며 최종 출력·전사는 사용자가 선택한 트랙을 사용합니다.
- **저장:** 저장 버튼 또는 Ctrl+S. 변경 충돌은 다시 불러오도록 안내합니다. 매 저장의 이전 사본은 프로젝트 `history`에 남으며, 손상된 현재 파일은 이전 정상 사본으로 복구합니다.

## AI와 계정

설정에서 Codex 또는 API를 명시적으로 고릅니다. Codex는 이 PC에 설치된 공식 CLI/app-server의 정상 계정을 사용합니다. 앱의 로그인이나 `codex login`을 먼저 완료하세요. 토큰 파일을 읽거나 복사하지 않습니다. 설치 경로를 못 찾으면 설정에서 `codex.exe`를 지정할 수 있습니다. 최신 앱 번들 CLI가 오래된 PATH CLI보다 우선됩니다.

API 모드는 사용자가 직접 키를 입력했을 때만 호출합니다. 요금은 해당 API 계정에 발생할 수 있습니다. 키는 현재 앱 프로세스 메모리에만 있고 종료하면 사라집니다. Codex 실패 시 유료 API로 자동 전환하지 않습니다. 지원 상태와 실제 생성 실패를 화면에서 확인할 수 있습니다.

## YouTube

Codex 로그인과 별도로 Google OAuth 데스크톱 앱의 클라이언트 JSON이 필요합니다. YouTube 연결 버튼을 눌렀을 때만 Google 동의를 시작합니다. 기본 권한은 조회와 업로드이며, 인증 정보는 앱 전용 경로에서 Windows DPAPI로 보호합니다. 기존 프로젝트의 인증 파일은 사용하거나 변경하지 않습니다.

업로드 전 실제 채널·파일·제목·설명·공개 범위·아동용·합성 콘텐츠를 확인해야 합니다. 기본 공개 범위는 비공개입니다. 중단 시 재개 가능한 세션을 저장하며, 결과가 불분명하면 먼저 서버 상태를 조회합니다. 업로드가 끝나는 순간 취소를 눌러도 이미 업로드된 영상이 자동 삭제되지는 않습니다. 완료 영수증이 우선입니다.

연결 해제는 이 앱에 저장된 인증·조회 캐시·업로드 상태를 지웁니다. YouTube 영상은 삭제하지 않습니다. 연결 해제 전에 불확실한 업로드 결과를 채널에서 확인하세요. 조회 캐시는 30일 이내 갱신하거나 제거합니다. 기간별 Analytics 기능은 포함하지 않습니다.

## 검증

`python -B -m unittest discover -s tests -v`와 `cd web && npm test && npm run build`로 검사합니다. 실제 FFmpeg를 사용하는 테스트는 로컬 설치가 필요합니다. HTTP 테스트는 임시 루프백 포트를 열고 완료 즉시 닫습니다.

`python launch.py --check --data-dir <test-folder>`는 설치·Codex·미디어의 현재 상태를 확인합니다. `media_smoke.py`는 명시적으로 합성한 테스트 영상·음성 톤·BGM을 사용해 출력과 원본 해시를 검증합니다. `--image <path>`로 실제 생성된 콘티를 통합할 수 있습니다.

완료·미검증·권한 대기 항목의 실제 증거는 `PROGRESS.md`, `AI-REPORT.md`, `MEDIA-REPORT.md`, `YOUTUBE-REPORT.md`, `UI-REPORT.md`를 확인하세요. 모의 YouTube 테스트는 실제 업로드 성공을 의미하지 않습니다.
