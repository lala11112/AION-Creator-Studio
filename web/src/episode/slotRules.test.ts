import { describe, expect, it } from "vitest";
import type { Summary } from "../types";
import type { Series, SeriesState } from "./episodeTypes";
import { SLOT_KINDS, agoLabel, seriesSlots } from "./slotRules";

const series = (id: string, more: Partial<Series> = {}): Series => ({
  id, name: `${id} 이야기`, description: "", creatorName: "하이작", gameProjectPath: "", styleDocPath: "", materialsPath: "", mediaRoot: "", obsScene: "", ...more,
});
const state = (activeId: string | null, ...items: Series[]): SeriesState => ({ activeId, defaultId: items[0]?.id ?? null, items });
const ep = (id: string, updatedAt: string, topic: string | null, exportCount = 0, seriesId = "g"): Summary => ({
  id, title: `편 ${id}`, mode: "script", updatedAt, exportCount, seriesId, episode: { topic, recipe: false, confirmed: false },
});
// Noon on the 8th, in the machine's own time zone (the labels count local days).
const NOW = new Date(2026, 11, 8, 12).getTime();
const at = (day: number, hour = 12) => new Date(2026, 11, day, hour).toISOString();

describe("시리즈 고르기: the series as save files", () => {
  it("언제 마지막으로 작업했는지 사람 말로", () => {
    expect(agoLabel(0, NOW)).toBe("");
    expect(agoLabel(new Date(2026, 11, 8, 0, 5).getTime(), NOW)).toBe("오늘");
    expect(agoLabel(new Date(2026, 11, 7, 23, 50).getTime(), NOW)).toBe("어제");
    expect(agoLabel(new Date(2026, 11, 2, 9).getTime(), NOW)).toBe("6일 전");
    expect(agoLabel(new Date(2026, 11, 1, 9).getTime(), NOW)).toBe("12월 1일");
    expect(agoLabel(new Date(2025, 2, 4).getTime(), NOW)).toBe("2025년 3월 4일");
    expect(agoLabel(new Date(2026, 11, 9).getTime(), NOW)).toBe("오늘");   // a clock that is a little ahead never says "-1일 전"
  });

  it("시리즈가 없으면 파일도 없다", () => expect(seriesSlots(state(null), [], NOW)).toEqual([]));

  it("파일 하나에 담기는 것", () => {
    const s = state("g", series("g", { gameProjectPath: "C:/game", createdAt: at(1) }));
    const [slot] = seriesSlots(s, [ep("a", at(3), "기둥 만들기", 1), ep("b", at(6), "반격", 2), ep("c", at(7), "보스전")], NOW);
    expect(slot).toEqual({
      id: "g", no: 1, name: "g 이야기", kind: "unity", kindLabel: "유니티 게임", count: 3, finished: 2, last: "어제", line: "만들던 편 · «보스전»", resume: "보스전", active: true,
    });
  });

  it("지금 어디까지 왔는지 한 줄", () => {
    const one = (projects: Summary[]) => seriesSlots(state("g", series("g")), projects, NOW)[0];
    expect(one([])).toMatchObject({ count: 0, finished: 0, line: "아직 편이 없어요 · 첫 편을 만들 차례예요", resume: null });
    // an episode with no topic yet was not started: it does not count
    expect(one([ep("blank", at(7), null)])).toMatchObject({ count: 0, line: "아직 편이 없어요 · 첫 편을 만들 차례예요", resume: null });
    expect(one([ep("a", at(7), "기둥", 1)])).toMatchObject({ count: 1, finished: 1, line: "완성한 영상 1편 · 다음 편을 만들 차례예요", resume: null });
    // the latest one is finished, an older one is not: the next episode is a new one, as the lobby's button says
    expect(one([ep("old", at(2), "기둥"), ep("new", at(7), "반격", 1)])).toMatchObject({ count: 2, finished: 1, line: "완성한 영상 1편 · 다음 편을 만들 차례예요", resume: null });
    expect(one([ep("wip", at(7), "기둥")])).toMatchObject({ count: 1, finished: 0, line: "만들던 편 · «기둥»", resume: "기둥" });
  });

  it("하던 시리즈가 맨 위, 그다음은 최근에 작업한 순서", () => {
    const s = state("p", series("g", { gameProjectPath: "C:/game", createdAt: at(1) }), series("p", { createdAt: at(2) }), series("py", { gameKind: "python", createdAt: at(3) }),
      series("old"));
    const slots = seriesSlots(s, [ep("a", at(7), "기둥", 1, "g"), ep("b", at(4), "수업", 0, "p")], NOW);
    expect(slots.map((x) => x.id)).toEqual(["p", "g", "py", "old"]);
    expect(slots.map((x) => x.active)).toEqual([true, false, false, false]);
    // the number on a file is its place among the series as they were made, wherever the file is listed
    expect(slots.map((x) => x.no)).toEqual([2, 1, 3, 4]);
    expect(slots.map((x) => x.last)).toEqual(["4일 전", "어제", "5일 전", ""]);
    expect(slots.map((x) => x.kindLabel)).toEqual(["영상만 기록", "유니티 게임", "간단한 게임", "영상만 기록"]);
  });

  it("편은 자기 시리즈의 파일에만 센다 (시리즈 표시가 없는 옛 편은 첫 시리즈)", () => {
    const s = state("g", series("g"), series("p"));
    const legacy = { ...ep("x", at(5), "옛 편"), seriesId: null };
    const slots = seriesSlots(s, [legacy, ep("y", at(6), "수업", 1, "p")], NOW);
    expect(slots.find((x) => x.id === "g")).toMatchObject({ count: 1, resume: "옛 편" });
    expect(slots.find((x) => x.id === "p")).toMatchObject({ count: 1, finished: 1, resume: null });
  });

  it("종류를 짧게 부르는 말", () => expect(SLOT_KINDS).toEqual({ "": "영상만 기록", python: "간단한 게임", unity: "유니티 게임" }));
});
