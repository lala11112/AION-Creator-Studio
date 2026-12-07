// "딸깍!": the cut between screens. One overlay over the whole window, shared by the lobby and the work screen, so the
// screen under it can be swapped while it is covered.
import { Star, burst, calm, play } from "./kit";

const HTML = `
<i class="ck-band b1"></i><i class="ck-band b2"></i><i class="ck-band b3"></i>
<div class="ck-stage">
  <i class="ck-burst"></i><i class="ck-dots"></i>
  <i class="ck-film top"></i><i class="ck-film bottom"></i>
  <i class="ck-zap"></i><i class="ck-ring"></i><i class="ck-ring r2"></i>
  <div class="star ck-star" data-pose="celebrate"><div class="star-move"><div class="star-body"></div></div></div>
  <div class="ck-board">
    <div class="ck-slate">
      <p><small>작품</small><b class="ck-title">나의 게임 개발 기록</b></p>
      <p class="tri"><span><small>장면</small><b>1</b></span><span><small>컷</small><b>1</b></span><span><small>테이크</small><b>1</b></span></p>
      <p><small>PD</small><b>별바람</b></p>
    </div>
    <i class="ck-base"></i><i class="ck-arm"></i>
  </div>
  <div class="ck-word"><b>딸</b><b>깍</b><b>!</b></div>
  <span class="ck-tag">레디~ 액션! 기록을 시작해요</span>
  <i class="ck-flash"></i>
</div>
<i class="ck-rim"></i>`;

export type CutSteps = {
  /** The bands hide the whole window. */
  covered?: () => void;
  /** The board snaps: swap the screen here. */
  mid: () => void;
  /** The new screen is fully in view. */
  done?: () => void;
  /** Where the hole opens: around 별바람 in the lobby (the default), or on the work screen. */
  at?: "lobby" | "work";
  /** The name on the slate. */
  title?: string;
};
export type Cut = {
  /** The long cut: bands, a clapperboard that snaps shut, "딸깍!", then a hole opens on the new screen. */
  long(steps: CutSteps): void;
  /** The short one, for going back: the bands just pass. */
  quick(mid: () => void, done?: () => void): void;
  readonly busy: boolean;
  destroy(): void;
};

/** `el` is the overlay (class "clack") inside `fitEl`, the scaled window; --in on `fitEl` is how long a new screen waits
 *  before it moves in, so its entrance starts as the cut opens. */
export function mountCut(el: HTMLElement, fitEl: HTMLElement): Cut {
  el.innerHTML = HTML;
  const board = el.querySelector<HTMLElement>(".ck-stage")!;
  const title = el.querySelector<HTMLElement>(".ck-title")!;
  const star = Star(el.querySelector<HTMLElement>(".ck-star")!, "celebrate");
  {
    // stars that fly out of the snap
    const flash = el.querySelector(".ck-flash")!, tints = ["#fff", "var(--sun)", "var(--pink)"];
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2 + 0.3, far = 250 + (i % 3) * 90;
      const s = document.createElement("i");
      s.className = "ck-spark";
      s.style.cssText = `left:637px;top:311px;--dx:${(Math.cos(a) * far).toFixed(0)}px;--dy:${(Math.sin(a) * far).toFixed(0)}px;background:${tints[i % 3]};animation-delay:${
        (1 + (i % 4) * 0.03).toFixed(2)}s`;
      flash.parentNode!.insertBefore(s, flash);
    }
  }
  let busy = false;
  let alive = true;
  const timers = new Set<number>();
  const later = (ms: number, f: () => void) => {
    const id = window.setTimeout(() => {
      timers.delete(id);
      if (alive) f();
    }, ms);
    timers.add(id);
  };
  const setIn = (ms: number) => fitEl.style.setProperty("--in", `${ms / 1000}s`);
  const reset = () => {
    el.className = "clack";
    void el.offsetWidth;
  };
  return {
    get busy() { return busy; },
    long(o) {
      if (calm) {
        setIn(0);
        o.covered?.();
        o.mid();
        o.done?.();
        return;
      }
      busy = true;
      reset();
      el.dataset.at = o.at ?? "lobby";
      if (o.title) title.textContent = o.title;
      play("whoosh1");
      setIn(750);
      el.classList.add("go");
      star.wake();
      later(520, () => o.covered?.());
      later(720, () => play("pop2"));
      later(1000, () => {
        o.mid();
        play("click");
        burst(board, 660, 334, 44);
      });
      later(1130, () => play("success"));
      later(1700, () => play("sparkle"));
      later(2460, () => {
        el.classList.remove("go");
        star.rest();
        busy = false;
        o.done?.();
      });
    },
    quick(mid, done) {
      if (calm) {
        setIn(0);
        mid();
        done?.();
        return;
      }
      busy = true;
      reset();
      play("whoosh1");
      setIn(300);
      el.classList.add("quick");
      later(400, () => {
        mid();
        play("pop2");
      });
      later(980, () => {
        el.classList.remove("quick");
        busy = false;
        done?.();
      });
    },
    destroy() {
      alive = false;
      timers.forEach((id) => clearTimeout(id));
      star.rest();
      el.innerHTML = "";
    },
  };
}
