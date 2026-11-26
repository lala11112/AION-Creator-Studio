import { describe, expect, it } from "vitest";
import { seriesSummary } from "./seriesRules";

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
