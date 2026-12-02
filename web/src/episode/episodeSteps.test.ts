import { describe, expect, it } from "vitest";
import { STEPS, canEnter, firstOpenStep, stepLabel } from "./episodeSteps";
import type { EpisodeProject } from "./episodeTypes";

const project = (episode: Partial<EpisodeProject["episode"]> = {}, scenes = 0): EpisodeProject => ({
  id: "p",
  title: "편",
  revision: 1,
  scenes: Array.from({ length: scenes }, (_, i) => ({ id: `s${i}`, title: "", script: "", duration: 6 })),
  episode: { topic: null, topicCandidates: [], recipe: null, recipeSuggestion: null, flow: [], confirmedAt: null, ...episode },
});
const topic = { id: "t", title: "주제", logline: "", workload: "small" as const };
const recipe = { skeleton: "try_fail", principles: {}, fun: { laugh: 100, tension: 0, achieve: 0, empathy: 0, learn: 0 }, techniques: [], reason: "", presetId: null };

describe("canEnter", () => {
  it("opens series and topic always", () => {
    expect(canEnter("series", null)).toBe(true);
    expect(canEnter("topic", project())).toBe(true);
    expect(canEnter("topic", null)).toBe(false);
  });
  it("needs a topic for the recipe and a recipe for the script", () => {
    expect(canEnter("recipe", project())).toBe(false);
    expect(canEnter("recipe", project({ topic }))).toBe(true);
    expect(canEnter("script", project({ topic }))).toBe(false);
    expect(canEnter("script", project({ topic, recipe }))).toBe(true);
  });
  it("opens the board only after confirmation", () => {
    expect(canEnter("board", project({ topic, recipe }, 2))).toBe(false);
    expect(canEnter("board", project({ topic, recipe, confirmedAt: "2026-11-02" }, 2))).toBe(true);
  });
  it("treats projects made before episodes existed as empty", () => {
    const old = { ...project(), episode: undefined };
    expect(canEnter("recipe", old)).toBe(false);
    expect(firstOpenStep(old)).toBe("topic");
  });
  it("opens voice and finish with the board", () => {
    expect(canEnter("voice", project({ topic, recipe }, 1))).toBe(false);
    expect(canEnter("final", project({ topic, recipe }, 1))).toBe(false);
    expect(canEnter("voice", project({ topic, recipe, confirmedAt: "x" }, 1))).toBe(true);
    expect(canEnter("final", project({ topic, recipe, confirmedAt: "x" }, 1))).toBe(true);
  });
  it("resumes at the furthest open step", () => {
    expect(firstOpenStep(null)).toBe("series");
    expect(firstOpenStep(project({ topic, recipe }))).toBe("script");
    // A confirmed episode reopens on the board; voice and finish are chosen from the chips.
    expect(firstOpenStep(project({ topic, recipe, confirmedAt: "x" }, 1))).toBe("board");
  });
});

describe("stepLabel", () => {
  it("calls the board a shot list when the series has no game", () => {
    const board = STEPS.find((s) => s.id === "board")!;
    expect(stepLabel(board, true)).toBe("제작");
    expect(stepLabel(board, false)).toBe("촬영 목록");
    expect(stepLabel(STEPS[0], false)).toBe("시리즈");
  });
});
