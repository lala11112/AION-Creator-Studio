// Packaged smoke for 2026-10-30: runs the PACKAGED engine (which serves the packaged web build)
// against QA data folders only, and drives it with Playwright.
// Real AI calls allowed here: exactly one Codex model/list (free) and one short planning message.
// Never: fal.ai key save/check/generation, YouTube connect/analytics/search/upload, Claude or Antigravity calls.
import { chromium, expect } from '@playwright/test';
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, openSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const app = resolve(fileURLToPath(new URL('../..', import.meta.url)));
const root = resolve(app, '..');
// Since 0.3.1 the packaged engine is Python with the app's source beside it (tools/build_engine.py).
const engine = resolve(app, 'desktop', 'dist', 'AION Creator Studio-win32-x64', 'resources', 'backend');
const backendExe = resolve(engine, 'python', 'python.exe');
const emptyData = resolve(app, '.runtime', 'qa-20261030-empty');
const smokeData = resolve(app, '.runtime', 'qa-20261030-smoke');
const run = resolve(app, '.runtime', `aion-2026-10-30-smoke-${Date.now()}`);
mkdirSync(run, { recursive: true });

const evidence = { checks: [], screenshots: [], failures: [], realCodexCalls: Number(process.env.AION_SMOKE_PRIOR_CODEX_CALLS || 0), realFalCalls: 0, realYouTubeCalls: 0, note: 'model/list (free) counted in first run; planning call counted in phase B' };
const shot = async (page, name) => {
  const path = resolve(root, 'captures', `AION-2026-10-30-${name}.png`);
  await page.screenshot({ path, fullPage: false });
  evidence.screenshots.push(path);
};
const check = (name) => { evidence.checks.push(name); console.log('PASS ' + name); };
const fail = (name, error) => { evidence.failures.push({ name, error: String(error.message || error).slice(0, 400) }); console.log('FAIL ' + name + ' :: ' + String(error.message || error).slice(0, 300)); };

async function startBackend(dataDir, label) {
  const sessionFile = resolve(run, `session-${label}.json`);
  const log = openSync(resolve(run, `backend-${label}.log`), 'w');
  const child = spawn(backendExe, ['-s', '-B', resolve(engine, 'app', 'launch.py'), '--no-browser', '--data-dir', dataDir, '--session-file', sessionFile], { cwd: resolve(backendExe, '..'), windowsHide: true, stdio: ['ignore', log, log] });
  const deadline = Date.now() + 60000;
  while (!existsSync(sessionFile)) {
    if (Date.now() > deadline || child.exitCode !== null) throw Error('packaged backend did not start');
    await new Promise((r) => setTimeout(r, 200));
  }
  return { child, session: JSON.parse(readFileSync(sessionFile, 'utf8')), sessionFile };
}
async function stopBackend(instance, page) {
  // Normal app shutdown endpoint (our own QA backend only).
  try {
    const cookies = await page.context().cookies(instance.session.url);
    await fetch(new URL('/api/shutdown', instance.session.url), { method: 'POST', headers: {
      'Content-Type': 'application/json', Origin: new URL(instance.session.url).origin,
      Cookie: cookies.map((c) => `${c.name}=${c.value}`).join('; ') }, body: '{}' });
  } catch { /* the page may already be gone */ }
  for (let i = 0; i < 60 && instance.child.exitCode === null; i++) await new Promise((r) => setTimeout(r, 200));
}

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 960 }, colorScheme: 'dark' });
const page = await context.newPage();
page.setDefaultTimeout(20000);

// ---- Phase A: empty QA folder: welcome checklist, AI connection dialog, Codex model list ----
let instance = await startBackend(emptyData, 'empty');
try {
  await page.goto(instance.session.url);
  await expect(page.locator('.welcome-checklist')).toBeVisible();
  const rows = await page.locator('.checklist-row').count();
  rows === 4 ? check('welcome checklist has 4 connection rows') : fail('welcome checklist rows', new Error(String(rows)));
  const headerDot = await page.locator('button.ai-status-button').getAttribute('title');
  /영상 생성/.test(headerDot || '') && /YouTube/.test(headerDot || '') ? check('header AI status tooltip lists missing video and YouTube') : fail('header tooltip', new Error(headerDot));
  await shot(page, '01-welcome-checklist');

  await page.locator('.checklist-row', { hasText: '영상 생성' }).locator('button').click();
  await expect(page.locator('[role=dialog][aria-label="설정"]')).toBeVisible();
  await page.waitForTimeout(400);
  const focused = await page.locator('#card-fal.card-focus').count();
  focused === 1 ? check('checklist deep link opens AI tab and focuses fal.ai card') : fail('fal focus', new Error('no focus class'));
  const tabs = await page.locator('[role=tab]').allInnerTexts();
  JSON.stringify(tabs) === JSON.stringify(['AI 연결', '내 채널 기획', '화면 글꼴']) ? check('settings dialog tabs are AI 연결 / 내 채널 기획 / 화면 글꼴') : fail('tabs', new Error(JSON.stringify(tabs)));
  const falCard = page.locator('#card-fal');
  (await falCard.locator('input[aria-label="fal.ai 키"]').count()) === 1 && (await falCard.getByText('미연결').count()) >= 1
    ? check('fal.ai card shows unconnected state with key entry (no key entered)') : fail('fal card state', new Error('unexpected'));
  await shot(page, '02-ai-connections-fal-focus');

  await page.locator('[role=tab]', { hasText: '내 채널 기획' }).click();
  (await page.getByRole('button', { name: '기획 폴더 불러오기' }).count()) === 1 ? check('channel setup entry still available in its tab') : fail('channel tab', new Error('missing'));
  await page.locator('[role=tab]', { hasText: 'AI 연결' }).click();

  // Model list (free Codex call) was already made in the first run and is not repeated here.
  // The picker must show the explicit saved model; no fallback option was chosen.
  const select = page.locator('select[aria-label="Codex 모델"]');
  await expect(select).toHaveValue('gpt-6-luna');
  check('Codex picker shows the explicit saved model gpt-6-luna');
  await shot(page, '03-codex-model-picker');
  await page.locator('button', { hasText: '설정 닫기' }).click();
  await stopBackend(instance, page);
} catch (error) {
  fail('phase A', error);
  await page.screenshot({ path: resolve(root, 'captures', 'AION-2026-10-30-failure-phase-a.png') }).catch(() => {});
  await stopBackend(instance, page).catch(() => {});
}

// ---- Phase B: QA project with a storyboard scene (prepared by the QA script, no AI) ----
instance = await startBackend(smokeData, 'smoke');
const pageB = await (await browser.newContext({ viewport: { width: 1440, height: 960 }, colorScheme: 'dark' })).newPage();
pageB.setDefaultTimeout(20000);
try {
  await pageB.goto(instance.session.url);
  await expect(pageB.locator('header .ai-status-button')).toBeVisible();
  await expect(pageB.locator('input[aria-label="프로젝트 제목"]')).toBeVisible({ timeout: 30000 });
  check('packaged app opens the QA project from the QA folder');

  await pageB.locator('button.nav', { hasText: '기획 채팅' }).click();
  await expect(pageB.locator('.youtube-reference')).toBeVisible();
  (await pageB.locator('.youtube-reference').getByRole('button', { name: 'YouTube 연결하러 가기 →' }).count()) === 1
    ? check('planning tab shows the YouTube reference column with a connect link') : fail('reference column', new Error('missing'));
  await shot(pageB, '04-planning-youtube-reference');

  // The one allowed planning call with the explicit saved model (skipped with AION_SMOKE_SKIP_PLANNING=1 to save quota).
  if (process.env.AION_SMOKE_SKIP_PLANNING !== '1') {
    await pageB.locator('textarea[aria-label="AI에게 기획 메시지"]').fill('한 문장으로만 답해 주세요: 기획 연결 확인입니다.');
    evidence.realCodexCalls += 1;
    await pageB.locator('button.primary', { hasText: '보내기' }).click();
    await expect(pageB.locator('.chat-message.assistant .message-text').first()).toBeVisible({ timeout: 300000 });
    const reply = await pageB.locator('.chat-message.assistant .message-text').first().innerText();
    reply.trim().length > 0 ? check('planning reply returned from Codex') : fail('reply', new Error('empty'));
    await shot(pageB, '05-planning-reply');
  } else {
    check('planning send skipped (quota already used by the first packaged run; evidence kept)');
  }

  await pageB.locator('button.nav', { hasText: '장면 콘티' }).click();
  await pageB.locator('.scene-card').first().click();
  const panel = pageB.locator('.video-panel');
  await expect(panel).toBeVisible();
  const connectLink = panel.getByRole('button', { name: 'fal.ai 연결하러 가기 →' });
  (await connectLink.count()) === 1 ? check('storyboard scene shows the AI video panel with a fal.ai connect link') : fail('video panel', new Error('no link'));
  (await panel.getByRole('button', { name: /영상 만들기|금액 확인 중/ }).isDisabled()) ? check('video generation button stays disabled until fal.ai is connected') : fail('generate disabled', new Error('enabled'));
  await panel.scrollIntoViewIfNeeded();
  await shot(pageB, '06-scene-ai-video-panel');

  await pageB.locator('.scene-card').nth(1).click();
  await pageB.locator('button.nav', { hasText: '편집 · 내보내기' }).click();
  const exportButton = pageB.getByRole('button', { name: '컷·자막 적용해 MP4 만들기' });
  (await exportButton.isDisabled()) ? check('export is blocked for a scene without media (10/26 pre-check kept)') : fail('precheck', new Error('enabled'));
  const uploadPanel = pageB.locator('.youtube-upload');
  (await uploadPanel.getByRole('button', { name: 'YouTube 연결하러 가기 →' }).count()) === 1
    ? check('YouTube upload panel asks to connect first') : fail('upload panel', new Error('missing'));
  await shot(pageB, '07-export-youtube-upload');

  await pageB.locator('.ai-status-button').click();
  await expect(pageB.locator('#card-youtube')).toBeVisible();
  await pageB.locator('#card-youtube').locator('summary', { hasText: '연결 안내' }).click();
  (await pageB.locator('#card-youtube li').count()) >= 5 ? check('YouTube card has the setup guide steps') : fail('youtube guide', new Error('few steps'));
  const tooltip = await pageB.locator('button.ai-status-button').getAttribute('title');
  /미연결/.test(tooltip || '') ? check('AI 연결 button tooltip names the unconnected items') : fail('tooltip', new Error(tooltip));
  await shot(pageB, '08-youtube-card-guide');
  await pageB.locator('button', { hasText: '설정 닫기' }).click();

  await pageB.locator('button.nav', { hasText: '장면 콘티' }).click();
  await pageB.locator('.scene-card').first().click();
  const deleteButton = pageB.getByRole('button', { name: '장면 삭제' });
  if (await deleteButton.isEnabled()) {
    await deleteButton.click();
    (await pageB.getByText('프로젝트에서만 제거합니다').count()) === 1 ? check('scene delete asks for confirmation and keeps media (10/26 A2)') : fail('delete confirm', new Error('no confirm'));
    await pageB.getByRole('button', { name: '취소' }).first().click();
  }
  await shot(pageB, '09-scene-editor-10-26-regression');
  await stopBackend(instance, pageB);
} catch (error) {
  fail('phase B', error);
  await pageB.screenshot({ path: resolve(root, 'captures', 'AION-2026-10-30-failure-phase-b.png') }).catch(() => {});
  await stopBackend(instance, pageB).catch(() => {});
}

await browser.close();
writeFileSync(resolve(run, 'evidence.json'), JSON.stringify(evidence, null, 2));
console.log(JSON.stringify({ checks: evidence.checks.length, failures: evidence.failures.length, realCodexCalls: evidence.realCodexCalls, realFalCalls: evidence.realFalCalls, realYouTubeCalls: evidence.realYouTubeCalls, evidence: run }));
process.exit(evidence.failures.length ? 1 : 0);
