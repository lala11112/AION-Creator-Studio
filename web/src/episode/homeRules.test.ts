import { describe, expect, it } from "vitest";
import type { Summary } from "../types";
import type { Series, SeriesOverview, SeriesState } from "./episodeTypes";
import { BUTTON, HOME_COPY, PY_COPY, extraLine, firstSentence, homeAction, lobbyAction, lobbyPrimary, seriesWarnings, shotEnd, tvView } from "./homeRules";

const series = (id: string, game = ""): Series => ({
  id, name: id, description: "", creatorName: "하이작", gameProjectPath: game, styleDocPath: "", materialsPath: "", mediaRoot: "", obsScene: "",
});
const state = (activeId: string | null, ...items: Series[]): SeriesState => ({ activeId, defaultId: items[0]?.id ?? null, items });
const ep = (id: string, updatedAt: string, topic: string | null, exportCount = 0, seriesId = "g"): Summary => ({
  id, title: `편 ${id}`, mode: "script", updatedAt, exportCount, seriesId, episode: { topic, recipe: false, confirmed: false },
});

describe("home screen rules", () => {
  const g = state("g", series("g", "C:/game"), series("p"));
  it("처음과 게임 없는 시리즈", () => {
    expect(homeAction(state(null), [])).toEqual({ kind: "connect" });
    expect(homeAction(state("p", series("p")), [])).toEqual({ kind: "plain" });
  });
  it("버튼 규칙 네 경우", () => {
    expect(homeAction(g, [])).toEqual({ kind: "new" });
    expect(homeAction(g, [ep("wip", "2026-12-01T00:00:00Z", "기둥"), ep("done", "2026-12-02T00:00:00Z", "반격", 1)])).toEqual({ kind: "new" });
    expect(homeAction(g, [ep("blank", "2026-12-03T00:00:00Z", null), ep("done", "2026-12-02T00:00:00Z", "반격", 1)])).toEqual({ kind: "reuse", id: "blank" });
    expect(homeAction(g, [ep("done", "2026-12-02T00:00:00Z", "반격", 1), ep("wip", "2026-12-03T00:00:00Z", "기둥")])).toEqual({ kind: "resume", id: "wip", title: "기둥" });
  });
  it("다른 시리즈의 더 최신 편은 보지 않는다", () =>
    expect(homeAction(g, [ep("other", "2026-12-09T00:00:00Z", "수업", 0, "p"), ep("done", "2026-12-02T00:00:00Z", "반격", 1)])).toEqual({ kind: "new" }));
  it("가장 최근 편은 시각으로 고른다 (엔진이 쓰는 두 가지 표기)", () =>
    expect(homeAction(g, [ep("early", "2026-12-03T10:00:00.900000+00:00", "기둥"), ep("late", "2026-12-03T10:00:01+00:00", "반격", 1)])).toEqual({ kind: "new" }));
  it("TV", () => {
    const game = { seriesId: "g", folderOk: true, packageOk: true, clip: null, job: null };
    const clip = { url: "/c", capturedAt: "", uiHidden: true, demoMenu: "" };
    expect(tvView({ kind: "connect" }, null, { kind: "idle" })).toEqual({ text: "내 게임이 여기에 나와요", button: null, play: false });
    expect(tvView({ kind: "new" }, game, { kind: "idle" })).toEqual({ text: "내 게임이 여기에 나와요", button: "내 게임 찍기", play: false });
    expect(tvView({ kind: "new" }, { ...game, packageOk: false }, { kind: "idle" })).toEqual({ text: "이 게임에는 아직 촬영 도구가 없어요", button: null, play: false });
    expect(tvView({ kind: "new" }, { ...game, clip }, { kind: "idle" })).toEqual({ text: null, button: null, play: false });
    expect(tvView({ kind: "new" }, { ...game, kind: "unity", clip }, { kind: "idle" }).play).toBe(false);
    expect(tvView({ kind: "new" }, { ...game, clip }, { kind: "shooting" })).toEqual({ text: "내 게임을 찍고 있어요…", button: null, play: false });
    expect(tvView({ kind: "new" }, game, { kind: "rejected", text: "유니티에서 게임을 열어 주세요" })).toEqual({ text: "유니티에서 게임을 열어 주세요", button: "내 게임 찍기", play: false });
    expect(tvView({ kind: "new" }, game, { kind: "failed", text: "내 게임을 찍지 못했어요." }).button).toBe("다시 찍기");
    expect(tvView({ kind: "new" }, { ...game, folderOk: false }, { kind: "idle" }).button).toBeNull();
    expect(tvView({ kind: "new" }, { ...game, folderOk: false }, { kind: "failed", text: "내 게임을 찍지 못했어요." }).button).toBeNull();
  });
  it("간단한 게임(파이썬) 시리즈", () => {
    const py = state("py", { ...series("py"), gameKind: "python" });
    expect(homeAction(py, [])).toEqual({ kind: "new" });
    expect(homeAction(py, [ep("wip", "2026-12-03T00:00:00Z", "점프", 0, "py")])).toEqual({ kind: "resume", id: "wip", title: "점프" });
    const game = { seriesId: "py", kind: "python" as const, hasGame: false, folderOk: true, packageOk: true, clip: null, job: null };
    const clip = { url: "/c", capturedAt: "", uiHidden: false, demoMenu: "" };
    expect(tvView({ kind: "new" }, game, { kind: "idle" })).toEqual({ text: "내 게임이 여기에 나와요", button: null, play: false });
    expect(tvView({ kind: "new" }, { ...game, hasGame: true }, { kind: "idle" })).toEqual({ text: "내 게임이 여기에 나와요", button: "내 게임 찍기", play: false });
    expect(tvView({ kind: "new" }, { ...game, hasGame: true, clip }, { kind: "idle" })).toEqual({ text: null, button: null, play: true });
    expect(tvView({ kind: "new" }, { ...game, hasGame: true, clip }, { kind: "shooting" }).play).toBe(false);
    expect(PY_COPY).toEqual({ link: "유니티 없이 간단한 게임 만들기", settings: "간단한 게임 만들기", play: "▶ 해보기" });
  });
  it("촬영이 끝난 뒤의 TV", () => {
    expect(shotEnd({ status: "succeeded" }, false)).toEqual({ phase: { kind: "idle" }, fresh: true });
    expect(shotEnd({ status: "succeeded" }, true)).toEqual({ phase: { kind: "idle" }, fresh: false });
    expect(shotEnd({ status: "failed", error: "유니티에 저장하지 않은 씬 변경이 있어 촬영을 멈췄어요. 저장한 뒤 다시 요청해 주세요." }, false))
      .toEqual({ phase: { kind: "failed", text: "유니티에 저장하지 않은 씬 변경이 있어 촬영을 멈췄어요." }, fresh: false });
    expect(shotEnd({ status: "failed" }, false)).toEqual({ phase: { kind: "failed", text: "내 게임을 찍지 못했어요." }, fresh: false });
    expect(shotEnd({ status: "cancelled", error: "촬영을 취소했어요." }, false)).toEqual({ phase: { kind: "idle" }, fresh: false });
  });
  it("한 줄 더는 하나만", () => {
    const all = { error: "유니티 게임 폴더가 아니에요.", folderOk: false, tvText: "내 게임이 여기에 나와요", resumeTitle: "기둥" };
    expect(extraLine(all)).toEqual({ where: "under", kind: "error", text: "유니티 게임 폴더가 아니에요." });
    expect(extraLine({ ...all, error: "" })).toEqual({ where: "under", kind: "folder", text: "게임 폴더를 찾지 못했어요" });
    expect(extraLine({ ...all, error: "", folderOk: true })).toEqual({ where: "tv", text: "내 게임이 여기에 나와요" });
    expect(extraLine({ error: "", folderOk: true, tvText: null, resumeTitle: "기둥" })).toEqual({ where: "under", kind: "resume", text: "기둥" });
    expect(extraLine({ error: "", folderOk: null, tvText: null, resumeTitle: null })).toBeNull();
  });
  it("첫 문장과 경고", () => {
    expect(firstSentence("유니티가 응답하지 않아요. 유니티에서 게임 프로젝트를 열어 주세요.")).toBe("유니티가 응답하지 않아요.");
    expect(firstSentence("내 게임을 찍지 못했어요. C:\\a.b\\clip.mp4 없음")).toBe("내 게임을 찍지 못했어요.");
    expect(firstSentence("촬영을 취소했어요")).toBe("촬영을 취소했어요");
    const overview = { ...g, context: { series: { id: "g" }, warnings: ["git 저장소가 아니에요"] } } as unknown as SeriesOverview;
    expect(seriesWarnings(overview, "g")).toEqual(["git 저장소가 아니에요"]);
    expect(seriesWarnings(overview, "p")).toEqual([]);
    expect(seriesWarnings(null, "g")).toEqual([]);
  });
  it("로비의 큰 버튼", () => {
    const p = state("p", series("p"));
    expect(lobbyAction(state(null), [])).toEqual({ kind: "connect" });
    expect(lobbyAction(p, [])).toEqual({ kind: "new" });
    expect(lobbyAction(p, [ep("wip", "2026-12-03T00:00:00Z", "기둥", 0, "p")])).toEqual({ kind: "resume", id: "wip", title: "기둥" });
    expect(lobbyPrimary({ kind: "connect" }, null, 0)).toEqual({ title: "기록 시작하기", sub: "내 게임을 연결하고 첫 편을 만들어요" });
    expect(lobbyPrimary({ kind: "new" }, "내 게임", 0)).toEqual({ title: "기록 시작하기", sub: "«내 게임»의 첫 편을 만들어요" });
    expect(lobbyPrimary({ kind: "reuse", id: "a" }, "내 게임", 1).title).toBe("기록 시작하기");
    expect(lobbyPrimary({ kind: "new" }, "내 게임", 2)).toEqual({ title: "새 편 기록하기", sub: "«내 게임»의 다음 편을 만들어요" });
    expect(lobbyPrimary({ kind: "resume", id: "a", title: "기둥" }, "내 게임", 2)).toEqual({ title: "이어서 기록하기", sub: "«기둥» 만들던 편이에요" });
  });
  it("정해 둔 글", () => {
    expect([HOME_COPY.line, HOME_COPY.tagline]).toEqual(["클릭 한번으로 당신의 모든 과정을 영상으로 기록하세요!", "인디게임 개발 과정을 포트폴리오 영상으로"]);
    expect(BUTTON).toEqual({ connect: "내 게임 연결하기", new: "이번 편 만들기", reuse: "이번 편 만들기", resume: "만들던 편 이어서" });
  });
});
