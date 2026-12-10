import { describe, expect, it } from "vitest";
import {
  CHEERS, FALLER_HALF, GROUND, HEARTS, HERO_HALF, HERO_HEIGHT, HERO_SPEED, LANE_HEIGHT, MAX_FRAME, MIN_WIDTH,
  bestAfter, clampHero, fallSpeed, frameSeconds, kindFor, moveHero, newGame, nextCheer, parseBest, resized, spawnGap, steer, step,
  type Faller, type FallKind, type WaitEvent, type WaitGame,
} from "./waitGameRules";

const WIDTH = 600;
const FRAME = 1 / 60;
// A roll for each kind (kindFor), and the roll that drops a faller in the middle of the lane.
const STAR = 0.9, BONUS = 0.3, BUG = 0.1, MIDDLE = 0.5;
/** Answers in order, then the last one for ever. */
const rolls = (...values: number[]) => {
  let i = 0;
  return () => values[Math.min(i++, values.length - 1)];
};
/** A round with these fallers in the air and no new one due for a long time. */
const round = (fallers: Partial<Faller>[], over: Partial<WaitGame> = {}): WaitGame => ({
  ...newGame(WIDTH), spawnIn: 999, ...over,
  fallers: fallers.map((f, i) => ({ id: 100 + i, kind: "star" as FallKind, x: 300, y: 0, ...f })),
});
/** Plays whole frames for `seconds` with the hero held at heroX; every event that happened comes back. */
const play = (start: WaitGame, seconds: number, heroX: number, random: () => number = () => MIDDLE) => {
  let state = start;
  const events: WaitEvent[] = [];
  for (let i = 0; i < Math.round(seconds / FRAME); i++) {
    const next = step(state, FRAME, heroX, random);
    state = next.state;
    events.push(...next.events);
  }
  return { state, events };
};
const HEAD = LANE_HEIGHT - GROUND - HERO_HEIGHT;

describe("a new round", () => {
  it("starts in the middle with three hearts, no score and an empty sky", () => {
    expect(newGame(WIDTH)).toMatchObject({ width: WIDTH, heroX: 300, fallers: [], score: 0, hearts: HEARTS, over: false, time: 0 });
    expect(HEARTS).toBe(3);
  });
  it("treats a tiny or unmeasured card as the narrowest lane", () => {
    expect(newGame(0).width).toBe(MIN_WIDTH);
    expect(newGame(Number.NaN)).toMatchObject({ width: MIN_WIDTH, heroX: MIN_WIDTH / 2 });
  });
});

describe("the hero", () => {
  it("stays inside the lane, whole sticker and all", () => {
    expect(clampHero(-50, WIDTH)).toBe(HERO_HALF);
    expect(clampHero(9999, WIDTH)).toBe(WIDTH - HERO_HALF);
    expect(clampHero(123, WIDTH)).toBe(123);
    expect(clampHero(Number.NaN, WIDTH)).toBe(300);
    expect(step(newGame(WIDTH), FRAME, -400, () => MIDDLE).state.heroX).toBe(HERO_HALF);
    expect(step(newGame(WIDTH), FRAME, 4000, () => MIDDLE).state.heroX).toBe(WIDTH - HERO_HALF);
  });
  it("walks with a held key and stops at the walls", () => {
    expect(moveHero(300, 1, 0.1, WIDTH)).toBeCloseTo(300 + HERO_SPEED * 0.1, 6);
    expect(moveHero(300, -1, 0.1, WIDTH)).toBeCloseTo(300 - HERO_SPEED * 0.1, 6);
    expect(moveHero(300, 0, 0.1, WIDTH)).toBe(300);
    expect(moveHero(30, -1, 1, WIDTH)).toBe(HERO_HALF);
    expect(moveHero(580, 1, 1, WIDTH)).toBe(WIDTH - HERO_HALF);
    expect(moveHero(300, 1, -1, WIDTH)).toBe(300);
  });
  it("is steered by the arrows and by A and D, also with the Korean keyboard on", () => {
    expect(steer("ArrowLeft", "ArrowLeft")).toBe(-1);
    expect(steer("ArrowRight", "ArrowRight")).toBe(1);
    expect(steer("a", "KeyA")).toBe(-1);
    expect(steer("D", "KeyD")).toBe(1);
    expect(steer("ㅁ", "KeyA")).toBe(-1);
    expect(steer("Process", "KeyD")).toBe(1);
    expect(steer("ArrowUp", "ArrowUp")).toBe(0);
    expect(steer(" ", "Space")).toBe(0);
    expect(steer("Enter")).toBe(0);
  });
  it("keeps everything inside when the card changes its width", () => {
    const state = round([{ x: 590 }, { x: 100 }], { heroX: 570 });
    const narrow = resized(state, 300);
    expect(narrow.width).toBe(300);
    expect(narrow.heroX).toBe(300 - HERO_HALF);
    expect(narrow.fallers[0].x).toBeLessThan(300);
    expect(narrow.fallers[1].x).toBe(100);
    expect(resized(state, WIDTH)).toBe(state);
    expect(resized(state, 10).width).toBe(MIN_WIDTH);
  });
});

describe("catching", () => {
  it("gives 1 for a star and 3 for a bonus, and tells the screen where", () => {
    const star = play(round([{ kind: "star", x: 310 }]), 3, 300);
    expect(star.state.score).toBe(1);
    expect(star.events).toEqual([{ type: "catch", kind: "star", x: 310, points: 1 }]);
    expect(star.state.fallers).toEqual([]);
    const bonus = play(round([{ kind: "bonus", x: 290 }]), 3, 300);
    expect(bonus.state.score).toBe(3);
    expect(bonus.events).toEqual([{ type: "catch", kind: "bonus", x: 290, points: 3 }]);
    expect(bonus.state.hearts).toBe(HEARTS);
  });
  it("catches at the hero's head, not before", () => {
    const above = step(round([{ y: HEAD - 40 }]), FRAME, 300, () => MIDDLE);
    expect(above.events).toEqual([]);
    expect(above.state.fallers).toHaveLength(1);
    expect(step(round([{ y: HEAD + 20 }]), FRAME, 300, () => MIDDLE).events).toHaveLength(1);
  });
  it("lets a missed star or bonus fall through with no penalty", () => {
    const { state, events } = play(round([{ kind: "star", x: 100 }, { kind: "bonus", x: 500 }]), 4, 300);
    expect(events).toEqual([]);
    expect(state).toMatchObject({ score: 0, hearts: HEARTS, over: false, fallers: [] });
  });
  it("still catches a star the hero runs under before it lands, but not one already at its shoes", () => {
    const beside = round([{ x: 100, y: HEAD + 20 }]);
    expect(step(beside, FRAME, 300, () => MIDDLE).events).toEqual([]);
    expect(step(beside, FRAME, 100, () => MIDDLE).events).toHaveLength(1);
    const landed = round([{ x: 100, y: LANE_HEIGHT - GROUND }]);
    expect(step(landed, FRAME, 100, () => MIDDLE).events).toEqual([]);
  });
  it("does not let a long frame carry a star through the hero", () => {
    const { state, events } = step(round([{ y: 0 }]), 5, 300, () => MIDDLE);
    expect(events).toEqual([{ type: "catch", kind: "star", x: 300, points: 1 }]);
    expect(state.score).toBe(1);
  });
  it("takes a heart for a bug, and none for a bug that only brushes past", () => {
    const hit = play(round([{ kind: "bug", x: 305 }]), 3, 300);
    expect(hit.state).toMatchObject({ hearts: HEARTS - 1, score: 0, over: false });
    expect(hit.events).toEqual([{ type: "catch", kind: "bug", x: 305, points: 0 }]);
    // a star this far to the side is caught, a bug is not
    const side = HERO_HALF + 8;
    expect(play(round([{ kind: "bug", x: 300 + side }]), 3, 300).state.hearts).toBe(HEARTS);
    expect(play(round([{ kind: "star", x: 300 + side }]), 3, 300).state.score).toBe(1);
    // and a bug nobody touches just lands
    expect(play(round([{ kind: "bug", x: 50 }]), 4, 300).state).toMatchObject({ hearts: HEARTS, fallers: [] });
  });
});

describe("the end of a round", () => {
  it("is over at zero hearts, says so once with the score, and clears the sky", () => {
    const { state, events } = play(round([{ kind: "bug", y: 0 }, { kind: "bug", y: -30 }, { kind: "bug", y: -60 }, { kind: "star", y: -200 }], { score: 7 }), 4, 300);
    expect(state).toMatchObject({ over: true, hearts: 0, score: 7, fallers: [] });
    expect(events.filter((e) => e.type === "over")).toEqual([{ type: "over", score: 7 }]);
    expect(events.filter((e) => e.type === "catch")).toHaveLength(3);
  });
  it("counts nothing after the last heart, even in the same frame", () => {
    const start = round([{ kind: "bug", y: HEAD + 20 }, { kind: "star", y: HEAD + 20 }], { hearts: 1 });
    const { state, events } = step(start, FRAME, 300, () => MIDDLE);
    expect(events).toEqual([{ type: "catch", kind: "bug", x: 300, points: 0 }, { type: "over", score: 0 }]);
    expect(state).toMatchObject({ over: true, score: 0, hearts: 0 });
    // a star caught before the bug in that frame still counts
    const before = step(round([{ kind: "star", y: HEAD + 20 }, { kind: "bug", y: HEAD + 20 }], { hearts: 1 }), FRAME, 300, () => MIDDLE);
    expect(before.events.at(-1)).toEqual({ type: "over", score: 1 });
  });
  it("never changes again once it is over", () => {
    const over = step(round([{ kind: "bug", y: HEAD + 20 }], { hearts: 1, score: 4, spawnIn: 0.01 }), FRAME, 300, () => MIDDLE).state;
    expect(over.over).toBe(true);
    let asked = 0;
    const again = step(over, 1, 50, () => { asked += 1; return MIDDLE; });
    expect(again.state).toBe(over);
    expect(again.events).toEqual([]);
    expect(asked).toBe(0);
    expect(play(over, 5, 50).state).toBe(over);
  });
});

describe("what falls, and how fast", () => {
  it("falls a little faster as the score grows, up to a limit", () => {
    expect(fallSpeed(10)).toBeGreaterThan(fallSpeed(0));
    expect(fallSpeed(30)).toBeGreaterThan(fallSpeed(10));
    expect(fallSpeed(5000)).toBe(fallSpeed(500));
    expect(fallSpeed(0, "bonus")).toBeGreaterThan(fallSpeed(0, "star"));
    expect(fallSpeed(0, "bug")).toBe(fallSpeed(0, "star"));
    // the fastest fall still spends several frames beside the hero
    expect(fallSpeed(5000, "bonus") * MAX_FRAME).toBeLessThan(HERO_HEIGHT / 2);
    const slow = step(round([{ y: 0 }], { score: 0 }), 0.1, 50, () => MIDDLE).state.fallers[0].y;
    const fast = step(round([{ y: 0 }], { score: 40 }), 0.1, 50, () => MIDDLE).state.fallers[0].y;
    expect(slow).toBeCloseTo(fallSpeed(0) * 0.1, 6);
    expect(fast).toBeCloseTo(fallSpeed(40) * 0.1, 6);
    expect(fast).toBeGreaterThan(slow);
  });
  it("drops things more often as the score grows, never in a flood", () => {
    expect(spawnGap(0)).toBeCloseTo(0.95, 6);
    expect(spawnGap(30)).toBeLessThan(spawnGap(0));
    expect(spawnGap(5000)).toBeCloseTo(0.4, 6);
    expect(spawnGap(0, 0)).toBeLessThan(spawnGap(0, 0.5));
    expect(spawnGap(0, 1)).toBeGreaterThan(spawnGap(0, 0.5));
    expect(spawnGap(5000, 0)).toBeGreaterThan(0.3);
  });
  it("is mostly stars, with some bugs and a rare bonus", () => {
    expect(kindFor(BUG)).toBe("bug");
    expect(kindFor(BONUS)).toBe("bonus");
    expect(kindFor(STAR)).toBe("star");
    expect(kindFor(0)).toBe("bug");
    expect(kindFor(0.999)).toBe("star");
    const kinds = Array.from({ length: 1000 }, (_, i) => kindFor(i / 1000));
    const count = (kind: FallKind) => kinds.filter((k) => k === kind).length;
    expect(count("star")).toBeGreaterThan(count("bug"));
    expect(count("bug")).toBeGreaterThan(count("bonus"));
    expect(count("bonus")).toBeGreaterThan(0);
  });
  it("drops the first thing soon, then one each gap", () => {
    // the hero stands at the wall and everything falls in the middle, so the score (and the gap) stays put
    const random = () => MIDDLE;
    expect(play(newGame(WIDTH), 0.5, 0, random).state.fallers).toHaveLength(0);
    expect(play(newGame(WIDTH), 0.7, 0, random).state.fallers).toHaveLength(1);
    const later = play(newGame(WIDTH), 0.6 + 0.95 * 3 + 0.1, 0, random).state;
    expect(later.nextId - 1).toBe(4);
    expect(later.spawnIn).toBeGreaterThan(0);
    expect(later.spawnIn).toBeLessThan(0.95);
  });
  it("asks the dice what, where and when for each new thing, and starts it above the lane", () => {
    const start = { ...newGame(WIDTH), spawnIn: 0.001 };
    const { state } = step(start, FRAME, 0, rolls(BUG, 0, 0.5, STAR, 1, 0.5));
    expect(state.fallers).toEqual([{ id: 1, kind: "bug", x: 18, y: -FALLER_HALF }]);
    expect(state.nextId).toBe(2);
    expect(state.spawnIn).toBeCloseTo(0.001 - FRAME + 0.95, 6);
    const right = step({ ...newGame(WIDTH), spawnIn: 0.001 }, FRAME, 0, rolls(BONUS, 1, 0.5)).state.fallers[0];
    expect(right).toMatchObject({ kind: "bonus", x: WIDTH - 18 });
    // every faller keeps its own id, so the screen can follow it
    const many = play(newGame(WIDTH), 6, 0, () => MIDDLE).state;
    expect(new Set(many.fallers.map((f) => f.id)).size).toBe(many.fallers.length);
  });
  it("catches up after a long pause without looping for ever", () => {
    const { state } = step({ ...newGame(WIDTH), spawnIn: 0.1 }, 3, 0, () => MIDDLE);
    expect(state.fallers.length).toBeGreaterThan(1);
    expect(state.fallers.length).toBeLessThan(6);
    expect(state.spawnIn).toBeGreaterThan(0);
  });
  it("keeps time for the screen", () => {
    expect(play(newGame(WIDTH), 2, 0).state.time).toBeCloseTo(2, 6);
    expect(step(newGame(WIDTH), -1, 0, () => MIDDLE).state.time).toBe(0);
    expect(step(newGame(WIDTH), Number.NaN, 0, () => MIDDLE).state.time).toBe(0);
  });
});

describe("a whole round with dice", () => {
  it("can be played to the end: stars add up until the third bug", () => {
    // every faller lands on the hero in the middle: two stars, a bonus, then bugs only
    const opening = [STAR, MIDDLE, 0.5, STAR, MIDDLE, 0.5, BONUS, MIDDLE, 0.5];
    const bugs = [BUG, MIDDLE, 0.5];
    let asked = 0;
    const random = () => {
      const i = asked++;
      return i < opening.length ? opening[i] : bugs[(i - opening.length) % bugs.length];
    };
    const { state, events } = play(newGame(WIDTH), 30, 300, random);
    expect(state).toMatchObject({ over: true, hearts: 0, score: 5 });
    expect(events.map((e) => (e.type === "catch" ? e.kind : "over"))).toEqual(["star", "star", "bonus", "bug", "bug", "bug", "over"]);
  });
});

describe("frames", () => {
  it("measures a frame in seconds, clamped, and counts nothing for the first one", () => {
    expect(frameSeconds(0, 5000)).toBe(0);
    expect(frameSeconds(1000, 1016)).toBeCloseTo(0.016, 6);
    expect(frameSeconds(1000, 9000)).toBe(MAX_FRAME);
    expect(frameSeconds(1000, 900)).toBe(0);
  });
});

describe("the best score", () => {
  it("reads what was saved, and 0 for anything else", () => {
    expect(parseBest("12")).toBe(12);
    expect(parseBest("12.9")).toBe(12);
    expect(parseBest(null)).toBe(0);
    expect(parseBest(undefined)).toBe(0);
    expect(parseBest("")).toBe(0);
    expect(parseBest("별")).toBe(0);
    expect(parseBest("-4")).toBe(0);
    expect(parseBest("Infinity")).toBe(0);
  });
  it("keeps the higher score and says when a round set it", () => {
    expect(bestAfter(10, 14)).toEqual({ best: 14, isNew: true });
    expect(bestAfter(10, 10)).toEqual({ best: 10, isNew: false });
    expect(bestAfter(10, 3)).toEqual({ best: 10, isNew: false });
    expect(bestAfter(0, 0)).toEqual({ best: 0, isNew: false });
    expect(bestAfter(0, 1)).toEqual({ best: 1, isNew: true });
  });
});

describe("cheering", () => {
  it("speaks polite, short Korean", () => {
    expect(CHEERS.length).toBeGreaterThanOrEqual(3);
    for (const line of CHEERS) {
      expect(line).toMatch(/요!$/);
      expect(line.length).toBeLessThanOrEqual(18);
    }
  });
  it("never says the same line twice in a row", () => {
    for (const previous of ["", ...CHEERS]) {
      for (const roll of [0, 0.2, 0.5, 0.8, 0.999, 1]) {
        const line = nextCheer(previous, roll);
        expect(CHEERS).toContain(line);
        expect(line).not.toBe(previous);
      }
    }
    expect(nextCheer("", 0)).toBe(CHEERS[0]);
    expect(nextCheer(CHEERS[0], 0)).toBe(CHEERS[1]);
  });
});
