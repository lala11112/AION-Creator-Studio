import { describe, expect, it } from "vitest";
import type { EpisodeProject } from "./episodeTypes";
import { firstSentence, outlineRows, outlineState, primaryAction } from "./outlineRules";

const project = (scenes: string[], confirmedAt: string | null = null): EpisodeProject => ({
  id: "p",
  title: "편",
  revision: 1,
  scenes: scenes.map((title, i) => ({ id: `s${i}`, title, script: "", duration: 6 })),
  episode: { topic: { id: "t", title: "구르기", logline: "", workload: null }, topicCandidates: [], recipe: null, recipeSuggestion: null, flow: [], confirmedAt },
});

describe("outlineState", () => {
  it("is receiving whenever a draft runs, whatever is stored", () => {
    expect(outlineState(project([]), true)).toBe("receiving");
    expect(outlineState(project(["가", "나"], "x"), true)).toBe("receiving");
  });
  it("is empty without scenes, ready before confirmation, confirmed after", () => {
    expect(outlineState(project([]), false)).toBe("empty");
    expect(outlineState(null, false)).toBe("empty");
    expect(outlineState(project(["가"]), false)).toBe("ready");
    expect(outlineState(project(["가"], "2026-12-04"), false)).toBe("confirmed");
  });
});

describe("outlineRows", () => {
  it("is one numbered line per scene: its title", () => {
    expect(outlineRows(project(["구르기를 만든다", "적 공격을 피한다", "반격한다"]))).toEqual([
      { n: 1, id: "s0", title: "구르기를 만든다" }, { n: 2, id: "s1", title: "적 공격을 피한다" }, { n: 3, id: "s2", title: "반격한다" },
    ]);
  });
});

describe("primaryAction", () => {
  it("has no dark button while receiving", () => {
    expect(primaryAction("receiving", true)).toBeNull();
  });
  it("asks for an outline when there is none", () => {
    expect(primaryAction("empty", true)).toEqual({ label: "줄거리 받기" });
  });
  it("starts the build from a ready outline and says so", () => {
    expect(primaryAction("ready", true)).toEqual({ label: "이대로 만들기", hint: "누르면 AI가 게임을 고치기 시작해요" });
    expect(primaryAction("ready", true, "unity")).toEqual({ label: "이대로 만들기", hint: "누르면 AI가 게임을 고치기 시작해요" });
  });
  it("says the game is made, not fixed, in a Python series (F11)", () => {
    expect(primaryAction("ready", true, "python")).toEqual({ label: "이대로 만들기", hint: "누르면 AI가 게임을 만들기 시작해요" });
  });
  it("only settles the outline when the series has no game", () => {
    expect(primaryAction("ready", false)).toEqual({ label: "이대로 정하기" });
  });
  it("only moves on once confirmed", () => {
    expect(primaryAction("confirmed", true)).toEqual({ label: "제작으로" });
    expect(primaryAction("confirmed", false)).toEqual({ label: "촬영 목록으로" });
  });
});

describe("firstSentence", () => {
  it("keeps the first sentence of an engine message", () => {
    expect(firstSentence("제작·목소리·렌더 같은 다른 작업이 끝난 뒤에 초안을 다시 받아 주세요. 그동안은 기다려 주세요.")).toBe("제작·목소리·렌더 같은 다른 작업이 끝난 뒤에 초안을 다시 받아 주세요.");
    expect(firstSentence("AI가 답하지 못했어요")).toBe("AI가 답하지 못했어요");
    expect(firstSentence("첫 줄\n둘째 줄")).toBe("첫 줄");
    expect(firstSentence("버전 6.1 을 찾지 못했어요. 다시요.")).toBe("버전 6.1 을 찾지 못했어요.");
    expect(firstSentence("")).toBe("");
  });
});
