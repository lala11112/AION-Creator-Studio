import { describe, expect, it } from "vitest";
import type { EpisodeProject, EpisodeScene } from "./episodeTypes";
import { STATUS_LABEL, canStart, jobScene, needsBuild, pendingDecision, statusOf } from "./productionRules";

const scene = (id: string, sources: string[]): EpisodeScene => ({
  id, title: id, script: "", duration: 5,
  cuts: sources.map((source, i) => ({ id: `${id}-${i}`, source: source as never, content: "", camera: null, effects: [] })),
});
const project = (records: Record<string, { status: string }> = {}): EpisodeProject => ({
  id: "p", title: "편", revision: 1,
  scenes: [scene("s1", ["dev", "demo"]), scene("s2", ["screen"]), scene("s3", ["camera"])],
  episode: { topic: null, topicCandidates: [], recipe: null, recipeSuggestion: null, flow: [], confirmedAt: "2026-11-03" },
  production: { scenes: records as never },
});

describe("productionRules", () => {
  it("knows which scenes need game work", () => {
    expect(needsBuild(scene("a", ["dev"]))).toBe(true);
    expect(needsBuild(scene("b", ["demo", "manual"]))).toBe(true);
    expect(needsBuild(scene("c", ["screen", "manual", "concept"]))).toBe(false);
  });

  it("labels every state, and scenes without records wait", () => {
    expect(statusOf(project(), "s1")).toBe("waiting");
    expect(statusOf(project({ s1: { status: "preview" } }), "s1")).toBe("preview");
    for (const key of ["waiting", "running", "preview", "done", "needs_check", "reverted", "interrupted"] as const) {
      expect(STATUS_LABEL[key]).toBeTruthy();
    }
  });

  it("finds the first scene waiting for the user's decision", () => {
    expect(pendingDecision(project())).toBeNull();
    const picked = pendingDecision(project({ s3: { status: "needs_check" }, s1: { status: "preview" } }));
    expect(picked?.scene.id).toBe("s1");
  });

  it("allows a start only with work left and no decision pending", () => {
    expect(canStart(project())).toBe(true);
    expect(canStart(project({ s1: { status: "preview" } }))).toBe(false);
    expect(canStart(project({ s1: { status: "done" }, s3: { status: "reverted" } }))).toBe(false);
    expect(canStart(project({ s1: { status: "done" }, s3: { status: "needs_check" } }))).toBe(true);
    expect(canStart({ ...project(), episode: { ...project().episode!, confirmedAt: null } })).toBe(false);
  });

  it("reads which scene a production job is on, so the board reloads when it moves on", () => {
    expect(jobScene("장면 1 · OBS 녹화를 시작했어요")).toBe("1");
    expect(jobScene("장면 12 · 딸깍 PD가 유니티 테스트를 돌려요")).toBe("12");
    expect(jobScene("장면 2 · 장면 3 얘기")).toBe("2");
    for (const message of ["", undefined, "대기 중", "다음 장면 1 · 준비"]) expect(jobScene(message)).toBeNull();
  });
});
