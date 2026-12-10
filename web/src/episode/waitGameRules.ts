/** 별 받기, the little catching game offered under an AI wait (WaitGame.tsx). Everything here is plain numbers in the
 *  lane's own pixels (x from the left edge, y downward from the top), so a round can be played in a test. */

export type FallKind = "star" | "bonus" | "bug";
export type Faller = { id: number; kind: FallKind; x: number; y: number };
export type WaitGame = {
  width: number;
  heroX: number;
  fallers: Faller[];
  score: number;
  hearts: number;
  over: boolean;
  /** Seconds played; the screen times its "+1" pops and the hero's faces on it, so it needs no timers of its own. */
  time: number;
  /** Seconds until the next thing falls. */
  spawnIn: number;
  nextId: number;
};
export type WaitEvent = { type: "catch"; kind: FallKind; x: number; points: number } | { type: "over"; score: number };

// The screen draws with the same numbers (WaitGame.tsx hands them to waitgame.css), so a catch looks like one.
export const LANE_HEIGHT = 160;
export const GROUND = 14;
export const HERO_HEIGHT = 56;
/** Half the sticker's width at that height, near enough for every pose that stands in the lane. */
export const HERO_HALF = 20;
export const FALLER_HALF = 13;
export const HEARTS = 3;
export const POINTS: Record<FallKind, number> = { star: 1, bonus: 3, bug: 0 };
/** A lane narrower than this has no room to dodge; a card that small is treated as this wide. */
export const MIN_WIDTH = 160;
/** Lane pixels a second while a key is held: the widest card is crossed in about two seconds. */
export const HERO_SPEED = 560;
/** A frame never counts for more than this, so a stutter cannot carry a star through the hero. */
export const MAX_FRAME = 0.05;

// A faller is caught while its middle is between the hero's hair and its shoes.
const CATCH_TOP = LANE_HEIGHT - GROUND - HERO_HEIGHT + 6;
const CATCH_BOTTOM = LANE_HEIGHT - GROUND - 8;
// How far to the side a catch still counts. A bug has to really touch: brushing past one should not cost a heart.
const REACH: Record<FallKind, number> = { star: HERO_HALF + 10, bonus: HERO_HALF + 10, bug: HERO_HALF + 2 };
const SPAWN_MARGIN = 18;
const FIRST_SPAWN = 0.6;
const BUG_SHARE = 0.24;
const BONUS_SHARE = 0.1;

export function newGame(width: number): WaitGame {
  const lane = laneWidth(width);
  return { width: lane, heroX: lane / 2, fallers: [], score: 0, hearts: HEARTS, over: false, time: 0, spawnIn: FIRST_SPAWN, nextId: 1 };
}

const laneWidth = (width: number) => (Number.isFinite(width) ? Math.max(MIN_WIDTH, width) : MIN_WIDTH);

/** The hero's middle, kept where the whole sticker stays inside the lane. */
export function clampHero(x: number, width: number) {
  if (!Number.isFinite(x)) return width / 2;
  return Math.min(width - HERO_HALF, Math.max(HERO_HALF, x));
}

/** A held key: direction -1 (left), 1 (right) or 0. */
export const moveHero = (x: number, direction: number, dtSeconds: number, width: number) =>
  clampHero(x + Math.sign(direction) * HERO_SPEED * Math.max(0, dtSeconds), width);

/** Which way a key steers: -1, 1, or 0 for any other key. A and D are read by their place on the keyboard (code),
 *  because with the Korean keyboard on, the key itself arrives as ㅁ or ㅇ. */
export function steer(key: string, code = "") {
  if (key === "ArrowLeft" || code === "KeyA") return -1;
  if (key === "ArrowRight" || code === "KeyD") return 1;
  return 0;
}

/** Lane pixels a second. It grows a little with the score and then stays; the bonus drops faster than the rest. */
export function fallSpeed(score: number, kind: FallKind = "star") {
  const base = Math.min(230, 85 + 3 * Math.max(0, score));
  return kind === "bonus" ? base * 1.3 : base;
}

/** Seconds between two fallers: shorter as the score grows, and never quite regular (roll is 0–1; 0.5 is the middle). */
export function spawnGap(score: number, roll = 0.5) {
  return Math.max(0.4, 0.95 - 0.01 * Math.max(0, score)) * (0.8 + 0.4 * roll);
}

export function kindFor(roll: number): FallKind {
  if (roll < BUG_SHARE) return "bug";
  return roll < BUG_SHARE + BONUS_SHARE ? "bonus" : "star";
}

/** Seconds between two animation frames (their millisecond stamps), clamped; 0 for the first frame after a start or
 *  a pause, which has no frame before it to measure from. */
export function frameSeconds(lastMs: number, nowMs: number) {
  if (!lastMs) return 0;
  return Math.min(MAX_FRAME, Math.max(0, (nowMs - lastMs) / 1000));
}

/** The card changed its width mid-round: everything stays inside the new lane. */
export function resized(state: WaitGame, width: number): WaitGame {
  const lane = laneWidth(width);
  if (lane === state.width) return state;
  const inside = (x: number) => Math.min(lane - SPAWN_MARGIN, Math.max(SPAWN_MARGIN, x));
  return { ...state, width: lane, heroX: clampHero(state.heroX, lane), fallers: state.fallers.map((f) => ({ ...f, x: inside(f.x) })) };
}

/** One frame: the hero goes to heroX, everything falls, what reaches the hero is caught, and new things appear.
 *  A star or bonus that is missed just falls through; only a caught bug costs a heart. A finished round never
 *  changes again (the same state comes back). `random` gives 0–1 and is asked three times for each new faller:
 *  what it is, where it falls, and how long until the next one. */
export function step(state: WaitGame, dtSeconds: number, heroX: number, random: () => number): { state: WaitGame; events: WaitEvent[] } {
  if (state.over) return { state, events: [] };
  const dt = Number.isFinite(dtSeconds) ? Math.max(0, dtSeconds) : 0;
  const hero = clampHero(heroX, state.width);
  const events: WaitEvent[] = [];
  const fallers: Faller[] = [];
  let { score, hearts } = state;
  for (const faller of state.fallers) {
    const y = faller.y + fallSpeed(state.score, faller.kind) * dt;
    // Where it was and where it is now both count, so a long frame cannot jump it over the hero.
    if (faller.y <= CATCH_BOTTOM && y >= CATCH_TOP && Math.abs(faller.x - hero) <= REACH[faller.kind]) {
      const points = POINTS[faller.kind];
      if (faller.kind === "bug") hearts -= 1;
      else score += points;
      events.push({ type: "catch", kind: faller.kind, x: faller.x, points });
      if (hearts <= 0) break;
      continue;
    }
    if (y - FALLER_HALF < LANE_HEIGHT) fallers.push({ ...faller, y });
  }
  const time = state.time + dt;
  if (hearts <= 0) {
    events.push({ type: "over", score });
    return { state: { ...state, heroX: hero, fallers: [], score, hearts: 0, over: true, time }, events };
  }
  let spawnIn = state.spawnIn - dt;
  let nextId = state.nextId;
  while (spawnIn <= 0) {
    const kind = kindFor(random());
    const x = SPAWN_MARGIN + random() * (state.width - 2 * SPAWN_MARGIN);
    fallers.push({ id: nextId++, kind, x, y: -FALLER_HALF });
    spawnIn += spawnGap(score, random());
  }
  return { state: { ...state, heroX: hero, fallers, score, hearts, time, spawnIn, nextId }, events };
}

/** The best score as it was saved (a string, or nothing yet); anything else reads as 0. */
export function parseBest(saved: string | null | undefined) {
  const n = Number(saved);
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
}

/** The best score after a round, and whether this round set it. A round of 0 never counts as a record. */
export function bestAfter(best: number, score: number) {
  return score > best ? { best: score, isNew: true } : { best, isNew: false };
}

/** What 별바람 says when it is clicked between rounds. */
export const CHEERS = [
  "조금만 기다려요!",
  "AI가 열심히 만드는 중이에요!",
  "금방 끝날 거예요!",
  "별 받으면서 기다려요!",
  "저도 같이 기다릴게요!",
];

/** A line for this click, never the one just said (roll is 0–1). */
export function nextCheer(previous: string, roll: number) {
  const others = CHEERS.filter((line) => line !== previous);
  return others[Math.min(others.length - 1, Math.max(0, Math.floor(roll * others.length)))];
}
