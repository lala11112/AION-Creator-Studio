import { describe, expect, it } from "vitest";
import type { Summary } from "../types";
import type { Series, SeriesState } from "./episodeTypes";
import { activeSeries, episodeStage, episodesOf, materialsLine, seriesOf, seriesSummary, shotListText } from "./seriesRules";

const series = (id: string, name: string, game = ""): Series => ({
  id, name, description: "", creatorName: "하이작", gameProjectPath: game, styleDocPath: "", materialsPath: "", mediaRoot: "", obsScene: "",
});
const state: SeriesState = { activeId: "b", defaultId: "a", items: [series("a", "소울라이크 시리즈", "C:/game"), series("b", "수업 기록")] };

describe("series lookup", () => {
  it("finds an episode's own series, or the default one for episodes from before series", () => {
    expect(seriesOf(state, "b")?.name).toBe("수업 기록");
    expect(seriesOf(state, null)?.name).toBe("소울라이크 시리즈");
    expect(seriesOf(state, "gone")).toBeNull();
    expect(seriesOf({ activeId: null, defaultId: null, items: [] }, null)).toBeNull();
  });
  it("uses the stored choice, else the first series", () => {
    expect(activeSeries(state)?.id).toBe("b");
    expect(activeSeries({ ...state, activeId: "gone" })?.id).toBe("a");
    expect(activeSeries({ activeId: null, defaultId: null, items: [] })).toBeNull();
  });
  it("lists only one series' episodes", () => {
    const items = [{ id: "1", seriesId: "b" }, { id: "2", seriesId: null }, { id: "3" }, { id: "4", seriesId: "a" }];
    expect(episodesOf(items, state, "b").map((p) => p.id)).toEqual(["1"]);
    expect(episodesOf(items, state, "a").map((p) => p.id)).toEqual(["2", "3", "4"]);
  });
});

describe("materialsLine", () => {
  it("says nothing without a folder and explains a missing or empty one", () => {
    expect(materialsLine(undefined)).toBe("");
    expect(materialsLine({ path: "", connected: false, available: false, total: 0 })).toBe("");
    expect(materialsLine({ path: "D:/x", connected: true, available: false, total: 0, error: "USB가 빠졌어요" })).toBe("USB가 빠졌어요");
    expect(materialsLine({ path: "D:/x", connected: true, available: true, total: 0 })).toContain("비어 있어요");
    expect(materialsLine({ path: "D:/x", connected: true, available: true, total: 6, counts: { video: 3, image: 2, audio: 1 } }))
      .toBe("자료 6개 · 영상 3 · 사진 2 · 녹음 1");
  });
});

describe("shotListText", () => {
  it("lists codes, what to record and my lines to send to another computer", () => {
    const text = shotListText("수업 기록", "엑셀 첫걸음",
      [{ code: "S1-C1", label: "화면 녹화", scene: "1. 시작", content: "엑셀 화면" }, { code: "S1-C2", label: "사진·스크린샷", scene: "1. 시작" }],
      [{ code: "S1-L1", text: "안녕하세요" }]);
    expect(text.split("\n")).toEqual([
      "[수업 기록] 엑셀 첫걸음 · 촬영 목록",
      "파일 이름을 아래 번호로 시작해서 자료 폴더에 넣어 주세요. 예: S1-C1 화면.mp4",
      "",
      "S1-C1 · 화면 녹화 · 1. 시작 — 엑셀 화면",
      "S1-C2 · 사진·스크린샷 · 1. 시작",
      "",
      "내 대사 녹음",
      "S1-L1 · 안녕하세요",
    ]);
  });
});

describe("episodeStage", () => {
  const base: Summary = { id: "p", title: "새 편", mode: "script", updatedAt: "2026-11-26T00:00:00Z" };
  it("follows the episode flow and calls an exported episode finished", () => {
    expect(episodeStage(base)).toEqual({ label: "주제 고르는 중", finished: false, mood: "idea", progress: 0.1 });
    expect(episodeStage({ ...base, episode: { topic: "공격력 999", recipe: false, confirmed: false } }).label).toBe("분위기 정하는 중");
    expect(episodeStage({ ...base, episode: { topic: "공격력 999", recipe: true, confirmed: false } }).label).toBe("대본 쓰는 중");
    expect(episodeStage({ ...base, episode: { topic: "공격력 999", recipe: true, confirmed: true } }).label).toBe("촬영·목소리 단계");
    expect(episodeStage({ ...base, exportCount: 2 })).toEqual({ label: "완성 영상 2개", finished: true, mood: "trophy", progress: 1 });
  });
  it("moves forward with every stage", () => {
    const stages = [base, { ...base, episode: { topic: "주제", recipe: false, confirmed: false } }, { ...base, episode: { topic: "주제", recipe: true, confirmed: false } },
      { ...base, episode: { topic: "주제", recipe: true, confirmed: true } }, { ...base, exportCount: 1 }].map((s) => episodeStage(s).progress);
    expect([...stages].sort((a, b) => a - b)).toEqual(stages);
    expect(new Set(stages).size).toBe(stages.length);
  });
});

describe("seriesSummary", () => {
  it("keeps the first meaningful lines without headings or links", () => {
    const status = "# 현재 상태\n\n갱신: 2026-09-19. 첫 결투의 효과음을 반영했다.\n\n- 현재 씬: `FirstDuel.unity`. 이동·회피를 구현했다.\n- 조작: WASD 이동\n- 네 번째 줄";
    expect(seriesSummary(status)).toEqual([
      "갱신: 2026-09-19. 첫 결투의 효과음을 반영했다.",
      "현재 씬: FirstDuel.unity. 이동·회피를 구현했다.",
      "조작: WASD 이동",
    ]);
  });
  it("cuts long lines and handles empty text", () => {
    expect(seriesSummary("")).toEqual([]);
    expect(seriesSummary("가".repeat(200))[0].length).toBeLessThanOrEqual(90);
  });
  it("turns markdown links into their text", () => {
    expect(seriesSummary("- [영상 기록](../x.md)은 저장소가 소유한다.")).toEqual(["영상 기록은 저장소가 소유한다."]);
  });
});
