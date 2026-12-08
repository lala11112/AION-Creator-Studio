// The pictures of the manual (web/public/guide): every screen the pages show, taken from the real app.
//
//   node tools/guide/shoot.mjs b      the main flow with a (stand-in) Unity game: lobby, settings, the five steps
//   node tools/guide/shoot.mjs a      choosing the AI, and the game made without Unity
//   node tools/guide/shoot.mjs m      the two manuals themselves (run after build.mjs wrote the pages once)
//
// What runs: serve.py (the app's engine + web/dist on scratch data, stand-ins for the AI and Unity) and a headless
// Chrome. Build the UI first (npm run build in web/). Each part wipes and remakes its own folder under the work
// folder (GUIDE_WORK, default tools/guide/work); the parts do not share data and can run at the same time.
// Output: <work>/shots/<name>.png (1440x900 CSS px at 2x) and <work>/marks-<part>.json: for every shot the
// rectangles (CSS px) of the things a page points at, by key.
import { createRequire } from 'node:module';
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, openSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '../..');
const PYTHON = resolve(REPO, '.venv/Scripts/python.exe');
const { chromium } = createRequire(resolve(REPO, 'web/package.json'))('@playwright/test');
const PART = process.argv[2];
if (!['a', 'b', 'm'].includes(PART)) throw Error('usage: node shoot.mjs a|b|m');
const WORK = resolve(process.env.GUIDE_WORK || resolve(HERE, 'work'));
const ROOT = resolve(WORK, PART), DATA = resolve(ROOT, 'data'), CONTROL = resolve(ROOT, 'control');
const SHOTS = resolve(WORK, 'shots'), SESSION = resolve(ROOT, 'session.json');
const PAGES = resolve(process.env.GUIDE_OUT || resolve(REPO, 'web/public/guide'));
const VIEW = { width: 1440, height: 900 };
const TOPIC = '2단 점프 넣기';

rmSync(ROOT, { recursive: true, force: true });
for (const folder of [ROOT, DATA, CONTROL, SHOTS]) mkdirSync(folder, { recursive: true });
writeFileSync(resolve(ROOT, '.guide-work'), 'scratch data of tools/guide: safe to delete\n');
// "api" keeps the engine from asking the Codex program for its login state. Part a starts as a new install does: no AI chosen.
const none = { ai: '', model: '', effort: '' };
writeFileSync(resolve(DATA, 'settings.json'), JSON.stringify({ provider: 'api',
  ai: { main: PART === 'a' ? '' : 'claude', model: '', effort: '', parts: { topic: none, draft: none, game: none } } }));

// Part a is a new PC: no AI program and no video tool yet (what the setup screen is for).
if (PART === 'a') {
  writeFileSync(resolve(CONTROL, 'ai-status.json'), JSON.stringify({ claude: 'install', codex: 'install', gemini: 'install' }));
  writeFileSync(resolve(CONTROL, 'tools-missing.json'), JSON.stringify(['ffmpeg']));
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const flag = (name, on) => (on ? writeFileSync(resolve(CONTROL, name), '1') : rmSync(resolve(CONTROL, name), { force: true }));
const marks = {}, warnings = [];
let server, browser, page, session;

async function command(name, body) {
  const result = resolve(CONTROL, `res-${name}.json`);
  rmSync(result, { force: true });
  writeFileSync(resolve(CONTROL, `cmd-${name}.json`), JSON.stringify(body));
  for (let i = 0; i < 600 && !existsSync(result); i++) await sleep(100);
  const answer = JSON.parse(readFileSync(result, 'utf8'));
  if (!answer.ok) throw Error(`command ${name}: ${answer.error}`);
  return answer;
}

/** Entry animations over (so rectangles are final), fonts in, the pointer away from every control. */
async function settle(extra = 0) {
  await page.mouse.move(1436, 470);
  await page.evaluate(() => document.fonts.ready);
  await page.evaluate(() => Promise.race([
    Promise.all(document.getAnimations().filter((a) => a.effect?.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => undefined))),
    new Promise((r) => setTimeout(r, 4000)),
  ]));
  await sleep(350 + extra);
}

const round = (n) => Math.round(n * 10) / 10;
async function boxOf(target) {
  if (Array.isArray(target)) {   // several things one mark goes around
    const boxes = (await Promise.all(target.map(boxOf))).filter(Boolean);
    if (!boxes.length) return null;
    const x = Math.min(...boxes.map((b) => b.x)), y = Math.min(...boxes.map((b) => b.y));
    return { x, y, width: Math.max(...boxes.map((b) => b.x + b.width)) - x, height: Math.max(...boxes.map((b) => b.y + b.height)) - y };
  }
  const one = target.first();
  return (await one.count()) && (await one.isVisible()) ? one.boundingBox() : null;
}

/** One picture and the rectangles of what the pages point at. Rectangles every screen has are found by themselves. */
async function shot(name, wanted = {}, { errorOk = false, quick = false } = {}) {
  if (!quick) await settle();
  if (!errorOk) {
    const errors = await page.locator('.ep-error').allInnerTexts();
    if (errors.length) warnings.push(`${name}: error on screen: ${errors.join(' | ')}`);
  }
  const common = { paper: page.locator('.paper'), dialog: page.locator('.ep-dialog-box .ep-card').last(), reel: page.locator('nav.reel'),
    rec: page.locator('.rec-chip'), book: page.getByRole('button', { name: '설명서', exact: true }), gear: page.getByRole('button', { name: '설정', exact: true }),
    lobbyBtn: page.getByRole('button', { name: '로비로', exact: true }), talk: page.locator('.w1 .talk'), title: page.locator('.w1 .top .ep'),
    star: page.locator('.w1 .star-body'), sound: page.locator('.w1 .icon-btn.sound'), tip: page.locator('.w1 .tipbar') };
  const found = {};
  for (const [key, target] of Object.entries({ ...common, ...wanted })) {
    const box = await boxOf(target).catch(() => null);
    if (!box) {
      if (key in wanted) warnings.push(`${name}: nothing on screen for "${key}"`);
      continue;
    }
    found[key] = [round(box.x), round(box.y), round(box.width), round(box.height)];
    const inside = box.x >= -1 && box.y >= -1 && box.x + box.width <= VIEW.width + 1 && box.y + box.height <= VIEW.height + 1;
    if (!inside && key in wanted) warnings.push(`${name}: "${key}" is not fully inside the window`);
  }
  marks[name] = found;
  await page.screenshot({ path: resolve(SHOTS, `${name}.png`), type: 'png' });
  await page.evaluate(() => document.querySelectorAll('video[data-frozen]').forEach((video) => {
    video.controls = video.dataset.frozen === 'bar';
    delete video.dataset.frozen;
    void video.play().catch(() => undefined);
  }));
  writeFileSync(resolve(WORK, `marks-${PART}.json`), JSON.stringify(marks, null, 1));
  console.log('shot', name);
}

const button = (name, exact = true) => page.getByRole('button', { name, exact });
const text = (value) => page.getByText(value, { exact: false }).first();
const stepNode = (label) => page.locator('nav[aria-label="만드는 순서"] button', { hasText: label });
const fold = (title) => page.locator('details.ep-more > summary', { hasText: title });
const record = () => page.locator('[data-act="record"]');
const act = (name) => page.locator(`[data-act="${name}"]`);
const lobby = async (wait = 2600) => { await record().waitFor({ state: 'visible', timeout: 30000 }); await sleep(wait); };
const work = async () => { await page.getByLabel('이번 편 주제').waitFor(); await sleep(2900); };
const see = (locator, block = 'center') => locator.first().evaluate((el, b) => el.scrollIntoView({ block: b }), block);
const top = () => page.evaluate(() => document.querySelector('.paper-scroll')?.scrollTo(0, 0));
/** The end of the paper. (scrollIntoView with "start" would also push the stage itself up when the paper cannot scroll that far.) */
const bottom = () => page.evaluate(() => { const paper = document.querySelector('.paper-scroll'); paper?.scrollTo(0, paper.scrollHeight); });
const settings = () => page.getByRole('dialog', { name: '설정' });
const checkAi = () => page.evaluate(() => fetch('/api/ai/check', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.ok));
const send = (path, body, method = 'POST') => page.evaluate(async ([p, b, m]) => {
  const answer = await fetch(p, { method: m, headers: { 'Content-Type': 'application/json' }, body: m === 'GET' ? undefined : JSON.stringify(b ?? {}) });
  if (!answer.ok) throw Error(`${m} ${p}: ${answer.status}`);
  return answer.json();
}, [path, body, method]);
/** The settings dialog reads the AI logins when it opens: wait for that answer, so a card is never pressed too early. */
async function openSettings(opener) {
  const checked = page.waitForResponse((r) => r.url().includes('/api/ai/check'), { timeout: 30000 });
  await opener.click();
  await checked;
  await sleep(500);
}
/** Show one moment of a clip. A clip that plays by itself in a loop is stopped on that frame for the picture, its
 *  bar hidden as it is while the clip plays; shot() lets it play again. The finished video (not looping) only moves. */
async function freeze(locator, seconds) {
  await locator.first().evaluate(async (video, at) => {
    if (video.readyState < 2) await new Promise((r) => video.addEventListener('loadeddata', r, { once: true }));
    if (video.loop) {
      video.dataset.frozen = video.controls ? 'bar' : 'plain';
      video.controls = false;
      video.pause();
    }
    const moved = new Promise((r) => video.addEventListener('seeked', r, { once: true }));
    video.currentTime = at;
    await moved;
  }, seconds);
}
/** Type a topic and get its outline. The stand-in AI is held until the outline screen is watching the job: an answer
 *  that comes at once is missed by that screen (a real AI takes minutes). */
async function receiveOutline(topic) {
  await page.getByLabel('이번 편 주제').fill(topic);
  flag('hold-draft', true);
  await button('줄거리 받기').click();
  await button('그만두기').waitFor();
  flag('hold-draft', false);
  await button('이대로 만들기').waitFor({ timeout: 30000 });
}
/** A running job looks as if it began `seconds` ago, so the bar and the clock show the middle of a wait. */
async function backdate(pattern, seconds) {
  await page.route(pattern, async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch();
    const body = await response.json().catch(() => null);
    const job = body && (body.job !== undefined ? body.job : body);
    if (job && job.createdAt && (job.status === 'running' || job.status === 'queued'))
      job.createdAt = new Date(Date.parse(job.createdAt) - seconds * 1000).toISOString();
    await route.fulfill({ response, json: body });
  });
}
/** The title, then "이렇게 기록돼요" (a first launch plays it), then the lobby. */
async function toLobby(pictures) {
  await page.locator('#lb-start').waitFor();
  await sleep(1800);
  if (pictures) await shot('title', { start: page.locator('#lb-start') });
  await page.mouse.click(700, 520);
  await sleep(3000);
  if (pictures) await shot('intro', { skip: page.locator('#lb-inSkip') });
  await page.mouse.click(700, 520);
  await lobby(3400);
}
/** What the pages point at in the lobby. The series chip and the monitor's clip are there only once a game is. */
async function lobbyMarks() {
  const always = { record: record(), simple: act('simple'), past: act('past'), manual: act('manual'), settings: page.locator('#lb-settings'),
    room: page.locator('#lb-roomBtn'), how: page.locator('#lb-howBtn'), music: page.locator('#lb-nowPlaying'),
    star: page.locator('#lb-star'), say: page.locator('#lb-say'), tip: page.locator('#lb-tip') };
  const later = { series: page.locator('#lb-series'), monitor: page.locator('#lb-clip') };
  for (const [key, target] of Object.entries(later)) if (await boxOf(target).catch(() => null)) always[key] = target;
  return always;
}
async function openMonitor(row) {
  await page.locator('#lb-roomBtn').click();
  await sleep(900);
  await page.locator('[data-hot="monitor"]').click();
  await page.locator(`.g[data-do="${row}"]`).waitFor();
  await sleep(1200);
}
async function closeMonitor() {
  await page.locator('#lb-gamesClose').click();
  await page.locator('#lb-roomBtn').click();
  await sleep(900);
}

// ---- part b: a Unity game, from the first launch to the finished video -------------------------------------------------
async function partB() {
  await toLobby(true);
  await shot('lobby-first', await lobbyMarks());

  // [기록 시작하기] asks for the game folder; the practice bridge answers with the stand-in game.
  await page.evaluate((folder) => { window.__pick = folder; }, session.game);
  await record().click();
  await page.locator('#lb-clip:not([hidden])').waitFor({ timeout: 90000 });   // the game is filmed for the monitor at once
  await page.evaluate(() => { window.__pick = null; });
  await lobby(3600);
  await shot('lobby-game', await lobbyMarks());
  await openMonitor('again');
  await shot('monitor-unity', { panel: page.locator('#lb-games'), again: page.locator('.g[data-do="again"]'), close: page.locator('#lb-gamesClose') });
  await closeMonitor();

  // the settings dialog and the series' own settings
  await openSettings(page.locator('#lb-settings'));
  const set = settings();
  await shot('settings-top', { series: set.locator('.ep-series-sect'), ai: set.locator('.ep-ai-cards'), fold: fold('고급 설정'),
    edit: set.getByRole('button', { name: '이 시리즈 설정' }), other: set.getByRole('button', { name: '다른 게임 연결하기' }),
    simple: set.getByRole('button', { name: '간단한 게임 만들기' }) });
  await set.getByRole('button', { name: '이 시리즈 설정' }).click();
  const series = page.getByRole('dialog', { name: '시리즈 설정' });
  const kinds = series.getByRole('radiogroup', { name: '게임 종류' });
  await kinds.waitFor();
  await see(series.locator('#ep-series-gameProjectPath'));
  // The picture shows a folder as a reader would have one, not this run's scratch folder (the field itself is not changed).
  await series.locator('#ep-series-gameProjectPath').evaluate((input) => { input.value = 'D:\\Games\\MoonJump'; });
  await shot('series-unity', { kinds, unity: [series.locator('#ep-series-gameProjectPath'), series.getByText('AI가 게임을 고칠 때 이 장면으로')],
    save: series.getByRole('button', { name: '저장' }), fold: fold('자세한 설정') });
  await kinds.getByRole('radio').nth(1).click();
  await see(kinds);
  await shot('series-python', { kinds, line: series.getByText('AI가 간단한 게임을 만들고'), save: series.getByRole('button', { name: '저장' }) });
  await series.getByRole('button', { name: '닫기' }).click();

  // ---- 1 주제 ----
  await record().click();
  await work();
  await page.getByLabel('이번 편 주제').fill(TOPIC);
  await shot('topic', { input: page.getByLabel('이번 편 주제'), go: button('줄거리 받기'), suggest: button('주제 추천받기') });
  await button('주제 추천받기').click();
  await page.locator('.ep-topic-card').nth(3).waitFor();
  await shot('topic-cards', { cards: [page.locator('.ep-topic-card').first(), page.locator('.ep-topic-card').nth(3)], card: page.locator('.ep-topic-card').first(),
    more: button('다른 주제 보기'), go: button('줄거리 받기') });

  // ---- 2 줄거리 ----
  flag('hold-draft', true);
  await backdate('**/api/projects/*/draft', 38);
  await button('줄거리 받기').click();
  await button('그만두기').waitFor();
  await text('답을 쓰는 중이에요').waitFor();
  await shot('outline-wait', { heading: page.getByRole('heading', { level: 1 }), bar: page.getByRole('progressbar'), stop: button('그만두기') });
  flag('hold-draft', false);
  await button('이대로 만들기').waitFor({ timeout: 30000 });
  await page.unroute('**/api/projects/*/draft');
  await shot('outline', { list: page.locator('ol.ep-outline'), go: button('이대로 만들기'), again: button('다시 받기'), lines: button('대본 보기') });
  await button('대본 보기').click();
  await button('다음 줄').click();
  await page.locator('.ep-chip', { hasText: '2 / 9' }).waitFor();
  const lineMarks = () => ({ now: page.locator('.ep-line-now').first(), dim: page.locator('.ep-line-dim'), next: page.locator('.ep-line-card .ep-go button'),
    prev: button('← 앞 줄'), detail: button('자세히 고치기'), pos: page.locator('.ep-line-head .ep-chip'), back: button('← 줄거리로') });
  await shot('lines', lineMarks());
  await page.locator('.ep-line-say').click();
  await page.getByLabel('대사', { exact: true }).fill('지금은 한 번만 뛰어서 저 높은 발판에 못 올라가요.');
  await shot('line-edit', { input: page.getByLabel('대사', { exact: true }), save: button('저장'), remove: button('이 줄 빼기'), insert: button('아래에 줄 넣기'), cancel: button('취소') });
  await button('저장').click();
  await page.locator('.ep-line-msg button', { hasText: '되돌리기' }).waitFor();
  await shot('line-undo', { undo: page.locator('.ep-line-msg button'), msg: page.locator('.ep-line-msg'), now: page.locator('.ep-line-now').first() });
  await page.locator('.ep-line-say').click();
  await button('아래에 줄 넣기').click();
  await page.getByLabel('새 대사').fill('그래서 오늘 고쳐 볼게요.');
  await shot('line-insert', { who: page.locator('.ep-line-who.pick'), input: page.getByLabel('새 대사'), save: button('저장'), row: page.locator('.ep-line-new') });
  await button('취소').click();
  for (let i = 0; i < 12 && !(await button('다 봤어요', false).count()); i++) {
    await page.locator('.ep-line-card .ep-go button').click();
    await sleep(250);
  }
  await button('다 봤어요', false).click();
  await page.getByRole('heading', { name: '끝까지 봤어요' }).waitFor();
  await shot('lines-end', { go: page.locator('.ep-go button').first(), again: button('처음부터 다시 보기'), back: button('← 줄거리로') });
  await button('← 줄거리로').click();

  // ---- 3 제작 ----
  flag('hold-game', true);
  await backdate('**/api/jobs/*', 185);
  await button('이대로 만들기').click();
  await button('■ 멈추기').waitFor();
  await text('코드를 읽고 있어요').waitFor({ timeout: 30000 }).catch(() => warnings.push('board-running: the agent line did not show'));
  await shot('board-running', { heading: page.getByRole('heading', { level: 1 }), bar: page.getByRole('progressbar'), stop: button('■ 멈추기'),
    list: fold('장면 목록'), hands: text('유니티는 잠시 만지지 말아 주세요') });
  flag('hold-game', false);
  await button('이대로 쓰고 다음 장면').waitFor({ timeout: 180000 });
  await page.unroute('**/api/jobs/*');
  const clip = page.locator('.ep-scene-check video');
  const checkMarks = () => ({ video: clip, summary: page.locator('.ep-scene-check .ep-summary'), accept: page.locator('.ep-scene-check .ep-go button'),
    links: page.locator('.ep-scene-check .ep-links'), letters: button('글자 넣어 다시 찍기'), redo: button('다시 만들기'), revert: button('되돌리기'),
    heading: page.locator('.ep-scene-check h1') });
  await freeze(clip, 1.62);
  await shot('scene-check', checkMarks());
  // the game's own words, in and out of the picture
  flag('hold-capture', true);
  await button('글자 넣어 다시 찍기').click();
  await page.locator('.ep-clip-busy').waitFor();
  await freeze(clip, 1.62);
  await shot('reshoot-busy', { busy: page.locator('.ep-clip-busy'), stop: button('■ 멈추기'), video: clip });
  flag('hold-capture', false);
  await button('글자 빼고 다시 찍기').waitFor({ timeout: 120000 });
  await freeze(clip, 1.62);
  await shot('reshoot-ui', { video: clip, back: button('글자 빼고 다시 찍기') });
  await button('글자 빼고 다시 찍기').click();
  await button('글자 넣어 다시 찍기').waitFor({ timeout: 120000 });
  // asking for a change
  await button('다시 만들기').click();
  await page.getByLabel('바꿀 점 한 줄').fill('발판을 조금 더 높게');
  await see(button('되돌리기'), 'end');
  await freeze(clip, 1.62);
  await shot('redo', { input: page.getByLabel('바꿀 점 한 줄'), again: page.locator('.ep-ask').getByRole('button', { name: '다시 만들기', exact: true }),
    close: button('닫기'), revert: button('되돌리기'), accept: page.locator('.ep-scene-check .ep-go button') });
  await page.getByLabel('바꿀 점 한 줄').fill('');
  await button('닫기').click();
  await top();
  await button('이대로 쓰고 다음 장면').click();
  await page.locator('.ep-scene-check h1', { hasText: '2단 점프를 넣어요' }).waitFor({ timeout: 180000 });
  await fold('장면 목록').click();
  await page.locator('.ep-board-row').nth(2).waitFor();
  await see(page.getByText('만들 준비가 됐어요'), 'end');
  await shot('board-list', { fold: fold('장면 목록'), rows: page.locator('.ep-board-list'), ready: page.getByText('만들 준비가 됐어요'),
    chips: [page.locator('.ep-board-row .ep-chip').first(), page.locator('.ep-board-row .ep-chip').nth(2)] });
  await fold('장면 목록').click();
  await top();
  await button('이대로 쓰고 다음 장면').click();
  await button('이대로 쓰고 목소리 넣기').waitFor({ timeout: 180000 });
  await freeze(clip, 2.6);
  await shot('scene-last', checkMarks());
  await button('이대로 쓰고 목소리 넣기').click();

  // ---- 4 목소리 ----
  await button('● 녹음').waitFor();
  const lineClip = page.locator('.ep-line-clip');
  await freeze(lineClip, 1.62);
  await shot('voice', { now: page.locator('.ep-line-now').first(), rec: button('● 녹음'), clip: lineClip, skip: button('건너뛰기 →'),
    pos: page.locator('.ep-line-head .ep-chip'), tts: button('녹음 대신 TTS'), prev: button('← 앞 줄') });
  await button('● 녹음').click();
  await button('■ 정지').waitFor();
  await sleep(900);
  await freeze(lineClip, 1.62);
  await shot('voice-recording', { stop: button('■ 정지') });
  await sleep(700);
  await button('■ 정지').click();
  await button('다음 줄').waitFor({ timeout: 30000 });
  await see(button('다시 녹음'), 'end');
  await freeze(lineClip, 1.62);
  await shot('voice-recorded', { take: page.locator('audio.ep-take'), next: button('다음 줄'), again: button('다시 녹음') });
  await fold('전체 대사').click();
  await fold('녹음 파일 붙이기').click();
  await see(button('파일 고르기'), 'end');
  await shot('voice-folds', { all: fold('전체 대사'), list: [page.locator('.ep-line').first(), page.locator('.ep-line').last()], attach: fold('녹음 파일 붙이기'),
    choose: button('파일 고르기') });
  await fold('녹음 파일 붙이기').click();
  await fold('전체 대사').click();
  await top();
  // The other speakers' card, as it is with a fal.ai key and voice names in place (only this answer is replaced).
  const paid = async (route) => {
    const response = await route.fetch();
    const real = await response.json();
    await route.fulfill({ response, json: { ...real, missingVoices: [], falConnected: true } });
  };
  await page.route('**/voice-tts-quote*', paid);
  await button('다음 줄').click();
  await stepNode('제작').click();   // the step reads the price when it opens: open it again, now with the stand-in answer
  await button('목소리 넣기').waitFor();
  await stepNode('목소리').click();
  await button('● 녹음').waitFor();
  for (let i = 0; i < 8 && !(await page.getByRole('heading', { name: '다른 목소리를 만들어요' }).count()); i++) {
    await button('건너뛰기 →').click();
    await sleep(350);
  }
  await button('TTS 만들기').waitFor();
  await shot('tts-ask', { sum: page.locator('.ep-summary'), make: button('TTS 만들기'), pc: button('무료 PC 목소리로 바꾸기'), skip: button('그냥 완성하러 가기') });
  await button('TTS 만들기').click();
  await button(/결제하고 만들기/, false).waitFor();
  await shot('tts-pay', { pay: button(/결제하고 만들기/, false), cancel: button('취소'), sum: page.locator('.ep-summary') });
  await button('취소').click();
  await page.unroute('**/voice-tts-quote*', paid);
  // The other speakers get a sample tone as their voice (no TTS runs); my lines are still missing.
  const projectId = await page.evaluate(async () => (await (await fetch('/api/bootstrap')).json()).settings.lastProjectId);
  const wav = resolve(CONTROL, 'sample-voice.wav');
  const seeded = await command('tts', { op: 'tts-seed', projectId, wav });
  if (seeded.lines !== 3) warnings.push(`tts-seed attached ${seeded.lines} lines, expected 3`);
  await stepNode('제작').click();
  await button('목소리 넣기').waitFor();
  await stepNode('목소리').click();
  await button('● 녹음').waitFor();
  for (let i = 0; i < 8 && !(await button('완성하러 가기').count()); i++) {
    await button('건너뛰기 →').click();
    await sleep(350);
  }
  await button('녹음 안 한 줄로 가기').waitFor();
  await shot('voice-missing', { go: button('완성하러 가기'), missing: button('녹음 안 한 줄로 가기'), heading: page.getByRole('heading', { level: 1 }) });
  // No recording: my lines go to the TTS card too.
  await button('녹음 안 한 줄로 가기').click();
  await button('녹음 대신 TTS').click();
  await page.getByRole('heading', { name: '목소리를 TTS로 만들어요' }).waitFor();
  await shot('notts-card', { heading: page.getByRole('heading', { level: 1 }), sum: page.locator('.ep-summary'), pc: button('무료 PC 목소리로 바꾸기'),
    open: page.locator('.ep-go .ep-link').first(), need: page.locator('.ep-go .ep-muted').first() });
  // What the settings dialog shows for a paid voice (nothing is saved here).
  await page.route('**/api/fal', (route) => route.fulfill({ json: { connected: true, last4: '연습' } }));
  await openSettings(button('설정'));
  const set2 = settings();
  await set2.locator('select').last().selectOption({ index: 1 });
  const voiceField = (name) => set2.locator('.ep-voices .ep-field', { hasText: `${name} 목소리` });
  await voiceField('Claude').locator('input').fill('Brian');
  await voiceField('하이작').locator('input').fill('Liam');
  await see(set2.locator('.ep-dialog-sect').last(), 'start');
  await shot('settings-tts', { model: set2.locator('select').last(), mine: voiceField('하이작'), others: voiceField('Claude'),
    key: set2.locator('#ep-fal-key'), keySave: set2.getByRole('button', { name: '키 저장' }), game: fold('게임 시리즈 전용'),
    save: set2.getByRole('button', { name: '저장', exact: true }), sect: set2.locator('.ep-dialog-sect').last(), legacy: set2.getByText('이전 화면 열기') });
  await set2.getByRole('button', { name: '닫기', exact: true }).click();
  await page.unroute('**/api/fal');
  // the same card with a price, as it is once the key and the names are in
  await page.route('**/voice-tts-quote*', paid);
  await stepNode('제작').click();
  await button('목소리 넣기').waitFor();
  await stepNode('목소리').click();
  await button('● 녹음').waitFor();
  await button('녹음 대신 TTS').click();
  await button('TTS 만들기').waitFor();
  await shot('notts-ask', { sum: page.locator('.ep-summary'), make: button('TTS 만들기'), pc: button('무료 PC 목소리로 바꾸기') });
  await button('TTS 만들기').click();
  await button(/결제하고 만들기/, false).waitFor();
  await shot('notts-pay', { pay: button(/결제하고 만들기/, false), cancel: button('취소'), sum: page.locator('.ep-summary') });
  await button('취소').click();
  await page.unroute('**/voice-tts-quote*', paid);
  // The free PC voice: really chosen (a setting), and really read by this PC when it has a Korean voice.
  await button('무료 PC 목소리로 바꾸기').click();
  const make = page.locator('.ep-go button.cta');
  await make.waitFor();
  await sleep(600);
  await shot('notts-pc', { make, note: page.locator('.ep-go .ep-muted').first(), sum: page.locator('.ep-summary') });
  let voiced = false;
  if (await make.isEnabled()) {
    await make.click();
    await page.getByRole('progressbar').waitFor({ timeout: 8000 }).then(() => shot('notts-reading', { bar: page.getByRole('progressbar') }, { quick: true }))
      .catch(() => warnings.push('notts-reading: the PC voice finished before a picture could be taken'));
    voiced = await page.getByRole('heading', { name: '목소리가 다 들어갔어요' }).waitFor({ timeout: 180000 }).then(() => true, () => false);
  }
  if (!voiced) {
    warnings.push('the PC voice did not read the lines here: a sample tone was attached instead');
    await command('mine', { op: 'tts-seed', projectId, wav, mine: true });
    await stepNode('제작').click();
    await button('목소리 넣기').waitFor();
    await stepNode('목소리').click();
    await page.getByRole('heading', { name: '목소리가 다 들어갔어요' }).waitFor();
  }
  await shot('voice-done', { go: button('완성하러 가기'), heading: page.getByRole('heading', { level: 1 }) });

  // ---- 5 완성 ----
  await button('완성하러 가기').click();
  await button('🎬 MP4 만들기').waitFor();
  await shot('final-ready', { go: button('🎬 MP4 만들기'), cuts: fold('화면 소재 보기') });
  await button('🎬 MP4 만들기').click();
  await page.getByRole('heading', { name: 'MP4를 만들고 있어요' }).waitFor();
  await sleep(1500);
  if (await page.getByRole('heading', { name: 'MP4를 만들고 있어요' }).count())
    await shot('final-rendering', { bar: page.getByRole('progressbar'), heading: page.getByRole('heading', { level: 1 }) });
  const done = page.getByRole('heading', { name: '한 편이 완성됐어요!' });
  await done.waitFor({ timeout: 300000 });
  await sleep(5200); // the confetti of a finished video
  const film = page.locator('.ep-result video');
  const doneMarks = () => ({ video: film, save: page.getByRole('link', { name: '⬇ 파일로 저장' }), shorts: page.getByRole('link', { name: '📱 쇼츠 저장' }),
    folder: button('📁 폴더 열기'), again: button('↻ 다시 만들기'), got: page.getByText('유튜브 소리 크기에 맞췄어요'), tabs: page.locator('.ep-view-switch'),
    home: button('홈으로') });
  await freeze(film, 9.2);
  await shot('final-done', doneMarks());
  await see(button('홈으로'), 'end');
  await freeze(film, 9.2);
  await shot('final-video', doneMarks());
  // 유튜브용 다듬기: the vertical video for Shorts, then the thumbnail and the words to upload with
  await page.getByRole('tab', { name: '📱 쇼츠' }).click();
  await sleep(700);
  await see(button('홈으로'), 'end');
  await freeze(film, 9.2);
  await shot('final-shorts', { tabs: page.locator('.ep-view-switch'), tab: page.getByRole('tab', { name: '📱 쇼츠' }), video: film, home: button('홈으로') });
  await page.getByRole('tab', { name: '🖥 가로 영상' }).click();
  const publish = page.locator('.ep-publish');
  const copies = publish.locator('.ep-publish-line');
  await see(publish.locator('.ep-publish-words'));
  await shot('final-publish', { thumb: publish.locator('.ep-publish-thumb img'), save: page.getByRole('link', { name: '⬇ 썸네일 저장' }),
    words: publish.locator('.ep-publish-words'), change: publish.getByRole('button', { name: '바꾸기', exact: true }) });
  await see(button('✨ AI에게 새로 추천받기'), 'end');
  await shot('final-copy', { titles: [copies.nth(0), copies.nth(2)], copy: copies.nth(0).getByRole('button'), about: copies.nth(3),
    ask: button('✨ AI에게 새로 추천받기') });
  await top();
  // AI 꾸미기: both switches on, then the video made again
  await openSettings(button('설정'));
  const set3 = settings();
  const switches = set3.locator('.ep-fx-panel .ep-switch');
  await switches.nth(0).locator('input').check();
  await switches.nth(1).locator('input').check();
  await see(set3.locator('.ep-fx-panel'));
  await shot('settings-fx', { panel: set3.locator('.ep-fx-panel'), sound: switches.nth(0), screen: switches.nth(1), expert: set3.locator('.ep-toggle').first(),
    save: set3.getByRole('button', { name: '저장', exact: true }) });
  // 영상 다듬기: on from the start, so there is nothing to press for the picture
  const finishPanel = set3.locator('.ep-fx-panel.mint');
  const finishSwitches = finishPanel.locator('.ep-switch');
  await see(finishPanel);
  await shot('settings-finish', { panel: finishPanel, all: finishSwitches.nth(0), music: finishSwitches.nth(1), opening: finishSwitches.nth(2),
    shorts: finishSwitches.nth(3), save: set3.getByRole('button', { name: '저장', exact: true }) });
  await see(set3.getByRole('button', { name: '저장', exact: true }), 'end');
  await set3.getByRole('button', { name: '저장', exact: true }).click();
  await set3.waitFor({ state: 'detached' });
  await sleep(600);
  await shot('final-promise', { again: button('↻ 다시 만들기'), line: page.locator('.ep-links .ep-muted').first() });
  await button('↻ 다시 만들기').click();
  await page.getByRole('heading', { name: 'MP4를 만들고 있어요' }).waitFor({ timeout: 30000 });
  await done.waitFor({ timeout: 300000 });
  await sleep(5200);
  const effects = fold('넣은 효과');
  await effects.waitFor({ timeout: 30000 });
  if (!(await page.locator('.ep-fx-rows').isVisible().catch(() => false))) await effects.click();
  await page.locator('.ep-fx-rows').waitFor();
  await sleep(600);   // the list is still growing while it opens
  await bottom();
  await freeze(film, 9.2);
  await bottom();
  await shot('final-fx', { fold: effects, rows: page.locator('.ep-fx-rows'), again: button('↻ 효과 다시 골라 만들기') });
  await see(button('홈으로'), 'end');

  // ---- back in the lobby ----
  await button('홈으로').click();
  await page.locator('#lb-clip:not([hidden])').waitFor({ timeout: 30000 });
  await lobby();
  await shot('lobby-done', await lobbyMarks());
  // two more episodes left unfinished: one waiting at its first scene clip, one with only its outline
  await record().click();
  await work();
  await receiveOutline('가시 함정과 다시 시작');
  await button('이대로 만들기').click();
  await button('이대로 쓰고 다음 장면').waitFor({ timeout: 180000 });
  await button('로비로').click();
  await lobby();
  await shot('lobby-resume', await lobbyMarks());
  await act('past').click();
  await page.locator('.ep-epcard.new').click(); // asks first (window.confirm): accepted by the dialog handler
  await work();
  await receiveOutline('움직이는 발판 만들기');
  await button('로비로').click();
  await lobby();
  await act('past').click();
  await page.locator('.ep-epcard').nth(3).waitFor();
  await shot('past', { add: page.locator('.ep-epcard.new'), cards: [page.locator('.ep-epcard').nth(1), page.locator('.ep-epcard').nth(3)],
    first: page.locator('.ep-epcard').nth(1), close: page.getByRole('dialog', { name: '지난 편' }).getByRole('button', { name: '닫기' }) });

  // Two more series, and the app opened again: now the title leads to the list of series.
  const mine = (await send('/api/series', null, 'GET')).activeId;
  await send('/api/series', { name: '별 모으기 점프 게임', description: '방향키로 움직이고 스페이스로 점프해서 별을 모으는 게임이에요.', gameKind: 'python' });
  await send('/api/series', { name: '게임잼 48시간 일기', description: '게임잼에서 있었던 일을 하루씩 남겨요.' });
  await send(`/api/series/${mine}/activate`);
  await page.goto(session.url);
  await page.locator('#lb-start').waitFor();
  await sleep(1800);
  await page.keyboard.press('Enter');   // a key, so the pointer is on no file when the list comes in
  const files = page.locator('#lb-selFiles');
  await files.locator('.file.add').waitFor();
  await sleep(2200);
  await files.locator('.file').first().hover();   // 별바람 says a word about the series that is pointed at
  await sleep(700);
  await shot('select', { files, first: files.locator('.file').first(), last: files.locator('.file-last'), add: files.locator('.file.add'),
    say: page.locator('#lb-selSay'), tip: page.locator('#lb-selTip') });
  await files.locator('.file.add').click();
  const fresh = page.locator('#lb-selNew');
  await fresh.locator('[data-new="plain"]').waitFor();
  await sleep(1600);
  await shot('select-new', { options: [fresh.locator('[data-new="connect"]'), fresh.locator('[data-new="plain"]')], connect: fresh.locator('[data-new="connect"]'),
    simple: fresh.locator('[data-new="simple"]'), plain: fresh.locator('[data-new="plain"]'), back: page.locator('#lb-selBack') });
}

// ---- part a: choosing the AI, and a game made without Unity ---------------------------------------------------------
async function partA() {
  await toLobby(false);
  // 준비물 챙기기: the lobby says what is missing, one button gets it all (the stand-in installs nothing and opens no window).
  const noteBtn = page.locator('#lb-noteBtn');
  await noteBtn.waitFor({ timeout: 30000 });
  await shot('lobby-setup', { ...(await lobbyMarks()), note: page.locator('#lb-note'), noteBtn });
  await noteBtn.click();
  const sheet = page.getByRole('dialog', { name: '준비물 챙기기' });
  const all = sheet.getByRole('button', { name: '딸깍! 한 번에 준비하기' });
  await all.waitFor();
  await sheet.getByRole('button', { name: '다시 확인', exact: true }).waitFor();
  const rows = sheet.locator('.ep-setup-list').first();
  await shot('setup', { all, rows, row: rows.locator('.ep-setup-row').first(), one: rows.locator('.ep-setup-row .ep-btn').first(), extra: fold('지금은 없어도 되는 것'),
    recheck: sheet.getByRole('button', { name: '다시 확인', exact: true }) });
  flag('hold-install', true);
  flag('hold-login', true);
  await all.click();
  await sheet.getByRole('progressbar').waitFor();
  await sleep(2600);   // the bar reaches the place the stand-in holds it at
  const running = sheet.locator('.ep-setup-row.running');
  await shot('setup-run', { row: running, run: sheet.locator('.ep-setup-run'), bar: sheet.getByRole('progressbar'), stop: sheet.getByRole('button', { name: '설치 멈추기' }), rows });
  flag('hold-install', false);
  await sheet.getByRole('button', { name: '그만 기다리기' }).waitFor({ timeout: 30000 });
  await shot('setup-login', { row: running, run: sheet.locator('.ep-setup-run'), line: sheet.locator('.ep-setup-line'), stop: sheet.getByRole('button', { name: '그만 기다리기' }), rows });
  flag('hold-login', false);
  await sheet.locator('.ep-setup-done').waitFor({ timeout: 60000 });
  await sleep(4200);   // the confetti
  await shot('setup-done', { done: sheet.locator('.ep-setup-done'), adopted: sheet.getByText('쓸 AI를'), rows, ok: sheet.getByRole('button', { name: '좋아요' }) });
  await sheet.getByRole('button', { name: '좋아요' }).click();
  await sheet.waitFor({ state: 'detached' });
  // from here on every AI is connected, as in the other parts
  rmSync(resolve(CONTROL, 'ai-status.json'), { force: true });
  await checkAi();

  await openSettings(page.locator('#lb-settings'));
  const set = settings();
  const cards = set.locator('.ep-ai-cards');
  const card = (name) => set.getByRole('radio', { name: new RegExp(name) });
  const advanced = fold('고급 설정');
  await card('Claude Code').click();
  await shot('ai-cards', { cards, card: card('Claude Code'), lines: set.locator('.ep-dialog-sect').first().locator(':scope > p.ep-muted'), fold: advanced });
  await advanced.click();
  const aiRows = set.locator('.ep-ai-row');
  await aiRows.nth(2).locator('.ep-ai-row-head').click();
  await see(aiRows.nth(2));
  await shot('ai-advanced', { rows: set.locator('.ep-ai-rows'), row: aiRows.nth(2).locator('.ep-ai-row-head'), pick: aiRows.nth(2).locator('.ep-ai-pick').nth(0),
    model: [aiRows.nth(2).locator('.ep-ai-pick').nth(1), aiRows.nth(2).locator('.ep-ai-pick').nth(2)], fold: advanced });
  await aiRows.nth(3).locator('.ep-ai-row-head').click();
  await aiRows.nth(3).getByRole('button', { name: 'Codex', exact: true }).click();
  await see(aiRows.nth(3));
  await shot('ai-game-codex', { row: aiRows.nth(3), warn: aiRows.nth(3).locator('.ep-warn'), rows: set.locator('.ep-ai-rows') });
  await aiRows.nth(3).getByRole('button', { name: '메인 따름' }).click();
  await aiRows.nth(3).locator('.ep-ai-row-head').click();
  await see(set.getByRole('button', { name: '저장', exact: true }), 'end');
  await set.getByRole('button', { name: '저장', exact: true }).click();
  await set.waitFor({ state: 'detached' });
  // two of the three not usable yet
  writeFileSync(resolve(CONTROL, 'ai-status.json'), JSON.stringify({ codex: 'login', gemini: 'install' }));
  await openSettings(page.locator('#lb-settings'));
  await card('Gemini').click();
  const offer = set.getByRole('button', { name: '딸깍 설치 · 로그인' });
  await offer.waitFor();
  await shot('ai-help', { cards, words: [card('Codex').locator('small'), card('Gemini').locator('small')], help: set.locator('.ep-ai-help'), offer,
    recheck: set.getByRole('button', { name: '다시 확인' }) });
  rmSync(resolve(CONTROL, 'ai-status.json'), { force: true });
  await set.getByRole('button', { name: '닫기', exact: true }).click();
  await checkAi();

  // "유니티 없이 게임 만들기": two questions
  await act('simple').click();
  await page.getByLabel('시리즈 이름').waitFor();
  await sleep(1200);
  await page.getByLabel('시리즈 이름').fill('별 모으기 점프 게임');
  await shot('wizard-name', { input: page.getByLabel('시리즈 이름'), next: button('다음'), heading: page.getByRole('heading', { name: '어떤 게임을 만들까요?' }) });
  await button('다음').click();
  await page.getByLabel('시리즈 소개').fill('방향키로 움직이고 스페이스로 점프해서 별을 모으는 게임이에요.');
  await shot('wizard-about', { input: page.getByLabel('시리즈 소개'), start: button('시작하기'), heading: page.getByRole('heading', { name: '어떤 게임인가요?' }) });
  await button('시작하기').click();
  await lobby(5200); // the confetti of a new series
  await shot('lobby-python-new', await lobbyMarks());

  await record().click();
  await work();
  await page.getByLabel('이번 편 주제').fill('점프해서 별 모으기');
  await shot('py-topic', { input: page.getByLabel('이번 편 주제'), go: button('줄거리 받기') });
  // the chosen AI not signed in: the line a step shows
  writeFileSync(resolve(CONTROL, 'ai-status.json'), JSON.stringify({ claude: 'login' }));
  await checkAi();
  await button('주제 추천받기').click();
  await button('설정 열기').waitFor({ timeout: 30000 });
  await shot('ai-needed', { line: page.locator('.ep-error'), open: button('설정 열기') }, { errorOk: true });
  rmSync(resolve(CONTROL, 'ai-status.json'), { force: true });
  await checkAi();
  await receiveOutline('점프해서 별 모으기');
  await shot('py-outline', { list: page.locator('ol.ep-outline'), go: button('이대로 만들기') });
  flag('hold-game', true);
  await backdate('**/api/jobs/*', 65);
  await button('이대로 만들기').click();
  await button('■ 멈추기').waitFor();
  await text('답을 쓰는 중이에요').waitFor();
  await shot('py-running', { heading: page.getByRole('heading', { level: 1 }), bar: page.getByRole('progressbar'), stop: button('■ 멈추기') });
  flag('hold-game', false);
  await button('이대로 쓰고 다음 장면').waitFor({ timeout: 120000 });
  await page.unroute('**/api/jobs/*');
  await freeze(page.locator('.ep-scene-check video'), 1.62);
  await shot('py-scene', { video: page.locator('.ep-scene-check video'), accept: page.locator('.ep-scene-check .ep-go button'), play: button('▶ 직접 해보기'),
    summary: page.locator('.ep-scene-check .ep-summary') });
  // the first scene accepted: its clip goes up on the lobby's monitor
  flag('hold-game', true);
  await button('이대로 쓰고 다음 장면').click();
  await button('■ 멈추기').waitFor();
  await text('답을 쓰는 중이에요').waitFor();
  await button('■ 멈추기').click();
  await button('이어서 만들기').waitFor({ timeout: 30000 });
  flag('hold-game', false);
  await button('로비로').click();
  await page.locator('#lb-clip:not([hidden])').waitFor({ timeout: 30000 });
  await lobby();
  await shot('lobby-python', await lobbyMarks());
  await openMonitor('play');
  await shot('monitor-python', { panel: page.locator('#lb-games'), play: page.locator('.g[data-do="play"]') });
  await closeMonitor();
}

// ---- part m: the two manuals. The pages are the ones build.mjs wrote (GUIDE_OUT, default web/public/guide). ----------
async function partM() {
  await page.route('**/guide/**', (route) => {
    const file = resolve(PAGES, decodeURIComponent(new URL(route.request().url()).pathname.split('/guide/')[1] || ''));
    return file.startsWith(PAGES) && existsSync(file) ? route.fulfill({ path: file }) : route.continue();
  });
  await toLobby(false);
  await act('manual').click();
  await sleep(3600);
  await page.locator('#lb-mnTalk.ready').waitFor({ timeout: 15000 });
  await shot('guide-star', { next: page.locator('#lb-mnNext'), back: page.locator('#lb-mnBack'), book: page.locator('#lb-mnBook'), close: page.locator('#lb-mnClose'),
    talk: page.locator('#lb-mnTalk'), count: page.locator('.mn-prog'), view: page.locator('#lb-mnShot') });
  await page.locator('#lb-mnBook').click();
  const sheet = page.locator('.ep-manual');
  await sheet.locator('.ep-manual-page img').waitFor();
  await sheet.locator('.ep-manual-chapters button').nth(3).click();   // "3 제작"
  await sheet.locator('.ep-manual-page img').evaluate((img) => img.complete || new Promise((r) => img.addEventListener('load', r, { once: true })));
  await shot('manual-sheet', { chips: sheet.locator('.ep-manual-chapters'), pdf: sheet.getByRole('button', { name: 'PDF로 열기' }),
    close: sheet.locator('.ep-manual-top .ep-btn'), prev: sheet.locator('.ep-manual-bottom button').first(), next: sheet.locator('.ep-manual-bottom button').last(),
    count: sheet.locator('.ep-manual-count'), sheet: sheet.locator('.ep-manual-page img') });
}

async function main() {
  const log = openSync(resolve(ROOT, 'server.log'), 'w');
  server = spawn(PYTHON, ['-X', 'utf8', '-B', resolve(HERE, 'serve.py'), '--repo', REPO, '--work', ROOT, '--session-file', SESSION],
    { cwd: HERE, windowsHide: true, stdio: ['ignore', log, log] });
  for (let i = 0; i < 300 && !existsSync(SESSION); i++) {
    if (server.exitCode !== null) throw Error('the practice server stopped: see server.log');
    await sleep(100);
  }
  session = JSON.parse(readFileSync(SESSION, 'utf8'));
  if (resolve(session.dataDirectory) !== DATA) throw Error('the server is not on the scratch data folder');
  // A sample WAV for lines that get a voice without TTS (a tone).
  const ffmpeg = spawnSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=330:sample_rate=48000:duration=2.2', resolve(CONTROL, 'sample-voice.wav')], { windowsHide: true });
  if (ffmpeg.status !== 0) throw Error('ffmpeg could not write the sample WAV');

  browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--autoplay-policy=no-user-gesture-required'] });
  const context = await browser.newContext({ viewport: VIEW, deviceScaleFactor: 2, locale: 'ko-KR', timezoneId: 'Asia/Seoul' });
  await context.addInitScript(() => {
    // The desktop shell's bridge (desktop/preload.cjs), so the screens look as they do in the app. A folder is "chosen"
    // only when the script put one in window.__pick; every other picker answers "nothing chosen".
    const nothing = async () => null;
    window.aionDesktop = { isDesktop: true, login: nothing, chooseFolder: async () => window.__pick || null, chooseFile: nothing, chooseVideo: nothing,
      chooseOAuthClient: nothing, openExternal: nothing, setDirty: () => undefined, notify: nothing };
    // [● 녹음] gets a quiet synthetic tone: no microphone or other device is opened.
    if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = async () => {
      const audio = new AudioContext();
      const out = audio.createMediaStreamDestination();
      const tone = audio.createOscillator();
      const gain = audio.createGain();
      gain.gain.value = 0.05;
      tone.frequency.value = 220;
      tone.connect(gain).connect(out);
      tone.start();
      return out.stream;
    };
  });
  page = await context.newPage();
  page.on('pageerror', (e) => warnings.push('page error: ' + e.message));
  page.on('dialog', (d) => d.accept());
  await page.goto(session.url);
  await { a: partA, b: partB, m: partM }[PART]();
}

async function stop() {
  // The server is asked to close itself; it is killed only if it does not (it is this script's own child).
  try {
    if (page) await page.evaluate(() => fetch('/api/shutdown', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })).catch(() => undefined);
  } catch { /* the page may be gone */ }
  await browser?.close().catch(() => undefined);
  for (let i = 0; i < 100 && server && server.exitCode === null; i++) await sleep(100);
  if (server && server.exitCode === null) server.kill();
}

let failed = null;
try {
  await main();
} catch (e) {
  failed = e;
  if (page) await page.screenshot({ path: resolve(ROOT, 'failure.png') }).catch(() => undefined);
}
await stop();
writeFileSync(resolve(WORK, `marks-${PART}.json`), JSON.stringify(marks, null, 1));
if (warnings.length) console.log('WARNINGS\n' + warnings.join('\n'));
if (failed) {
  console.error('FAILED after', Object.keys(marks).length, 'shots:', failed);
  process.exit(1);
}
console.log('done:', Object.keys(marks).length, 'shots');
