import { describe, expect, it } from "vitest";
import { LONG_GAME_NOTE, STEPS, VIDEO_LENGTHS, canEnter, episodeOf, firstOpenStep, litStep, stepLabel } from "./episodeSteps";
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
  it("needs a topic for the outline and the mood behind it", () => {
    expect(canEnter("outline", project())).toBe(false);
    expect(canEnter("recipe", project())).toBe(false);
    // An old episode with a topic and no mood opens on the outline: the mood is filled in when a draft starts.
    expect(canEnter("outline", project({ topic }))).toBe(true);
    expect(canEnter("recipe", project({ topic }))).toBe(true);
  });
  it("needs scenes for the script and the line view", () => {
    expect(canEnter("script", project({ topic, recipe }))).toBe(false);
    expect(canEnter("lines", project({ topic, recipe }))).toBe(false);
    expect(canEnter("script", project({ topic, recipe }, 3))).toBe(true);
    expect(canEnter("lines", project({ topic, recipe }, 3))).toBe(true);
    expect(canEnter("lines", project({}, 3))).toBe(false);
  });
  it("lists what each of the four states may enter", () => {
    const open = (p: EpisodeProject) => (["topic", "outline", "recipe", "script", "lines", "board", "voice", "final"] as const).filter((s) => canEnter(s, p));
    expect(open(project())).toEqual(["topic"]);
    expect(open(project({ topic }))).toEqual(["topic", "outline", "recipe"]);
    expect(open(project({ topic, recipe }, 3))).toEqual(["topic", "outline", "recipe", "script", "lines"]);
    expect(open(project({ topic, recipe, confirmedAt: "x" }, 3))).toEqual(["topic", "outline", "recipe", "script", "lines", "board", "voice", "final"]);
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
    expect(firstOpenStep(project())).toBe("topic");
    expect(firstOpenStep(project({ topic }))).toBe("outline");
    expect(firstOpenStep(project({ topic, recipe }))).toBe("outline");
    expect(firstOpenStep(project({ topic, recipe }, 3))).toBe("outline");
    // A confirmed episode reopens on the board; voice and finish are chosen from the chips.
    expect(firstOpenStep(project({ topic, recipe, confirmedAt: "x" }, 1))).toBe("board");
  });
});

describe("the header", () => {
  it("shows five steps of an episode", () => {
    expect(STEPS.filter((s) => s.id !== "series").map((s) => s.label)).toEqual(["주제", "줄거리", "제작", "목소리", "완성"]);
  });
  it("keeps the outline lit on the screens opened from it", () => {
    expect((["recipe", "script", "lines"] as const).map(litStep)).toEqual(["outline", "outline", "outline"]);
    expect((["topic", "outline", "board", "voice", "final"] as const).map(litStep)).toEqual(["topic", "outline", "board", "voice", "final"]);
  });
});

describe("stepLabel", () => {
  it("calls the board a shot list when the series has no game", () => {
    const board = STEPS.find((s) => s.id === "board")!;
    expect(stepLabel(board, true)).toBe("제작");
    expect(stepLabel(board, false)).toBe("촬영 목록");
    expect(stepLabel(STEPS[0], false)).toBe("시리즈");
  });
  it("asks how long the video is with the two sizes the engine drafts", () => {
    expect(VIDEO_LENGTHS.map((choice) => choice.id)).toEqual(["short", "long"]);   // studio/episode_prompts.py LENGTHS_OF_VIDEO
    expect(VIDEO_LENGTHS[1].label).toContain("3~5분");
    expect(LONG_GAME_NOTE).toContain("한두 시간");
    expect(episodeOf(project()).length ?? "short").toBe("short");
    expect(episodeOf(project({ length: "long" })).length).toBe("long");
  });
});
