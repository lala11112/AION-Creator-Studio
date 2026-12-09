import { describe, expect, it } from "vitest";
import type { EpisodeProject, EpisodeScene, SceneBuild } from "./episodeTypes";
import {
  PY_FAILED, STATUS_LABEL, TRY_LABEL, acceptLabel, boardState, canResume, checkPrimary, doneNotice, isLastScene, jobScene, needsBuild, noticeParts,
  objectParticle,
  pendingDecision, readinessProblems, reshootChoice, rowNeedsSettings, rowTool, sceneDetails, sceneLinks, sceneListHint, showsReshootLink,
  startLabel, statusLabel, statusOf, stoppedText, subjectParticle, toolIsReady, toolOfCode, toolOpenLabel, toolOpeningText, toolReadyText,
  uiNotice, undoLabel,
} from "./productionRules";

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

  it("shows one of five states and the scene it is about", () => {
    expect(boardState(project(), false)).toMatchObject({ state: "waiting", total: 2, left: 2 });
    expect(boardState(project({ s1: { status: "preview" } }), false)).toMatchObject({ state: "check", number: 1, position: 1, total: 2 });
    expect(boardState(project({ s1: { status: "preview" } }), false).scene?.id).toBe("s1");
    expect(boardState(project({ s1: { status: "done" }, s3: { status: "needs_check" } }), false)).toMatchObject({ state: "failed", number: 3, position: 2 });
    expect(boardState(project({ s1: { status: "done" }, s3: { status: "reverted" } }), false)).toMatchObject({ state: "done", left: 0 });
    expect(boardState(project({ s1: { status: "done" } }), false)).toMatchObject({ state: "waiting", left: 1 });
    // a running job is shown even while an earlier scene's record still says something else
    expect(boardState(project({ s1: { status: "done" }, s3: { status: "running" } }), true)).toMatchObject({ state: "running", number: 3, position: 2 });
    // before the reload, the job's own message says which scene it is on
    expect(boardState(project({ s1: { status: "done" } }), true, "장면 3 · 딸깍 PD가 유니티 테스트를 돌려요").number).toBe(3);
    expect(boardState(project(), true).number).toBe(1);
    // an episode without any game cut has nothing to make
    const plain = { ...project(), scenes: [project().scenes[1]] };
    expect(boardState(plain, false)).toMatchObject({ state: "done", total: 0 });
  });

  it("names the dark button after what comes next", () => {
    expect(acceptLabel(false)).toBe("이대로 쓰고 다음 장면");
    expect(acceptLabel(true)).toBe("이대로 쓰고 목소리 넣기");
    expect(isLastScene(project({ s1: { status: "preview" } }), "s1")).toBe(false); // s3 still waits: accepting runs on
    expect(isLastScene(project({ s1: { status: "done" }, s3: { status: "preview" } }), "s3")).toBe(true);
    expect(isLastScene(project({ s1: { status: "needs_check" }, s3: { status: "preview" } }), "s3")).toBe(false);
    expect(startLabel(project())).toBe("만들기 시작");
    expect(startLabel(project({ s1: { status: "done" } }))).toBe("이어서 만들기");
    expect(startLabel(project({ s1: { status: "interrupted" } }))).toBe("이어서 만들기");
  });

  it("offers to skip a scene that changed nothing, and says when the game's text could not be hidden", () => {
    const build = (more: Partial<SceneBuild>): SceneBuild => ({ status: "preview", ...more });
    expect(undoLabel(build({ commit: "abc" }))).toBe("되돌리기");
    expect(undoLabel(build({ commit: null }))).toBe("이 장면 건너뛰기");
    const clip = { path: "a.mp4", seconds: 8, demoRan: true, uiHidden: false, demoMenu: "" };
    expect(uiNotice(build({ clip }))).toBe("글자를 숨기지 못했어요");
    expect(uiNotice(build({ clip: { ...clip, uiHidden: true } }))).toBe("");
    expect(uiNotice(build({ clip, showUi: true }))).toBe(""); // the text was asked for
    expect(uiNotice(build({ clip: null }))).toBe("");
  });

  it("offers to film the clip again the other way round, and the same way when there is no clip", () => {
    const build = (more: Partial<SceneBuild>): SceneBuild => ({ status: "preview", ...more });
    const clip = { path: "a.mp4", seconds: 8, demoRan: true, uiHidden: true, demoMenu: "" };
    expect(reshootChoice(build({ clip }))).toEqual({ label: "글자 넣어 다시 찍기", showUi: true });
    expect(reshootChoice(build({ clip: { ...clip, uiHidden: false }, showUi: true }))).toEqual({ label: "글자 빼고 다시 찍기", showUi: false });
    // Asked for without the text, but the text is in it: the same press tries to hide it again.
    expect(reshootChoice(build({ clip: { ...clip, uiHidden: false } }))).toEqual({ label: "글자 빼고 다시 찍기", showUi: false });
    expect(reshootChoice(build({ clip: null }))).toEqual({ label: "다시 찍기", showUi: false });
    expect(reshootChoice(build({ showUi: true }))).toEqual({ label: "다시 찍기", showUi: true });
  });

  it("says in the fold's own line how far the scenes are, so the list rarely needs opening", () => {
    expect(sceneListHint(project())).toBe("장면 3개");
    expect(sceneListHint(project({ s1: { status: "preview" } }))).toBe("장면 3개");
    expect(sceneListHint(project({ s1: { status: "done" } }))).toBe("장면 3개 · 1개 완료");
    // a skipped scene was not made
    expect(sceneListHint(project({ s1: { status: "done" }, s3: { status: "reverted" } }))).toBe("장면 3개 · 1개 완료");
    expect(sceneListHint(project({ s1: { status: "done" }, s3: { status: "done" } }))).toBe("장면 3개 · 모두 완료");
    // an episode without any game cut has nothing to count
    expect(sceneListHint({ ...project(), scenes: [project().scenes[1]] })).toBe("장면 1개");
  });

  it("shows only the readiness checks that failed and matter to this episode", () => {
    const rows = [
      { id: "unity", ok: true, message: "유니티가 켜져 있어요." }, { id: "obs", ok: false, message: "OBS를 켜 주세요." },
      { id: "claude", ok: false, message: "Claude Code를 설치해 주세요." }, { id: "git", ok: true, message: "깨끗해요." },
    ];
    // s1 has a development cut still to make: OBS records it, so a closed OBS is a problem
    expect(readinessProblems(rows, project()).map((r) => r.id)).toEqual(["obs", "claude"]);
    expect(readinessProblems(rows, project({ s1: { status: "needs_check" } })).map((r) => r.id)).toEqual(["obs", "claude"]);
    // once that scene is made (or skipped) nothing is left for OBS to record
    expect(readinessProblems(rows, project({ s1: { status: "done" } })).map((r) => r.id)).toEqual(["claude"]);
    expect(readinessProblems(rows, project({ s1: { status: "reverted" } })).map((r) => r.id)).toEqual(["claude"]);
    expect(readinessProblems(rows.map((r) => ({ ...r, ok: true })), project())).toEqual([]);
    expect(readinessProblems([], project())).toEqual([]);
  });

  it("keeps a scene's details in three short lines for the row that is opened", () => {
    const tasks = [
      { id: "a", kind: "implement", cutId: null, label: "AI가 게임 고치기", status: "waiting" },
      { id: "b", kind: "screen", cutId: "c1", label: "화면 녹화", status: "waiting", code: "S2-C1" },
      { id: "c", kind: "record", cutId: null, label: "내 대사 녹음 3줄", status: "waiting" },
    ];
    expect(sceneDetails(null, tasks)).toEqual({ said: "", tasks: "AI가 게임 고치기 · S2-C1 화면 녹화 · 내 대사 녹음 3줄", more: "" });
    expect(sceneDetails({ status: "done", summary: "구르기를 넣었어요.", tests: { passed: 14, failed: 0 }, recording: { path: "D:/rec/a.mkv" } }, tasks))
      .toEqual({ said: "구르기를 넣었어요.", tasks: "AI가 게임 고치기 · S2-C1 화면 녹화 · 내 대사 녹음 3줄", more: "테스트 14개 통과 · 개발 과정 녹화: D:/rec/a.mkv" });
    // what went wrong comes before what the AI said
    expect(sceneDetails({ status: "needs_check", summary: "고쳤어요.", error: "테스트를 통과하지 못했어요.", stash: "stash@{0}" }, []))
      .toEqual({ said: "테스트를 통과하지 못했어요.", tasks: "", more: "실패한 시도는 git stash(stash@{0})에 있어요" });
  });

  it("offers to take up a stopped Unity scene only when its attempt was kept", () => {
    expect(canResume("unity", { status: "needs_check", stash: "stash@{0}" })).toBe(true);
    expect(canResume("unity", { status: "needs_check", stash: null })).toBe(false);
    expect(canResume("unity", { status: "needs_check" })).toBe(false);
    expect(canResume("unity", { status: "preview", stash: "stash@{0}" })).toBe(false);
    expect(canResume("python", { status: "needs_check", stash: "stash@{0}" })).toBe(false);
    expect(canResume("unity", null)).toBe(false);
    // It ends like a built scene: the notice says the scene is ready, or that it stopped again.
    expect(doneNotice("production-resume", "succeeded", { state: "check", number: 5 })?.title).toBe("장면 5가 준비됐어요");
    expect(doneNotice("production-resume", "succeeded", { state: "failed", number: 5 })?.title).toBe("장면 5에서 멈췄어요");
  });

  it("offers try-it for a filmed Python scene and the reshoot only after a failed film", () => {
    const clip = { path: "D:/a.mp4", seconds: 8, demoRan: true, uiHidden: false, demoMenu: "" };
    expect(sceneLinks("python", { status: "preview", clip })).toEqual({ reshoot: false, tryIt: true });
    expect(sceneLinks("python", { status: "preview", clip: null, previewError: "게임이 실행되지 않았어요." })).toEqual({ reshoot: true, tryIt: false });
    expect(sceneLinks("unity", { status: "preview", clip: { ...clip, uiHidden: true } })).toEqual({ reshoot: true, tryIt: false });
    expect(sceneLinks("unity", { status: "preview", clip: null })).toEqual({ reshoot: false, tryIt: false });
    expect([TRY_LABEL, PY_FAILED]).toEqual(["▶ 직접 해보기", "게임이 실행되지 않았어요."]);
  });

  it("says the Python failure line only when the scene carries an error", () => {
    expect(stoppedText("python", { status: "needs_check", error: "게임이 실행되지 않았어요.", detail: "Traceback" })).toBe(PY_FAILED);
    // an interrupted scene (the app closed mid-scene) has no error: it says what an interrupted Unity scene says
    expect(stoppedText("python", { status: "interrupted", error: null })).toBe(stoppedText("unity", { status: "interrupted", error: null }));
    expect(stoppedText("python", { status: "interrupted" })).toBe("");
    expect(stoppedText("unity", { status: "needs_check", error: "테스트를 통과하지 못했어요." })).toBe("테스트를 통과하지 못했어요.");
  });

  it("says the AI's own sentence when a Python scene stopped on an AI error (F2)", () => {
    expect(stoppedText("python", { status: "needs_check", error: "Gemini: 사용 한도에 닿았어요.", errorCode: "failed" }))
      .toBe("Gemini: 사용 한도에 닿았어요.");
    expect(stoppedText("python", { status: "needs_check", error: "게임이 실행되지 않았어요.", errorCode: null, detail: "Traceback" })).toBe(PY_FAILED);
    expect(stoppedText("python", { status: "interrupted", error: null, errorCode: null })).toBe("");
  });

  it("offers the reshoot link of a Python preview without a clip (F4)", () => {
    expect(showsReshootLink("python", { status: "preview", clip: null, previewError: PY_FAILED })).toBe(true);
    const clip = { path: "D:/a.mp4", seconds: 8, demoRan: true, uiHidden: false, demoMenu: "" };
    expect(showsReshootLink("python", { status: "preview", clip })).toBe(false);
    expect(showsReshootLink("unity", { status: "preview", clip })).toBe(true);
    expect(showsReshootLink("unity", { status: "preview", clip: null })).toBe(false);
  });

  it("says the game is being made, not fixed, in a Python series (F11)", () => {
    expect(statusLabel("python", "running")).toBe("AI가 만드는 중");
    expect(statusLabel("unity", "running")).toBe("AI가 고치는 중");
    expect(statusLabel("", "running")).toBe("AI가 고치는 중");
    expect(statusLabel("python", "done")).toBe(STATUS_LABEL.done);
  });

  it("offers the settings beside a failed AI row only (F14)", () => {
    expect(rowNeedsSettings({ id: "ai", ok: false, message: "쓸 AI를 골라 주세요." })).toBe(true);
    expect(rowNeedsSettings({ id: "ai", ok: true, message: "" })).toBe(false);
    for (const id of ["unity", "obs", "git"]) expect(rowNeedsSettings({ id, ok: false, message: "x" })).toBe(false);
  });

  it("picks the particle after a scene number", () => {
    expect([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 20].map(objectParticle).join("")).toBe("을를을를를을을을를을를을");
  });

  it("reads which scene a production job is on, so the board reloads when it moves on", () => {
    expect(jobScene("장면 1 · OBS 녹화를 시작했어요")).toBe("1");
    expect(jobScene("장면 12 · 딸깍 PD가 유니티 테스트를 돌려요")).toBe("12");
    expect(jobScene("장면 2 · 장면 3 얘기")).toBe("2");
    for (const message of ["", undefined, "대기 중", "다음 장면 1 · 준비"]) expect(jobScene(message)).toBeNull();
  });

  it("knows which program a refused start is waiting for, and offers to open it (review 1)", () => {
    expect(toolOfCode("unity_closed")).toBe("unity");
    expect(toolOfCode("obs_closed")).toBe("obs");
    expect(toolOfCode("ai_unset")).toBeNull();
    expect(toolOfCode(undefined)).toBeNull();
    expect(toolOfCode(null)).toBeNull();
    expect(rowTool({ id: "unity", ok: false, message: "유니티에서 게임 프로젝트를 열어 주세요." })).toBe("unity");
    expect(rowTool({ id: "obs", ok: false, message: "OBS를 켜 주세요." })).toBe("obs");
    expect(rowTool({ id: "unity", ok: true, message: "유니티가 켜져 있어요." })).toBeNull();
    expect(rowTool({ id: "git", ok: false, message: "x" })).toBeNull();
    expect(rowTool({ id: "ai", ok: false, message: "x" })).toBeNull();
    expect(toolIsReady([{ id: "unity", ok: false, message: "유니티에서 게임 프로젝트를 열어 주세요." }], "unity")).toBe(false);
    expect(toolIsReady([{ id: "unity", ok: true, message: "유니티가 켜져 있어요." }], "unity")).toBe(true);
    expect(toolIsReady([{ id: "unity", ok: false, message: "x" }], "obs")).toBe(true); // no obs row
    expect(toolIsReady([], "unity")).toBe(true);
    expect([toolOpenLabel("unity"), toolOpenLabel("obs")]).toEqual(["유니티 열기", "OBS 열기"]);
    expect([toolOpeningText("unity"), toolOpeningText("obs")]).toEqual(["유니티를 여는 중이에요. 1~2분 걸려요.", "OBS를 여는 중이에요."]);
    expect([toolReadyText("unity"), toolReadyText("obs")]).toEqual(["✓ 유니티가 켜졌어요.", "✓ OBS가 켜졌어요."]);
  });

  it("keeps an error visible while a program is opening (final review)", () => {
    const none = { error: false, openButton: false, opening: false, note: false };
    // opening, nothing failed: the opening line only
    expect(noticeParts("", "opening", "")).toEqual({ ...none, opening: true });
    // opening, then another press failed: the error (without the open button, it is being opened) and the opening line
    expect(noticeParts("되돌리지 못했어요.", "opening", "")).toEqual({ ...none, error: true, opening: true });
    // closed (the refusal carried unity_closed/obs_closed): the refusal with the open button, as today
    expect(noticeParts("유니티에서 게임 프로젝트를 열어 주세요.", "closed", "")).toEqual({ ...none, error: true, openButton: true });
    expect(noticeParts("", "closed", "")).toEqual(none);
    // ready (no tool): the error alone, else the ✓ note
    expect(noticeParts("x", null, "✓ 유니티가 켜졌어요.")).toEqual({ ...none, error: true });
    expect(noticeParts("", null, "✓ 유니티가 켜졌어요.")).toEqual({ ...none, note: true });
    expect(noticeParts("", null, "")).toEqual(none);
  });

  it("picks 이/가 after a scene number", () => {
    expect([1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(subjectParticle).join("")).toBe("이가이가가이이이가이");
  });

  it("says what a finished production job left to do, for the notice when the window is behind (review 2)", () => {
    expect(doneNotice("production-start", "succeeded", { state: "check", number: 2 }))
      .toEqual({ title: "장면 2가 준비됐어요", body: "딸깍 PD · 확인하러 가기" });
    expect(doneNotice("production-start", "succeeded", { state: "check", number: 1 })?.title).toBe("장면 1이 준비됐어요");
    expect(doneNotice("production-start", "failed", { state: "failed", number: 3 }))
      .toEqual({ title: "장면 3에서 멈췄어요", body: "딸깍 PD · 확인하러 가기" });
    expect(doneNotice("production-start", "succeeded", { state: "done" }))
      .toEqual({ title: "장면을 다 만들었어요", body: "딸깍 PD · 목소리 넣으러 가기" });
    expect(doneNotice("production-reshoot", "succeeded", { state: "check", number: 2 })).toBeNull();
    expect(doneNotice("production-start", "cancelled", { state: "check", number: 2 })).toBeNull();
    expect(doneNotice("production-start", "failed", { state: "waiting" }))
      .toEqual({ title: "제작이 멈췄어요", body: "딸깍 PD · 확인하러 가기" });
    expect(doneNotice("production-start", "succeeded", { state: "waiting" })).toBeNull();
    expect(doneNotice("production-start", undefined, { state: "running", number: 1 })).toBeNull();
  });

  it("makes reshoot the dark button when the scene has no clip (review 5)", () => {
    expect(checkPrimary({ previewAssetId: "a1" })).toBe("accept");
    expect(checkPrimary({})).toBe("reshoot");
    expect(checkPrimary({ previewAssetId: null })).toBe("reshoot");
    expect(acceptLabel(false)).toBe("이대로 쓰고 다음 장면");
    expect(acceptLabel(true)).toBe("이대로 쓰고 목소리 넣기");
    expect(acceptLabel(false, false)).toBe("영상 없이 넘어가기");
    expect(acceptLabel(true, false)).toBe("영상 없이 넘어가기");
  });
});
