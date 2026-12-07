// The guide ("설명서"): 별바람 walks over the app's real screens and points at what to press.
import { Star, again, calm, clamp, play, type Pose } from "./kit";
import { TOUR, TABS, WHERE, type Stop } from "./tour";

const VIEW = { x: 59, y: 189, w: 960, h: 600 };            // the window's view of the screen, in stage pixels
const PODIUM = [1235, 778];                                 // the spot under 별바람's feet when nothing is pointed at
const TIP = { pointside: [-86, -142], pointing: [-81, -211] };   // the fingertip, measured from the spot under the feet
const shot = (name: string) => `/stage/shots/app-${name}.webp`;
const esc = (t: string) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;");
type Rect = { x: number; y: number; w: number; h: number };

export type Guide = {
  /** The scene is on screen: start (or go on) after `wait` ms. */
  enter(wait: number): void;
  leave(): void;
  /** The next line; false at the very end. */
  advance(): boolean;
  back(): void;
  rewind(): void;
  destroy(): void;
};

/** `stage` is the lobby's board; `drop` puts a short-lived piece on it; `shown` says whether the guide is the scene on screen. */
export function mountGuide(stage: HTMLElement, o: {
  later: (ms: number, f: () => void) => number;
  drop: (cls: string, x: number, y: number, ms: number) => HTMLElement;
  shown: () => boolean;
  /** The last line was read. */
  finish: () => void;
}): Guide {
  const $ = <T extends HTMLElement = HTMLElement>(sel: string) => stage.querySelector<T>(sel)!;
  const guide = Star($("#lb-guide"), "hello");
  const steps = $("#lb-mnSteps"), actor = $("#lb-mnActor"), pan = $("#lb-mnPan"), dim = $("#lb-mnDim"), ring = $("#lb-mnRing"), where = $("#lb-mnWhere");
  const shotEls = [$<HTMLImageElement>("#lb-mnImgA"), $<HTMLImageElement>("#lb-mnImgB")];
  const talk = $("#lb-mnTalk"), textEl = $("#lb-mnText"), sayEl = $("#lb-mnSay"), backBtn = $<HTMLButtonElement>("#lb-mnBack"), nextBtn = $("#lb-mnNext");
  steps.insertAdjacentHTML("afterbegin", TABS.map((t, i) => `<button data-part="${i}" data-hover="pop1">${t}</button>`).join(""));
  const tabs = [...steps.querySelectorAll<HTMLElement>("[data-part]")];
  let at = 0, typing = 0, shotNow = "", shotOn = 0, spot: Rect | null = null, warmed = false;

  // Where the screen has to sit so that the box is in a good place, and where the box then is inside the view.
  function frameFor(s: Stop) {
    const k = (VIEW.w / 1440) * (s.zoom ?? 1);
    let tx = 0, ty = 0, rect: Rect | null = null;
    if (s.box) {
      const [bx, by, bw, bh] = s.box;
      const fx = s.stand === "l" ? 0.66 : s.stand === "r" ? 0.34 : 0.5, fy = s.stand === "up" ? 0.2 : 0.5;
      tx = clamp(VIEW.w * fx - (bx + bw / 2) * k, VIEW.w - 1440 * k, 0);
      ty = clamp(VIEW.h * fy - (by + bh / 2) * k, VIEW.h - 900 * k, 0);
      rect = { x: bx * k + tx - 6, y: by * k + ty - 6, w: bw * k + 12, h: Math.min(bh * k + 12, VIEW.h - (by * k + ty) + 2) };
    }
    return { k, tx, ty, rect };
  }
  // Where 별바람 stands for it: the fingertip ends up next to the box. The bubble sits above the head, or beside it when there is no room.
  function standFor(s: Stop, rect: Rect | null): { x: number; y: number; pose: Pose; flip: boolean; side: string } {
    if (!rect || s.stand === "home") return { x: PODIUM[0], y: PODIUM[1], pose: s.pose ?? "pointside", flip: false, side: "" };
    const X = VIEW.x + rect.x, Y = VIEW.y + rect.y;
    let x: number, y: number, pose: Pose = "pointside", flip = false;
    if (s.stand === "r") {
      x = X + rect.w + 16 - TIP.pointside[0];
      y = Y + rect.h / 2 - TIP.pointside[1];
    } else if (s.stand === "l") {
      flip = true;
      x = X - 16 + TIP.pointside[0];
      y = Y + rect.h / 2 - TIP.pointside[1];
    } else {
      pose = "pointing";   // below it, far enough that the head does not cover it
      x = X + rect.w * 0.56 - TIP.pointing[0];
      y = Y + rect.h + 336;
    }
    x = clamp(x, 150, 1290);
    y = clamp(y, 430, 806);
    let side = "";
    if (s.stand === "up" || y - 326 < 270) {
      side = flip || x > 970 ? "say-l" : "say-r";
      if (side === "say-l" ? x - 442 < 24 : x + 442 > 1416) side = "say-d";   // no room beside either: under the feet
    }
    return { x, y, pose, flip, side };
  }
  function showShot(name: string) {
    if (name === shotNow) return;
    shotNow = name;
    const next = shotEls[1 - shotOn];
    next.src = shot(name);
    shotEls[shotOn].classList.remove("on");
    next.classList.add("on");
    shotOn = 1 - shotOn;
    where.textContent = WHERE[name] ?? "";
    again(where, "swap");
  }
  function endLine() {
    clearInterval(typing);
    typing = 0;
    textEl.querySelectorAll(".ch").forEach((c) => c.classList.add("on"));
    guide.root.classList.remove("talk");
    talk.classList.add("ready");
    if (spot && !calm) {   // "press here"
      const x = VIEW.x + spot.x + spot.w / 2, y = VIEW.y + spot.y + spot.h / 2;
      o.drop("mn-tap", x, y, 720);
      o.later(260, () => { if (o.shown()) o.drop("mn-tap", x, y, 720); });
      play("pop1");
    }
  }
  function open(n: number, instant = false) {
    at = clamp(n, 0, TOUR.length - 1);
    const s = TOUR[at];
    tabs.forEach((t, i) => {
      t.classList.toggle("on", i === s.tab);
      t.classList.toggle("done", i < s.tab);
      if (i === s.tab) t.setAttribute("aria-current", "step"); else t.removeAttribute("aria-current");
    });
    showShot(s.shot);
    const f = frameFor(s);
    pan.style.transform = `translate(${f.tx.toFixed(1)}px,${f.ty.toFixed(1)}px) scale(${f.k.toFixed(4)})`;
    for (const el of [dim, ring]) {
      el.classList.toggle("on", !!f.rect);
      if (f.rect) {
        el.style.left = `${f.rect.x.toFixed(1)}px`;
        el.style.top = `${f.rect.y.toFixed(1)}px`;
        el.style.width = `${f.rect.w.toFixed(1)}px`;
        el.style.height = `${f.rect.h.toFixed(1)}px`;
      }
    }
    spot = s.tap ? f.rect : null;
    const p = standFor(s, f.rect);
    actor.style.transform = `translate(${p.x.toFixed(0)}px,${p.y.toFixed(0)}px)`;
    actor.classList.remove("say-r", "say-l", "say-d");
    if (p.side) actor.classList.add(p.side);
    if (!calm && !instant) again(actor, "walk");
    guide.setBase(p.pose, p.flip);
    // every character is its own piece, so the line breaks stay put while the line is typed out; [buttons] are marked
    textEl.innerHTML = s.line.split(/(\[[^\]]+\])/).map((bit) => {
      const chars = [...bit].map((ch) => `<span class="ch">${esc(ch)}</span>`).join("");
      return bit[0] === "[" ? `<mark>${chars}</mark>` : chars;
    }).join("");
    sayEl.textContent = s.line;
    $("#lb-mnCount").textContent = `${at + 1} / ${TOUR.length}`;
    $("#lb-mnBar").style.width = `${(((at + 1) / TOUR.length) * 100).toFixed(1)}%`;
    backBtn.disabled = at === 0;
    nextBtn.querySelector("span")!.textContent = at === TOUR.length - 1 ? "로비로 돌아가기" : "다음";
    clearInterval(typing);
    typing = 0;
    talk.classList.remove("ready");
    if (instant || calm) return endLine();
    const chars = [...textEl.querySelectorAll(".ch")];
    let shown = -14;   // 별바람 walks over first, then talks
    guide.root.classList.add("talk");
    typing = window.setInterval(() => {
      for (let k = 0; k < 2 && shown < chars.length; k++) {
        if (shown >= 0) chars[shown].classList.add("on");
        shown++;
      }
      if (shown >= chars.length) endLine();
    }, 34);
  }
  function advance() {
    if (typing) {
      endLine();
      return true;
    }
    if (at >= TOUR.length - 1) {
      o.finish();
      return false;
    }
    play("pop1");
    open(at + 1);
    return true;
  }
  function back() {
    if (at <= 0) return;
    play("pop1");
    open(at - 1, true);
  }
  talk.addEventListener("click", advance);
  nextBtn.addEventListener("click", advance);
  backBtn.addEventListener("click", back);
  tabs.forEach((t, i) => t.addEventListener("click", () => {
    play("pop2");
    open(TOUR.findIndex((s) => s.tab === i));
  }));
  return {
    enter(wait) {
      if (!warmed) {
        warmed = true;
        for (const name of new Set(TOUR.map((s) => s.shot))) new Image().src = shot(name);
      }
      guide.wake();
      guide.warm(["pointside", "pointing"]);
      o.later(wait, () => { if (o.shown()) open(at); });
    },
    leave() {
      clearInterval(typing);
      typing = 0;
      guide.rest();
    },
    advance,
    back,
    rewind() { at = 0; },
    destroy() {
      clearInterval(typing);
      guide.destroy();
    },
  };
}
