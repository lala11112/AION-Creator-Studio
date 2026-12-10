import { memo, useEffect, useRef, useState } from "react";
import type { CSSProperties, FocusEvent, KeyboardEvent, PointerEvent } from "react";
import { mascotUrl, type Mood } from "./Mascot";
import {
  GROUND, HEARTS, HERO_HEIGHT, LANE_HEIGHT, bestAfter, clampHero, frameSeconds, moveHero, newGame, nextCheer, parseBest, resized, steer, step,
  type FallKind, type WaitGame as Round,
} from "./waitGameRules";
import "./waitgame.css";

// Kept like the lobby's sound switch (stage/kit.ts): the choice outlives the wait it was made in.
const OPEN_KEY = "ddk-waitgame";
const BEST_KEY = "ddk-waitgame-best";
const saved = (key: string) => {
  try { return localStorage.getItem(key); } catch { return null; /* storage is closed here */ }
};
const save = (key: string, value: string) => {
  try { localStorage.setItem(key, value); } catch { /* storage is closed here */ }
};

const ICON: Record<FallKind, string> = { star: "⭐", bonus: "🎬", bug: "🐛" };
const FACE: Record<FallKind, Mood> = { star: "heart", bonus: "celebrate", bug: "oops" };
const POP: Record<FallKind, string> = { star: "+1", bonus: "+3", bug: "아야!" };
// Seconds of the round's own clock (WaitGame.time).
const FACE_SECONDS = 0.45;
const POP_SECONDS = 0.7;
// A pointer reports less often than the screen draws; the run pose stays this long after the last move so it does not flicker.
const RUN_SECONDS = 0.16;
const CHEER_MS = 2400;
// A sticker that has not loaded yet would blink 별바람 away for a moment in the middle of a catch.
const STICKERS: Mood[] = ["hello", "run", "heart", "celebrate", "oops", "thumbsup", "tada"];
// The lane is drawn with the rules' own numbers, so what looks like a catch is one.
const SIZES = { "--wg-lane": `${LANE_HEIGHT}px`, "--wg-ground": `${GROUND}px`, "--wg-hero": `${HERO_HEIGHT}px` } as CSSProperties;

type Phase = "ready" | "playing" | "over";
type Pop = { id: number; x: number; text: string; bad: boolean; until: number };
/** What the frame loop and the input handlers share between two drawings. */
type Live = {
  round: Round; heroX: number; left: boolean; right: boolean; faceLeft: boolean; movedAt: number;
  face: Mood; faceUntil: number; pops: Pop[]; popId: number;
};
type View = { round: Round; mood: Mood; flip: boolean; pops: Pop[] };

const fresh = (width: number): Live => {
  const round = newGame(width);
  return { round, heroX: round.heroX, left: false, right: false, faceLeft: false, movedAt: -1, face: "hello", faceUntil: 0, pops: [], popId: 0 };
};
const shown = (live: Live): View => {
  const { time } = live.round;
  const mood = time < live.faceUntil ? live.face : time - live.movedAt < RUN_SECONDS ? "run" : "hello";
  // Only the run sticker looks to a side (the right); the others face the player.
  return { round: live.round, mood, flip: mood === "run" && live.faceLeft, pops: live.pops };
};

/** 별 받기: something to do during an AI wait. It never starts by itself: one quiet line under the progress card
 *  offers it, and whether it was left open is remembered for the next wait. */
function WaitGame() {
  const [open, setOpen] = useState(() => saved(OPEN_KEY) === "on");
  const show = (on: boolean) => {
    setOpen(on);
    save(OPEN_KEY, on ? "on" : "off");
  };
  if (!open) return <button type="button" className="ep-link ep-wg-offer" onClick={() => show(true)}>기다리는 동안 별 받기 한 판 할까요?</button>;
  return <Board onFold={() => show(false)} />;
}
// The progress card draws itself again twice a second for its clock; the game has nothing to do with that.
export default memo(WaitGame);

function Board({ onFold }: { onFold: () => void }) {
  const lane = useRef<HTMLDivElement>(null);
  // One object for the board's whole life, refilled in place for each round, so no handler holds an old one.
  const box = useRef<Live | null>(null);
  if (!box.current) box.current = fresh(0);
  const live = box.current;
  const [phase, setPhase] = useState<Phase>("ready");
  const [view, setView] = useState<View>(() => shown(live));
  const [best, setBest] = useState(() => parseBest(saved(BEST_KEY)));
  const bestNow = useRef(best);
  const [record, setRecord] = useState(false);
  const [cheer, setCheer] = useState<string | null>(null);
  const [hops, setHops] = useState(0);
  const cheerTimer = useRef(0);
  // Remembered after its bubble is gone, so the next click still says something else.
  const lastCheer = useRef("");

  useEffect(() => {
    for (const mood of STICKERS) new Image().src = mascotUrl(mood);
    // The job can finish and take the card away at any moment, also while a cheer is on the screen.
    return () => window.clearTimeout(cheerTimer.current);
  }, []);

  useEffect(() => {
    const el = lane.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      live.round = resized(live.round, el.clientWidth);
      live.heroX = clampHero(live.heroX, live.round.width);
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [live]);

  const finish = (score: number) => {
    const after = bestAfter(bestNow.current, score);
    bestNow.current = after.best;
    if (after.isNew) save(BEST_KEY, String(after.best));
    setBest(after.best);
    setRecord(after.isNew);
    setPhase("over");
  };

  useEffect(() => {
    if (phase !== "playing") return;
    let raf = 0;
    let last = 0;
    const frame = (now: number) => {
      const dt = frameSeconds(last, now);
      last = now;
      const before = live.round.heroX;
      const direction = Number(live.right) - Number(live.left);
      if (direction) live.heroX = moveHero(live.heroX, direction, dt, live.round.width);
      const { state, events } = step(live.round, dt, live.heroX, Math.random);
      live.round = state;
      if (Math.abs(state.heroX - before) > 0.5) {
        live.faceLeft = state.heroX < before;
        live.movedAt = state.time;
      }
      for (const event of events) {
        if (event.type !== "catch") continue;
        live.face = FACE[event.kind];
        live.faceUntil = state.time + FACE_SECONDS;
        live.pops = [...live.pops, { id: ++live.popId, x: state.heroX, text: POP[event.kind], bad: event.kind === "bug", until: state.time + POP_SECONDS }];
      }
      if (live.pops.some((pop) => pop.until <= state.time)) live.pops = live.pops.filter((pop) => pop.until > state.time);
      setView(shown(live));
      if (state.over) return finish(state.score);
      raf = requestAnimationFrame(frame);
    };
    // A hidden tab gets no frames; the round waits, and the first frame back counts no time (last = 0).
    const run = () => {
      cancelAnimationFrame(raf);
      last = 0;
      raf = document.hidden ? 0 : requestAnimationFrame(frame);
    };
    document.addEventListener("visibilitychange", run);
    run();
    return () => {
      cancelAnimationFrame(raf);
      document.removeEventListener("visibilitychange", run);
    };
    // finish is left out on purpose: it only touches refs and setters, so the one from the render that started the
    // round is good for all of it, and the loop must not restart on every drawing.
  }, [phase, live]);

  const start = () => {
    window.clearTimeout(cheerTimer.current);
    setCheer(null);
    Object.assign(live, fresh(lane.current?.clientWidth ?? 0));
    setView(shown(live));
    setRecord(false);
    setPhase("playing");
    // The button that was pressed leaves with its panel; the lane takes the focus, so the arrow keys work at once.
    lane.current?.focus({ preventScroll: true });
  };

  const sayCheer = () => {
    window.clearTimeout(cheerTimer.current);
    lastCheer.current = nextCheer(lastCheer.current, Math.random());
    setCheer(lastCheer.current);
    setHops((n) => n + 1);
    cheerTimer.current = window.setTimeout(() => setCheer(null), CHEER_MS);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    // Ctrl+A, Alt+← and the like belong to the browser.
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    const target = e.target as HTMLElement;
    // Nothing in the lane takes typing today; if something ever does, its letters must not steer the game.
    if (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)) return;
    const direction = steer(e.key, e.code);
    // A focused button inside the lane (시작하기, 별바람) presses itself; only the lane's own focus starts a round.
    const press = (e.key === " " || e.key === "Enter") && target === e.currentTarget;
    if (!direction && !press) return;
    // The lane owns these keys while it has the focus: the page must not scroll and no screen behind may turn a page.
    e.preventDefault();
    e.stopPropagation();
    if (direction < 0) live.left = true;
    else if (direction > 0) live.right = true;
    else if (phase !== "playing" && !e.repeat) start();
  };
  const onKeyUp = (e: KeyboardEvent<HTMLDivElement>) => {
    const direction = steer(e.key, e.code);
    if (direction < 0) live.left = false;
    else if (direction > 0) live.right = false;
  };
  // The key-up of a held key goes wherever the focus went; without this 별바람 would keep running.
  const onBlur = (e: FocusEvent<HTMLDivElement>) => {
    if (e.currentTarget.contains(e.relatedTarget)) return;
    live.left = false;
    live.right = false;
  };
  const onPointer = (e: PointerEvent<HTMLDivElement>) => {
    if (phase !== "playing") return;
    const el = e.currentTarget;
    const rect = el.getBoundingClientRect();
    if (!rect.width) return;
    // The stage is scaled to the window (stage.css .fit), so screen pixels are not the lane's pixels.
    const x = (e.clientX - rect.left) * (el.offsetWidth / rect.width) - el.clientLeft;
    live.heroX = clampHero(x, live.round.width);
  };

  const { round, mood, flip, pops } = view;
  const playing = phase === "playing";
  return (
    <div className="ep-wg" style={SIZES}>
      <div className="ep-wg-bar">
        <strong>별 받기</strong>
        <span className="ep-wg-score">⭐ {round.score}</span>
        <span role="img" aria-label={`남은 하트 ${round.hearts}개`}>{"❤️".repeat(round.hearts)}{"🤍".repeat(HEARTS - round.hearts)}</span>
        <span className="ep-wg-best">최고 {best}</span>
        <button type="button" className="ep-link ep-wg-fold" onClick={onFold}>접기</button>
      </div>
      <div ref={lane} className={`ep-wg-lane${playing ? " ep-wg-playing" : ""}`} tabIndex={0} role="group"
        aria-label="별 받기 놀이예요. 왼쪽, 오른쪽 화살표 키로 움직여요"
        onKeyDown={onKeyDown} onKeyUp={onKeyUp} onBlur={onBlur} onPointerMove={onPointer} onPointerDown={onPointer}>
        <span className="ep-wg-cloud ep-wg-cloud-a" aria-hidden="true">☁️</span>
        <span className="ep-wg-cloud ep-wg-cloud-b" aria-hidden="true">☁️</span>
        <div className="ep-wg-ground" />
        {playing ? (
          <>
            {round.fallers.map((f) => (
              <span key={f.id} className="ep-wg-fall" style={{ transform: `translate(${f.x}px, ${f.y}px)` }} aria-hidden="true">{ICON[f.kind]}</span>
            ))}
            <img className={`ep-wg-hero${mood === "run" ? " ep-wg-run" : ""}${flip ? " ep-wg-flip" : ""}`} src={mascotUrl(mood)} alt="" draggable={false}
              style={{ left: round.heroX }} />
            {pops.map((pop) => (
              <span key={pop.id} className={`ep-wg-pop${pop.bad ? " ep-wg-bad" : ""}`} style={{ left: pop.x }} aria-hidden="true">{pop.text}</span>
            ))}
          </>
        ) : (
          <div className="ep-wg-rest">
            <button type="button" className="ep-wg-star" onClick={sayCheer} aria-label="별바람에게 응원 듣기">
              {cheer && <span className="ep-wg-bubble">{cheer}</span>}
              {/* A new key for each click, so the hop plays again from its start. */}
              <img key={hops} className={`ep-wg-rest-hero${cheer ? " ep-wg-hop" : ""}`} src={mascotUrl(phase === "ready" ? "hello" : record ? "tada" : "thumbsup")}
                alt="" draggable={false} />
            </button>
            {phase === "ready" ? (
              <div className="ep-wg-panel">
                <strong>별을 받아 볼까요?</strong>
                <span>⭐ +1 · 🎬 +3 · 🐛는 피해요</span>
                <span className="ep-muted">마우스나 ← → 키로 움직여요</span>
                <button type="button" className="ep-btn ep-wg-go" onClick={start}>시작하기</button>
              </div>
            ) : (
              <div className="ep-wg-panel">
                <strong>게임 끝</strong>
                <span>이번 {round.score}점 · 최고 {best}점</span>
                {record && <span className="ep-wg-record">새 최고 점수예요!</span>}
                <button type="button" className="ep-btn ep-wg-go" onClick={start}>한 판 더</button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
