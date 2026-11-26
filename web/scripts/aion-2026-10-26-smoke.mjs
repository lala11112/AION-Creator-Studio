// QA for the 2026-10-26 flows: scene drafts, scene delete/include, render pre-check, new-video template,
// channel setup wizard. Runs only against QA data folders (never .runtime/demo-data).
// Prerequisites: .runtime/qa-20261026-ai must already hold a channel profile and a scene draft produced by a
// real AI run (the wizard's AI analysis job is mocked here, and the saved profile is read from that folder);
// AION_QA_PLANS must point at a folder with the three fake planning files. .runtime/qa-20261026-empty is created here.
import { chromium, expect } from '@playwright/test';
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, openSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const app = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const root = resolve(app, '..');
const aiData = resolve(app, '.runtime', 'qa-20261026-ai');
const emptyData = resolve(app, '.runtime', 'qa-20261026-empty');
const fakePlans = process.env.AION_QA_PLANS || resolve(process.env.TEMP || '', 'aion-qa-plans');
const run = resolve(app, '.runtime', `aion-2026-10-26-ui-${Date.now()}`);
mkdirSync(run, { recursive: true });
mkdirSync(emptyData, { recursive: true });

const evidence = { checks: [], screenshots: [], failures: [] };
const shot = async (page, name) => {
  const path = resolve(root, 'captures', `AION-2026-10-26-${name}.png`);
  await page.screenshot({ path, fullPage: false });
  evidence.screenshots.push(path);
};
const check = (name) => { evidence.checks.push(name); console.log('PASS ' + name); };
const fail = (name, error) => { evidence.failures.push({ name, error: String(error.message || error).slice(0, 400) }); console.log('FAIL ' + name); };

async function startServer(dataDir, label) {
  const sessionFile = resolve(run, `session-${label}.json`);
  const log = openSync(resolve(run, `server-${label}.log`), 'w');
  const child = spawn(resolve(app, '.venv/Scripts/python.exe'), [resolve(app, 'launch.py'), '--no-browser', '--data-dir', dataDir, '--session-file', sessionFile], { cwd: app, windowsHide: true, stdio: ['ignore', log, log] });
  const deadline = Date.now() + 30000;
  while (!existsSync(sessionFile)) {
    if (Date.now() > deadline || child.exitCode !== null) throw Error('QA server did not start');
    await new Promise((r) => setTimeout(r, 150));
  }
  return { child, session: JSON.parse(readFileSync(sessionFile, 'utf8')) };
}

async function openApp(browser, session) {
  const context = await browser.newContext({ baseURL: new URL(session.url).origin, viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage();
  page.on('pageerror', (e) => evidence.failures.push({ name: 'pageerror', error: e.message }));
  await page.goto(session.url);
  await expect(page.locator('.aion-shell')).toBeVisible({ timeout: 20000 });
  return { context, page };
}

const nav = (page, label) => page.locator('button.nav', { hasText: label }).click();
const servers = [];
let browser;
try {
  browser = await chromium.launch({ headless: true });

  // ---- Folder A: QA data with projects, a channel profile and a scene draft (from the real AI check) ----
  const a = await startServer(aiData, 'ai');
  servers.push(a.child);
  const ui = await openApp(browser, a.session);
  const page = ui.page;
  try {
    // The first option is the disabled placeholder; project rows follow it.
    await expect(page.locator('select[aria-label="프로젝트 선택"] option').nth(1)).toHaveText(/·\s*\d+월\s*\d+일/, { timeout: 10000 });
    check('A5 project list shows the last-edited date');

    // Open the project that carries the real AI scene draft (the list is ordered by last edit).
    const draftValue = await page.locator('select[aria-label="프로젝트 선택"] option', { hasText: '장면 분할' }).first().getAttribute('value');
    await page.locator('select[aria-label="프로젝트 선택"]').selectOption(draftValue);
    await expect(page.getByLabel('프로젝트 제목')).toHaveValue(/장면 분할/);

    await nav(page, '장면 콘티');
    await expect(page.getByRole('button', { name: '기획 문서로 장면 만들기' })).toBeVisible();
    await expect(page.locator('.scene-draft')).toBeVisible();
    await expect(page.getByText('추가됨').first()).toBeVisible();
    await shot(page, 'A1-scene-draft');
    check('A1 scene draft list shows generated items and marks added ones');

    // A2: delete a scene (confirmation step) when more than one remains, then the render pre-check.
    if ((await page.locator('.scene-strip button.scene-card').count()) > 1) {
      await page.locator('.scene-strip button.scene-card').nth(1).click();
      await page.getByRole('button', { name: '장면 삭제', exact: true }).click();
      await expect(page.getByText('프로젝트에서만 제거합니다')).toBeVisible();
      await page.getByRole('button', { name: '장면 삭제 확인' }).click();
    }
    await expect(page.locator('.scene-strip button.scene-card')).toHaveCount(1);
    await expect(page.getByText('마지막 장면은 삭제할 수 없어요')).toBeVisible();
    check('A2 scene delete requires confirmation and the last scene cannot be deleted');

    await nav(page, '편집 · 내보내기');
    await expect(page.getByRole('alert').filter({ hasText: '촬영 영상이나 콘티 이미지가 없어요' })).toBeVisible();
    await expect(page.getByRole('button', { name: '컷·자막 적용해 MP4 만들기' })).toBeDisabled();
    await shot(page, 'A2-render-precheck');
    check('A2 render is blocked with a Korean scene-specific message');
    await page.getByRole('button', { name: '해당 장면으로 이동' }).click();
    await expect(page.getByRole('button', { name: '장면 삭제', exact: true })).toBeVisible();
    check('A2 blocker link opens the scene');

    // A8: unsaved edit locks project switching with an explanation.
    await page.getByLabel('프로젝트 제목').fill('QA 장면 분할 수정');
    await expect(page.getByText('저장하면 다른 프로젝트를 열 수 있어요')).toBeVisible();
    await shot(page, 'A8-save-first-hint');
    check('A8 project switch hint appears while unsaved');
    await page.getByRole('button', { name: '저장', exact: true }).click();
    await expect(page.getByText('저장했어요.')).toBeVisible();

    // A4 + template: new video opens the planning chat and starts from the channel structure.
    await page.getByRole('button', { name: '＋ 새 영상' }).click();
    await expect(page.getByRole('heading', { name: '대화로 시작하는 기획' })).toBeVisible();
    await expect(page.getByLabel('채널 프로필 포함')).toBeChecked();
    await shot(page, 'A4-new-video-planning');
    check('A4 new video opens the planning chat with the channel-profile toggle on');
    await expect(page.locator('header input[aria-label="프로젝트 제목"]')).toHaveValue(/나의 새 영상 · \d+월 \d+일/);
    await nav(page, '장면 콘티');
    await expect(page.locator('.scene-strip strong', { hasText: '문제 제시' })).toBeVisible();
    await expect(page.locator('.scene-strip strong', { hasText: '개발 기록' })).toBeVisible();
    check('A4/B template: new video starts with the channel structure scenes');

    // B: settings show the active channel and the template switch.
    await page.getByRole('button', { name: '설정', exact: true }).click();
    await expect(page.getByText('현재 채널:')).toBeVisible();
    await expect(page.getByRole('checkbox', { name: '새 영상에 채널 구조 템플릿 사용' })).toBeChecked();
    await shot(page, 'B1-settings-channel');
    check('B1 settings show the active channel and template switch');
    await page.getByRole('button', { name: '설정 닫기' }).click();

    // B1-B4 wizard: real folder scan (no AI), then a mocked analysis job pointing at the real saved profile.
    const profileDir = resolve(aiData, 'channel-profiles');
    const profileId = readdirSync(profileDir).find((f) => f.endsWith('.json')).replace(/\.json$/, '');
    await page.getByRole('button', { name: '설정', exact: true }).click();
    await page.getByRole('button', { name: '기획 폴더 불러오기' }).click();
    await page.getByLabel('기획 폴더 경로').fill(fakePlans);
    await page.getByRole('button', { name: '폴더 확인' }).click();
    await expect(page.getByRole('checkbox', { name: '채널-기획.md 분석' })).toBeChecked();
    await expect(page.getByText(/예상 AI 요청/)).toBeVisible();
    await shot(page, 'B2-scan');
    check('B2 folder scan lists selectable files with estimated AI requests');

    await page.route('**/api/channel-setup/analyze', (route) => route.fulfill({ json: { job: { id: 'mock-analysis', kind: 'channel-setup', status: 'queued', progress: 0, message: '기다리는 중' } } }));
    await page.route('**/api/jobs/mock-analysis', (route) => route.fulfill({ json: { id: 'mock-analysis', kind: 'channel-setup', status: 'succeeded', progress: 1, message: '완료', result: { profileId } } }));
    await page.getByRole('button', { name: '이 파일로 AI 분석 시작' }).click();
    await expect(page.getByRole('heading', { name: '내 채널 기획 불러오기' })).toBeVisible();
    await expect(page.getByText('문서 근거 · 채널-기획.md').first()).toBeVisible({ timeout: 15000 });
    await shot(page, 'B3-review');
    check('B3 review step shows document-backed rules with file names');

    await page.getByRole('button', { name: '이 기획으로 앱 세팅' }).click();
    await expect(page.getByRole('button', { name: '이 설정으로 새 영상 만들기' })).toBeVisible({ timeout: 15000 });
    await shot(page, 'B4-applied');
    check('B4 apply stores the preset and offers a new video');
    await page.getByRole('button', { name: '닫기' }).last().click();
    await ui.context.close();
  } catch (error) {
    fail('folder A flows', error);
    await page.screenshot({ path: resolve(run, 'failure-A.png') }).catch(() => {});
    await ui.context.close();
  }

  // ---- Folder B: empty QA data folder, welcome screen and wizard entry ----
  const b = await startServer(emptyData, 'empty');
  servers.push(b.child);
  const ui2 = await openApp(browser, b.session);
  try {
    await expect(ui2.page.getByRole('button', { name: '기획 폴더로 시작' })).toBeVisible();
    await shot(ui2.page, 'B0-welcome');
    await ui2.page.getByRole('button', { name: '기획 폴더로 시작' }).click();
    await expect(ui2.page.getByRole('heading', { name: '내 채널 기획 불러오기' })).toBeVisible();
    check('B1 welcome screen offers the channel setup entry');
  } catch (error) {
    fail('folder B flows', error);
  } finally {
    await ui2.context.close();
  }
} catch (error) {
  fail('suite', error);
} finally {
  if (browser) await browser.close();
  for (const child of servers) {
    if (child.exitCode === null) child.kill();
  }
  const out = resolve(run, 'evidence.json');
  writeFileSync(out, JSON.stringify(evidence, null, 2), 'utf8');
  console.log('EVIDENCE ' + out);
  console.log(`checks ${evidence.checks.length} · failures ${evidence.failures.length}`);
  process.exitCode = evidence.failures.length ? 1 : 0;
}
