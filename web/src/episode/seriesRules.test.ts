import { describe, expect, it } from "vitest";
import type { Summary } from "../types";
import { episodeStage, seriesSummary } from "./seriesRules";

describe("episodeStage", () => {
  const base: Summary = { id: "p", title: "새 편", mode: "script", updatedAt: "2026-11-26T00:00:00Z" };
  it("follows the episode flow and calls an exported episode finished", () => {
    expect(episodeStage(base)).toEqual({ label: "주제 고르는 중", finished: false });
    expect(episodeStage({ ...base, episode: { topic: "공격력 999", recipe: false, confirmed: false } }).label).toBe("레시피 정하는 중");
    expect(episodeStage({ ...base, episode: { topic: "공격력 999", recipe: true, confirmed: false } }).label).toBe("대본·화면 쓰는 중");
    expect(episodeStage({ ...base, episode: { topic: "공격력 999", recipe: true, confirmed: true } }).label).toBe("제작·목소리 단계");
    expect(episodeStage({ ...base, exportCount: 2 })).toEqual({ label: "완성 영상 2개", finished: true });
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
