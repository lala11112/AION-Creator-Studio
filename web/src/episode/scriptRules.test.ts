import { describe, expect, it } from "vitest";
import type { EpisodeProject } from "./episodeTypes";
import { addsGameCut, autoCaptureCount, countLines, gameCuts, redraftAsks, redraftLoss, redraftQuestion, speakerLines } from "./scriptRules";

describe("Python series cuts (F5)", () => {
  const cuts = [{ kind: "capture", footage: null }, { kind: "capture", footage: { path: "a.mp4" } }, { kind: "file", footage: null }];
  it("never offers Unity filming in a Python series", () => {
    expect(autoCaptureCount("python", cuts)).toBe(0);
    expect(autoCaptureCount("unity", cuts)).toBe(1);
  });
  it("adds a plain screen cut in a Python series: only a scene's own first demo cut gets the scene clip", () => {
    expect(addsGameCut("python")).toBe(false);
    expect(addsGameCut("")).toBe(false);
    expect(addsGameCut("unity")).toBe(true);
  });
});

describe("redraft warning", () => {
  const project = {
    id: "p", title: "편", revision: 3,
    scenes: [{ id: "s1" }, { id: "s2" }],
    voice: { lines: { a: { source: "record", assetId: "x" }, b: { source: "tts", assetId: "y" }, c: { source: "tts_pending" } } },
    production: { scenes: { s1: { status: "done" }, s2: { status: "waiting" }, gone: { status: "done" } } },
    footage: { cuts: { c1: {}, c2: {} } },
  } as unknown as EpisodeProject;
  it("counts the work that stops applying to the new scenes", () => {
    expect(redraftLoss(project)).toEqual({ takes: 1, tts: 1, built: 1, captures: 2 });
  });
  it("names it, and the lost confirmation, in the question", () => {
    const text = redraftQuestion(redraftLoss(project), true);
    expect(text).toContain("녹음 1줄 · 유료 TTS 1줄 · 제작 결과 1장면 · 촬영 2컷");
    expect(text).toContain("대본 확정도 풀려서");
    expect(redraftQuestion({ takes: 0, tts: 0, built: 0, captures: 0 }, false)).not.toContain("이미 만든 것");
  });
});

describe("redraftAsks", () => {
  const fresh = (episode: object = {}, extra: object = {}) => ({
    id: "p", title: "편", revision: 1, scenes: [{ id: "s1" }],
    episode: { topic: null, topicCandidates: [], recipe: null, recipeSuggestion: null, flow: [], confirmedAt: null, draftedAt: "2026-12-04", ...episode }, ...extra,
  }) as unknown as EpisodeProject;
  it("does not ask about an outline nobody touched", () => {
    expect(redraftAsks(fresh())).toBe(false);
    expect(redraftAsks({ ...fresh(), scenes: [] })).toBe(false);
  });
  it("asks about scenes that did not come from a draft of this flow", () => {
    expect(redraftAsks(fresh({ draftedAt: null }))).toBe(true);                       // an episode from before the mark
    expect(redraftAsks({ ...fresh(), episode: undefined })).toBe(true);               // a project of the old editor
    expect(redraftAsks({ ...fresh({ draftedAt: null }), scenes: [] })).toBe(false);   // no scenes, nothing to lose
  });
  it("asks once there is something to lose", () => {
    expect(redraftAsks(fresh({ confirmedAt: "x" }))).toBe(true);
    expect(redraftAsks(fresh({ linesEditedAt: "2026-12-04" }))).toBe(true);
    expect(redraftAsks(fresh({}, { voice: { lines: { a: { source: "record", assetId: "x" } } } }))).toBe(true);
    expect(redraftAsks(fresh({}, { footage: { cuts: { c1: {} } } }))).toBe(true);
    expect(redraftAsks(fresh({}, { production: { scenes: { s1: { status: "done" } } } }))).toBe(true);
  });
});

describe("speakerLines", () => {
  it("assigns lines to the last [speaker] above them", () => {
    expect(speakerLines("[하이작]\n가\n나\n[Codex]\n다")).toEqual([
      { speaker: "하이작", text: "가" },
      { speaker: "하이작", text: "나" },
      { speaker: "Codex", text: "다" },
    ]);
  });
  it("ignores blank lines and text before the first speaker", () => {
    expect(speakerLines("머리말\n\n[하이작]\n\n  가  \n")).toEqual([{ speaker: "하이작", text: "가" }]);
    expect(speakerLines("")).toEqual([]);
  });
  it("counts one speaker's lines like the engine does", () => {
    const script = "[하이작]\n가\n나\n\n[Codex]\n다\n[하이작]\n라";
    expect(countLines(script, "하이작")).toBe(3);
    expect(countLines(script, "Codex")).toBe(1);
    expect(countLines(script, "없음")).toBe(0);
  });
});

describe("game cuts a series can film", () => {
  it("offers only the automatic demo to a Python game, with no camera choice", () => {
    expect(gameCuts("python")).toEqual({ sources: ["demo"], cameras: false });
    expect(gameCuts("unity")).toEqual({ sources: ["dev", "demo", "camera"], cameras: true });
    expect(gameCuts("")).toEqual({ sources: [], cameras: true });
  });
});
