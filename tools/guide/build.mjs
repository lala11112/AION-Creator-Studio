// The manual the app opens (web/public/guide): pNN.jpg (2000x1414), guide.pdf (A4 landscape, real text), index.json.
//
//   node tools/guide/build.mjs
//
// What goes in: pages.mjs (what every page says and which picture it points at), the pictures and rectangles shoot.mjs
// left in the work folder (GUIDE_WORK, default tools/guide/work), assets/ (pictures that are not screenshots).
// What comes out: GUIDE_OUT (default web/public/guide). Pages of an older edition that are no longer listed are removed.
// GUIDE_DRAFT=1 puts a grey box where a picture or a rectangle is missing instead of stopping.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { CHAPTERS, DATE, EDITION, pages } from './pages.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, '../..');
const WORK = resolve(process.env.GUIDE_WORK || resolve(HERE, 'work'));
const OUT = resolve(process.env.GUIDE_OUT || resolve(REPO, 'web/public/guide'));
const SHOTS = resolve(WORK, 'shots'), CROPS = resolve(WORK, 'crops');
const DRAFT = process.env.GUIDE_DRAFT === '1';
const { chromium } = createRequire(resolve(REPO, 'web/package.json'))('@playwright/test');

const PAGE = { w: 1000, h: 707 };          // CSS px; x2 is the JPG, x1.1225 is A4 landscape
const BODY = { x: 44, y: 140, w: 912, h: 512 };
const WINDOW = [0, 0, 1440, 900];          // the app window the pictures were taken at (CSS px; the PNGs are x2)
const url = (file) => pathToFileURL(file).href;
const warnings = [], jobs = new Map();

const marks = {};
for (const part of ['a', 'b', 'm']) {
  const file = resolve(WORK, `marks-${part}.json`);
  if (existsSync(file)) Object.assign(marks, JSON.parse(readFileSync(file, 'utf8')));
}
rmSync(CROPS, { recursive: true, force: true });
mkdirSync(CROPS, { recursive: true });
mkdirSync(OUT, { recursive: true });

// ---- words -----------------------------------------------------------------------------------------------------------
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
/** Page text: a [button name] never breaks across lines; a line break is written as \n. */
const t = (s) => esc(s).replace(/\[[^\]\n]+\]/g, '<span class="k">$&</span>').replace(/\n/g, '<br>');
/** A callout's title: the button to press is marked with a highlighter when it is the thing to do. */
const title = (s, kind) => (kind === 'do' ? esc(s).replace(/\[[^\]\n]+\]/g, '<mark>$&</mark>') : t(s));

// ---- pictures --------------------------------------------------------------------------------------------------------
const union = (rects) => {
  const x = Math.min(...rects.map((r) => r[0])), y = Math.min(...rects.map((r) => r[1]));
  return [x, y, Math.max(...rects.map((r) => r[0] + r[2])) - x, Math.max(...rects.map((r) => r[1] + r[3])) - y];
};
const grow = ([x, y, w, h], pad) => {
  const [l, top, r, b] = Array.isArray(pad) ? pad : [pad, pad, pad, pad];
  return [x - l, y - top, w + l + r, h + top + b];
};
const inside = ([x, y, w, h], [bx, by, bw, bh] = WINDOW) => {
  const x0 = Math.max(bx, x), y0 = Math.max(by, y);
  return [x0, y0, Math.min(bx + bw, x + w) - x0, Math.min(by + bh, y + h) - y0];
};
/** A rectangle of a picture: a key shoot.mjs recorded, several keys (one rectangle around them), or four numbers. */
function rectOf(shot, target) {
  if (Array.isArray(target) && typeof target[0] === 'number') return target;
  const found = [].concat(target).map((key) => {
    const rect = marks[shot]?.[key];
    if (!rect) throw Error(`${shot}: no rectangle "${key}"`);
    return rect;
  });
  return union(found);
}
/** What part of the picture a page shows: 'full', a key (with a little room around it), { of: keys, pad }, or numbers. */
function cropOf(pic) {
  const crop = pic.crop ?? 'full';
  if (crop === 'full') return WINDOW;
  if (Array.isArray(crop)) return inside(crop);
  if (typeof crop === 'string') return inside(grow(rectOf(pic.shot, crop), pic.pad ?? 12));
  return inside(grow(rectOf(pic.shot, crop.of), crop.pad ?? 12));
}

/** A cut of a screenshot (or a whole file from assets/) as a JPEG of the size the page needs; made after the pages are laid out. */
function cut(source, crop, shown, scale) {
  const width = Math.min(Math.round(crop[2] * scale), Math.ceil(shown * 2.3 / 2) * 2);
  const name = `${source.replace(/[^A-Za-z0-9-]/g, '_')}-${crop.map(Math.round).join('_')}-${width}.jpg`;
  const file = resolve(CROPS, name);
  const [x, y, w, h] = crop.map((n) => Math.round(n * scale));
  jobs.set(file, ['-v', 'error', '-y', '-i', source.includes('.') ? resolve(HERE, 'assets', source) : resolve(SHOTS, `${source}.png`),
    '-vf', `crop=${w}:${h}:${x}:${y},scale=${width}:-2:flags=lanczos`, '-pix_fmt', 'yuvj444p', '-q:v', '2', file]);
  return url(file);
}
function sticker(name, shown) {
  const file = resolve(CROPS, `sticker-${name}-${shown}.png`);
  jobs.set(file, ['-v', 'error', '-y', '-i', resolve(REPO, 'web/public/mascot', `${name}-1.png`), '-vf', `scale=${Math.round(shown * 2.6)}:-2:flags=lanczos`, file]);
  return url(file);
}

const DOT = 20;
/** One framed picture, as large as its box allows, with the marks the callouts point at. */
function frame(pic, boxW, boxH) {
  let crop, source, scale;
  try {
    if (pic.image) {   // a file of assets/, whole: its own pixels are the coordinates
      crop = [0, 0, pic.size[0], pic.size[1]]; source = pic.image; scale = 1;
    } else {
      crop = cropOf(pic); source = pic.shot; scale = 2;
      if (!existsSync(resolve(SHOTS, `${pic.shot}.png`))) throw Error(`no picture "${pic.shot}"`);
    }
  } catch (e) {
    if (!DRAFT) throw e;
    warnings.push(e.message);
    const w = Math.min(boxW, boxH * 1.6);
    return { w, h: w / 1.6, html: `<div class="frame missing" style="width:${w}px;height:${w / 1.6}px">${esc(pic.shot || pic.image)}</div>` };
  }
  const k = Math.min(boxW / crop[2], boxH / crop[3], pic.most ?? 1.1);
  const w = Math.round(crop[2] * k * 10) / 10, h = Math.round(crop[3] * k * 10) / 10;
  let html = `<div class="frame" style="width:${w}px;height:${h}px"><img src="${cut(source, crop, w, scale)}" alt="">`;
  for (const [n, target, kind = 'do', anchor = 'r', pad = 4] of pic.marks || []) {
    let rect;
    try { rect = rectOf(pic.shot, target); } catch (e) { if (!DRAFT) throw e; warnings.push(e.message); continue; }
    const x1 = Math.max(2, (rect[0] - crop[0]) * k - pad), y1 = Math.max(2, (rect[1] - crop[1]) * k - pad);
    const x2 = Math.min(w - 2, (rect[0] + rect[2] - crop[0]) * k + pad), y2 = Math.min(h - 2, (rect[1] + rect[3] - crop[1]) * k + pad);
    if (x2 - x1 < 8 || y2 - y1 < 8) {
      const message = `${pic.shot}: mark ${n} ("${target}") is outside the part shown`;
      if (!DRAFT) throw Error(message);
      warnings.push(message);
      continue;
    }
    html += `<i class="mark ${kind}" style="left:${x1.toFixed(1)}px;top:${y1.toFixed(1)}px;width:${(x2 - x1).toFixed(1)}px;height:${(y2 - y1).toFixed(1)}px"></i>`;
    if (n === null) continue;
    const mx = (x1 + x2) / 2 - DOT / 2, my = (y1 + y2) / 2 - DOT / 2;
    const [dx, dy] = { r: [x2 + 4, my], l: [x1 - DOT - 4, my], t: [mx, y1 - DOT - 4], b: [mx, y2 + 4],
      tl: [x1 - DOT / 2, y1 - DOT / 2], tr: [x2 - DOT / 2, y1 - DOT / 2], bl: [x1 - DOT / 2, y2 - DOT / 2], br: [x2 - DOT / 2, y2 - DOT / 2],
      in: [x1 + 5, y1 + 5], inr: [x2 - DOT - 5, y1 + 5], inb: [x1 + 5, y2 - DOT - 5], inbr: [x2 - DOT - 5, y2 - DOT - 5] }[anchor];
    const left = Math.min(w - DOT + 7, Math.max(-7, dx)), top = Math.min(h - DOT + 7, Math.max(-7, dy));
    html += `<b class="num ${kind}" style="left:${left.toFixed(1)}px;top:${top.toFixed(1)}px">${n}</b>`;
  }
  return { w, h, html: html + '</div>' + (pic.cap ? `<p class="cap" style="width:${w}px">${t(pic.cap)}</p>` : '') };
}

// ---- the parts of a page ---------------------------------------------------------------------------------------------
const STEPS = ['주제', '줄거리', '제작', '목소리', '완성'];
const call = ([n, kind, name, text]) =>
  `<div class="call"><b class="num ${kind}">${n}</b><strong>${title(name, kind)}</strong>${text ? `<p>${t(text)}</p>` : ''}</div>`;
const note = (text) => (text ? `<div class="note"><img src="${sticker('00-face', 30)}" alt=""><p>${t(text)}</p></div>` : '');
const arrow = (way) => `<span class="arrow ${way}">${way === 'down' ? '↓' : '→'}</span>`;

/** Pictures on the left (one, or several from top to bottom), the callouts beside them. */
function side(p) {
  const gap = 28, n = p.pics.length, between = p.arrow === false ? 12 : 30;
  const boxW = p.picW ?? 600, all = (p.picH ?? 500) - (n - 1) * between;
  const shares = p.split ?? p.pics.map(() => 1 / n);
  const frames = p.pics.map((pic, i) => frame(pic, boxW, all * shares[i]));
  const joint = p.arrow === false ? `<span style="height:${between}px"></span>` : arrow('down');
  return `<div class="body side" style="gap:${gap}px"><div class="stack">${frames.map((f) => f.html).join(joint)}</div>` +
    `<div class="col">${(p.calls || []).map(call).join('')}${note(p.note)}</div></div>`;
}
/** Pictures in a row (one wide one, or two or three with an arrow between), the callouts in columns under them. */
function row(p) {
  const n = p.pics.length, between = p.arrow === false ? 22 : 46;
  const shares = p.split ?? p.pics.map(() => 1 / n);
  const frames = p.pics.map((pic, i) => frame(pic, (BODY.w - (n - 1) * between) * shares[i], p.picH ?? 300));
  const joint = p.arrow === false ? '' : arrow('right');
  const cols = p.cols ?? Math.min(4, (p.calls || []).length || 1);
  return `<div class="body rows"><div class="row" style="gap:${p.arrow === false ? between : 13}px">${frames.map((f) => `<div>${f.html}</div>`).join(joint)}</div>` +
    `<div class="grid" style="grid-template-columns:repeat(${cols},1fr)">${(p.calls || []).map(call).join('')}</div>${note(p.note)}</div>`;
}
function cover(p) {
  const shot = frame(p.pics[0], 470, 320);
  return `<span class="chip cover-chip">딸깍 PD</span><h1 class="cover-h">${esc(p.h)}</h1>` +
    `<p class="cover-1">${t(p.lead)}</p><p class="cover-2">${t(p.sub)}</p>` +
    `<div class="pills">${p.pills.map((s) => `<span>${t(s)}</span>`).join('')}</div>` +
    `<div class="tilt">${shot.html}</div><img class="cover-star" src="${sticker('01-hello', 190)}" alt="">` +
    `<p class="cover-fine">${t(p.fine)}</p>`;
}
function overview(p) {
  const cards = p.cards.map(([name, stickerName, me, app, time], i) =>
    `<div class="step-card"><img src="${sticker(stickerName, 62)}" alt=""><b class="big-num">${i + 1}</b><strong>${esc(name)}</strong>` +
    `<small>내가 하는 일</small><p class="me">${t(me)}</p><small>앱과 AI가 하는 일</small><p>${t(app)}</p><span class="time">${t(time)}</span></div>`).join('');
  return `<div class="body over"><div class="step-cards">${cards}</div>` +
    `<div class="legend"><strong>그림 읽는 법</strong><span><b class="num do">1</b>누를 차례인 곳</span><span><b class="num opt">2</b>필요할 때만 쓰는 곳</span>` +
    `<span><b class="num see">3</b>봐 둘 곳</span><em>${t(p.sum)}</em></div><p class="fine">${t(p.fine)}</p></div>`;
}
function prep(p) {
  const shot = frame(p.pics[0], 300, 250);
  return `<div class="body prep"><div class="prep-grid">${p.items.map(([name, text], i) =>
    `<div class="card"><b class="num do">${i + 1}</b><strong>${t(name)}</strong><p>${t(text)}</p></div>`).join('')}</div>` +
    `<div class="prep-side">${shot.html}<p class="cap">${t(p.cap)}</p>${note(p.note)}</div></div>`;
}
function sounds(p) {
  return `<div class="body sounds">${p.items.map(([name, text], i) =>
    `<div class="card tint${i % 4}"><span class="wave">♪</span><strong>${esc(name)}</strong><p>${t(text)}</p></div>`).join('')}</div>`;
}
function help(p) {
  return `<img class="corner-star" src="${sticker(p.sticker, 120)}" alt=""><div class="body help">${p.items.map(([q, a]) =>
    `<div class="card"><strong>${t(q)}</strong><p>${t(a)}</p></div>`).join('')}</div>`;
}
function facts(p) {
  return `<img class="corner-star big" src="${sticker(p.sticker, 190)}" alt=""><div class="body facts">${p.items.map(([name, text]) =>
    `<div class="card"><b class="tick">✓</b><strong>${t(name)}</strong><p>${t(text)}</p></div>`).join('')}</div>`;
}
const LAYOUTS = { side, row, cover, overview, prep, sounds, help, facts };

function sheet(p, index) {
  const steps = p.step === undefined ? '' : `<div class="steps">${STEPS.map((name, i) =>
    `<span class="${i + 1 < p.step ? 'done' : i + 1 === p.step ? 'now' : 'later'}">${i + 1} ${name}</span>`).join('')}</div>`;
  const head = p.layout === 'cover' ? '' : `<span class="chip">${esc(p.chip)}</span>${steps}<h1>${esc(p.h)}</h1><p class="lead">${t(p.lead)}</p>`;
  const foot = p.layout === 'cover' ? '' :
    `<div class="foot"><span>딸깍 PD 사용 가이드 · ${EDITION}판</span><span>${esc(p.foot ?? '그림은 연습 화면이에요')}</span><span>${index + 1} / ${pages.length}</span></div>`;
  return `<section class="pg" id="p${index + 1}">${head}${LAYOUTS[p.layout](p)}${foot}</section>`;
}

const CSS = `
@font-face { font-family: "Pretendard Variable"; font-weight: 45 920; src: url("${url(resolve(REPO, 'web/public/fonts/PretendardVariable.woff2'))}") format("woff2-variations"); }
@page { size: A4 landscape; margin: 0; }
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body { background: #fff; }
body { font-family: "Pretendard Variable", "Malgun Gothic", sans-serif; color: #23233f; word-break: keep-all; overflow-wrap: break-word;
  -webkit-font-smoothing: antialiased; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.pg { position: relative; width: ${PAGE.w}px; height: ${PAGE.h}px; overflow: hidden; break-after: page; break-inside: avoid;
  background: radial-gradient(560px 400px at 100% 0%, #dcf6ea 0%, rgba(220,246,234,0) 72%), radial-gradient(560px 400px at 0% 100%, #e8e0ff 0%, rgba(232,224,255,0) 72%), #fff8ee; }
.k { white-space: nowrap; }
.chip { position: absolute; left: 44px; top: 34px; height: 23px; padding: 0 12px; border-radius: 12px; background: #ffd93b; border: 1.6px solid #23233f;
  box-shadow: 2.5px 2.5px 0 #23233f; font-weight: 800; font-size: 12.5px; line-height: 20px; }
.steps { position: absolute; right: 44px; top: 36px; display: flex; gap: 6px; }
.steps span { height: 20px; padding: 0 10px; border-radius: 10px; font-size: 10.5px; font-weight: 700; line-height: 17.5px; border: 1.3px solid #23233f; background: #d9f5e8; }
.steps .now { background: #6c4df0; color: #fff; box-shadow: 2px 2px 0 #23233f; }
.steps .later { background: #fff; border-color: #dcd9e6; color: #9a98ab; }
h1 { position: absolute; left: 44px; top: 63px; font-size: 29px; font-weight: 800; letter-spacing: -0.6px; line-height: 1.2; }
.lead { position: absolute; left: 44px; top: 104px; right: 44px; font-size: 14.5px; color: #6b6a80; }
.foot { position: absolute; left: 44px; right: 44px; bottom: 19px; display: flex; justify-content: space-between; font-size: 9.5px; color: #a3a1b3; }
.foot span { flex: 1; } .foot span:nth-child(2) { text-align: center; } .foot span:nth-child(3) { text-align: right; }
.body { position: absolute; left: ${BODY.x}px; top: ${BODY.y}px; width: ${BODY.w}px; height: ${BODY.h}px; }

.frame { position: relative; box-sizing: content-box; flex: none; border: 1.6px solid #23233f; border-radius: 10px; box-shadow: 4px 4px 0 #23233f; background: #fff; }
.frame img { display: block; width: 100%; height: 100%; border-radius: 8.4px; }
.frame.missing { display: flex; align-items: center; justify-content: center; background: #ddd; color: #666; font-size: 12px; }
.mark { position: absolute; border-radius: 7px; border: 2px solid #ff3d7f; box-shadow: 0 0 0 1.5px rgba(255,255,255,.85); }
.mark.opt { border-width: 1.5px; }
.mark.see { border: 1.5px dashed #ff3d7f; }
.num { display: flex; align-items: center; justify-content: center; width: ${DOT}px; height: ${DOT}px; border-radius: 50%; flex: none;
  font-size: 11.5px; font-weight: 800; line-height: 1; background: #ff3d7f; color: #fff; border: 1.5px solid #ff3d7f; }
.num.opt { background: #fff; color: #ff3d7f; }
.num.see { background: #fff; color: #ff3d7f; border-style: dashed; }
.frame .num { position: absolute; box-shadow: 0 0 0 1.5px #fff; }
.cap { margin-top: 9px; font-size: 11px; color: #6b6a80; line-height: 1.45; }
.arrow { display: flex; align-items: center; justify-content: center; flex: none; align-self: center; width: 20px; height: 20px; border-radius: 50%;
  background: #23233f; color: #fff; font-size: 12px; font-weight: 800; line-height: 1; }
.arrow.down { margin: 5px 0 5px 40px; align-self: flex-start; }

.call { display: grid; grid-template-columns: ${DOT}px 1fr; column-gap: 10px; align-items: start; }
.call .num { margin-top: 1px; }
.call strong { font-size: 14.5px; font-weight: 800; line-height: 22px; letter-spacing: -0.2px; }
.call p { grid-column: 2; margin-top: 1px; font-size: 12px; color: #6b6a80; line-height: 1.5; }
mark { background: linear-gradient(transparent 52%, #ffe566 52%); color: inherit; white-space: nowrap; }
.note { position: relative; margin-top: 6px; padding: 10px 12px 10px 46px; min-height: 46px; border: 1.4px solid #23233f; border-radius: 12px; background: #fff3bf; }
.note img { position: absolute; left: 8px; top: 7px; width: 30px; height: 30px; }
.note p { font-size: 11.5px; line-height: 1.5; font-weight: 600; }

.side { display: flex; align-items: flex-start; }
.stack { display: flex; flex-direction: column; align-items: flex-start; flex: none; }
.col { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 13px; padding-top: 3px; }
.rows { display: flex; flex-direction: column; }
.row { display: flex; align-items: flex-start; }
.grid { display: grid; gap: 14px 22px; margin-top: 24px; }
.rows .note { margin-top: 16px; align-self: flex-start; max-width: 620px; }

/* the cover */
.cover-chip { left: 64px; top: 150px; height: 30px; padding: 0 16px; border-radius: 15px; font-size: 16px; line-height: 26px; }
.cover-h { left: 64px; top: 196px; font-size: 68px; letter-spacing: -2px; }
.cover-1 { position: absolute; left: 64px; top: 296px; width: 380px; font-size: 21px; font-weight: 800; line-height: 1.35; letter-spacing: -0.4px; }
.cover-2 { position: absolute; left: 64px; top: 362px; font-size: 15px; color: #6b6a80; }
.pills { position: absolute; left: 64px; top: 404px; width: 400px; display: flex; flex-wrap: wrap; gap: 8px; }
.pills span { padding: 5px 13px; border-radius: 15px; background: #fff; border: 1.4px solid #23233f; font-size: 12px; font-weight: 700; white-space: nowrap; }
.tilt { position: absolute; left: 478px; top: 150px; transform: rotate(2.4deg); }
.cover-star { position: absolute; left: 800px; top: 392px; width: 168px; }
.cover-fine { position: absolute; left: 64px; right: 64px; bottom: 34px; font-size: 10.5px; color: #8d8ba0; line-height: 1.5; }

/* the five steps at a glance */
.step-cards { display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; }
.step-card { position: relative; height: 336px; padding: 16px 14px 14px; border: 1.6px solid #23233f; border-radius: 14px; box-shadow: 4px 4px 0 #23233f; background: #fff; }
.step-card img { position: absolute; right: 8px; top: 8px; height: 62px; }
.big-num { display: flex; align-items: center; justify-content: center; width: 30px; height: 30px; border-radius: 50%; background: #6c4df0; color: #fff; font-size: 16px; font-weight: 800; }
.step-card strong { display: block; margin: 10px 0 18px; font-size: 21px; font-weight: 800; letter-spacing: -0.4px; }
.step-card small { display: block; margin-top: 11px; font-size: 10px; font-weight: 800; color: #6c4df0; }
.step-card p { margin-top: 3px; font-size: 12px; line-height: 1.45; color: #55546b; }
.step-card p.me { color: #23233f; font-weight: 700; }
.time { position: absolute; left: 14px; right: 14px; bottom: 13px; padding: 4px 6px; border-radius: 10px; background: #d9f5e8; font-size: 11px; font-weight: 700; text-align: center; }
.legend { display: flex; align-items: center; gap: 16px; margin-top: 30px; padding: 11px 16px; border-radius: 12px; background: rgba(255,255,255,.7); border: 1.3px solid #dcd9e6; font-size: 12px; }
.legend span { display: flex; align-items: center; gap: 6px; }
.legend em { margin-left: auto; font-style: normal; font-weight: 800; }
.fine { margin-top: 13px; font-size: 10.5px; color: #8d8ba0; line-height: 1.5; }

/* cards: before you start, the sounds, help, the four things */
.card { position: relative; border: 1.5px solid #23233f; border-radius: 13px; background: #fff; box-shadow: 3px 3px 0 #23233f; }
.card strong { display: block; font-size: 14.5px; font-weight: 800; letter-spacing: -0.2px; line-height: 1.35; }
.card p { margin-top: 4px; font-size: 12px; color: #6b6a80; line-height: 1.5; }
.prep { display: flex; gap: 30px; }
.prep-grid { flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 14px; align-content: start; }
.prep-grid .card { padding: 13px 14px 13px 46px; min-height: 104px; }
.prep-grid .num { position: absolute; left: 14px; top: 13px; }
.prep-side { width: 304px; flex: none; }
.prep-side .note { margin-top: 16px; }
.sounds { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; align-content: start; }
.sounds .card { padding: 16px 16px 14px; min-height: 152px; }
.sounds .wave { display: flex; align-items: center; justify-content: center; width: 30px; height: 30px; margin-bottom: 10px; border-radius: 50%; border: 1.4px solid #23233f; font-size: 15px; font-weight: 800; }
.sounds strong { font-size: 19px; }
.tint0 .wave { background: #d9f5e8; } .tint1 .wave { background: #ffe566; } .tint2 .wave { background: #ffd3e2; } .tint3 .wave { background: #e3dcff; }
.help { display: grid; grid-template-columns: 1fr 1fr; gap: 13px 16px; align-content: start; }
.help .card { padding: 12px 16px; min-height: 92px; }
.facts { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; align-content: start; width: 700px; }
.facts .card { padding: 18px 18px 18px 58px; min-height: 150px; }
.facts .card strong { font-size: 17px; }
.facts .card p { font-size: 13px; margin-top: 7px; }
.tick { position: absolute; left: 16px; top: 16px; display: flex; align-items: center; justify-content: center; width: 30px; height: 30px; border-radius: 50%; background: #6c4df0; color: #fff; font-size: 16px; }
.corner-star { position: absolute; right: 52px; top: 22px; width: 104px; }
.corner-star.big { right: 56px; top: 250px; width: 190px; }
`;

// ---- make ------------------------------------------------------------------------------------------------------------
const html = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>딸깍 PD 사용 가이드 (${EDITION}판 · ${DATE})</title><style>${CSS}</style></head>` +
  `<body>${pages.map(sheet).join('\n')}</body></html>`;
const source = resolve(WORK, 'guide.html');
writeFileSync(source, html);

const pending = [...jobs.values()];
await Promise.all(Array.from({ length: 6 }, async () => {
  for (let args = pending.pop(); args; args = pending.pop()) {
    await new Promise((done, fail) => {
      let said = '';
      const child = spawn('ffmpeg', args, { windowsHide: true });
      child.stderr.on('data', (d) => { said += d; });
      child.on('close', (code) => (code === 0 ? done() : fail(Error(`ffmpeg ${args.at(-1)}: ${said}`))));
    });
  }
}));

const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage({ viewport: { width: PAGE.w, height: PAGE.h }, deviceScaleFactor: 2 });
await page.goto(url(source));
await page.evaluate(() => document.fonts.ready);
await page.waitForFunction(() => [...document.images].every((img) => img.complete && img.naturalWidth > 0));
// A page whose words run past its own edge would be cut without a trace: say so.
const spills = await page.evaluate(() => [...document.querySelectorAll('.pg')].flatMap((pg) => {
  const edge = pg.getBoundingClientRect(), floor = edge.bottom - 44;
  const low = [...pg.querySelectorAll('.body *')].some((el) => { const r = el.getBoundingClientRect(); return r.height > 0 && (r.bottom > floor || r.right > edge.right - 20); });
  return low ? [pg.id] : [];
}));
for (const id of spills) warnings.push(`${id}: something runs past the page's body`);
const files = [];
for (let i = 0; i < pages.length; i++) {
  const file = `p${String(i + 1).padStart(2, '0')}.jpg`;
  await page.locator(`#p${i + 1}`).screenshot({ path: resolve(OUT, file), type: 'jpeg', quality: 90 });
  files.push(file);
}
await page.pdf({ path: resolve(OUT, 'guide.pdf'), format: 'A4', landscape: true, printBackground: true, scale: 1.1225, margin: { top: 0, right: 0, bottom: 0, left: 0 } });
await browser.close();

for (const old of readdirSync(OUT)) if (/^p\d+\.jpg$/.test(old) && !files.includes(old)) rmSync(resolve(OUT, old));
const pageOf = (key) => pages.findIndex((p) => p.key === key) + 1;
const index = { pdf: 'guide.pdf', pages: pages.map((p, i) => ({ file: files[i], title: p.title ?? p.h })),
  chapters: CHAPTERS.map(([key, label]) => ({ key, label, page: pageOf(key) })), starts: {} };
for (const [i, p] of pages.entries()) for (const step of p.starts || []) index.starts[step] = i + 1;
if (index.chapters.some((c) => c.page < 1)) throw Error('a chapter has no page: ' + index.chapters.filter((c) => c.page < 1).map((c) => c.key).join(', '));
writeFileSync(resolve(OUT, 'index.json'), JSON.stringify(index, null, 1) + '\n');

const size = (file) => (statSync(resolve(OUT, file)).size / 1048576).toFixed(1);
console.log(`${pages.length} pages, ${jobs.size} cuts -> ${OUT}  (guide.pdf ${size('guide.pdf')} MB)`);
if (warnings.length) console.log('WARNINGS\n' + warnings.join('\n'));
