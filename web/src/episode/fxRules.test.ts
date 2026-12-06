import { describe, expect, it } from "vitest";
import { FX_AGAIN, FX_NOTHING, fxCount, fxFailure, fxOn, fxPromise, fxPromiseFinished, fxResult, fxRow } from "./fxRules";

const BOTH = { fxSound: true, fxScreen: true };

describe("fxRules", () => {
  it("says before making which effects an AI will put in, and nothing when both switches are off", () => {
    expect(fxPromise({ fxSound: true, fxScreen: true })).toBe("✨ AI가 효과음과 화면 효과를 넣어요.");
    expect(fxPromise({ fxSound: true })).toBe("✨ AI가 효과음을 넣어요.");
    expect(fxPromise({ fxSound: true, fxScreen: false })).toBe("✨ AI가 효과음을 넣어요.");
    expect(fxPromise({ fxScreen: true })).toBe("✨ AI가 화면 효과를 넣어요.");
    expect(fxPromise({})).toBe("");
    expect(fxPromise({ fxSound: false, fxScreen: false })).toBe("");
    // settings written by hand or by an older engine: only exactly true turns a switch on
    expect(fxPromise({ fxSound: "true", fxScreen: 1 } as never)).toBe("");
    expect(fxOn({})).toBe(false);
    expect(fxOn({ fxScreen: true })).toBe(true);
  });

  it("writes one row per effect: time m:ss rounded down, kind word, label when there is one", () => {
    expect(fxRow({ at: 3.2, kind: "sfx", label: "휙" })).toBe("0:03 · 효과음 · 휙");
    expect(fxRow({ at: 72.9, kind: "zoom", label: "" })).toBe("1:12 · 줌");
    expect(fxRow({ at: 0, kind: "fade_in", label: "" })).toBe("0:00 · 페이드 인");
    expect(fxRow({ at: 80, kind: "fade_out", label: "" })).toBe("1:20 · 페이드 아웃");
    expect(fxRow({ at: 62, kind: "dip", label: "" })).toBe("1:02 · 장면 전환");
    expect(fxRow({ at: 40, kind: "title", label: "보스 등장" })).toBe("0:40 · 장면 제목 · 보스 등장");
    expect(fxRow({ at: 12, kind: "keyword", label: "진짜 됐다" })).toBe("0:12 · 강조 글자 · 진짜 됐다");
    expect(fxRow({ at: 5, kind: "sparkle", label: "" })).toBe("0:05 · sparkle");
  });

  it("counts what was put in", () => {
    const items = [{ at: 0, kind: "fade_in", label: "" }, { at: 3.2, kind: "sfx", label: "휙" }, { at: 12, kind: "zoom", label: "" }];
    expect(fxCount({ items })).toBe("넣은 효과 3개");
  });

  it("says what was left out on one strong line and the engine's reason, as it came, on a quieter one", () => {
    expect(fxFailure({ code: "sfx_missing", message: "효과음 묶음을 찾지 못했어요." }))
      .toEqual({ text: "효과음은 넣지 못했어요. 효과음 묶음을 찾지 못했어요.", reason: "", settings: false });
    // the real timeout line: the router's AI name in front, two sentences
    const timeout = "Claude Code: 정해진 시간 안에 답하지 못했어요. 자동으로 다시 보내지 않았어요.";
    expect(fxFailure({ code: "timeout", message: timeout }))
      .toEqual({ text: "효과는 넣지 못했어요. 영상은 효과 없이 만들었어요.", reason: timeout, settings: false });
    expect(fxFailure({ code: "ai_unset", message: "AI를 고르지 않았어요." }).settings).toBe(true);
    expect(fxFailure({ code: "ai_not_connected", message: "연결되지 않았어요." }).settings).toBe(true);
    expect(fxFailure({ code: "fx_encode", message: "효과를 입히다가 문제가 생겼어요." }))
      .toEqual({ text: "효과는 넣지 못했어요. 영상은 효과 없이 만들었어요.", reason: "효과를 입히다가 문제가 생겼어요.", settings: false });
    expect(fxFailure({ code: "failed", message: "효과 자리를 고르다가 문제가 생겼어요." }).reason).toBe("효과 자리를 고르다가 문제가 생겼어요.");
  });

  it("shows nothing after making when the video has no effect record", () => {
    expect(fxResult(undefined, BOTH)).toBeNull();
    expect(fxResult(null, BOTH)).toBeNull();
  });

  it("folds the effects that went in, with no line under the buttons", () => {
    const view = fxResult({ items: [{ at: 12, kind: "zoom", label: "" }, { at: 3.2, kind: "sfx", label: "휙" }] }, BOTH);
    expect(view).toEqual({
      fold: { title: "넣은 효과 2개", rows: ["0:12 · 줌", "0:03 · 효과음 · 휙"] }, line: "", reason: "", failure: false, settings: false, again: true,
    });
  });

  it("says when the AI picked no place, with no fold", () => {
    expect(fxResult({ items: [] }, BOTH)).toEqual({ fold: null, line: FX_NOTHING, reason: "", failure: false, settings: false, again: true });
    expect(FX_NOTHING).toBe("AI가 넣을 자리를 고르지 않았어요.");
    // an engine record without items reads as none
    expect(fxResult({} as never, BOTH)).toEqual({ fold: null, line: FX_NOTHING, reason: "", failure: false, settings: false, again: true });
  });

  it("shows only the failure line when nothing went in because of an error", () => {
    expect(fxResult({ items: [], error: { code: "ai_unset", message: "AI를 고르지 않았어요." } }, BOTH)).toEqual({
      fold: null, line: "효과는 넣지 못했어요. 영상은 효과 없이 만들었어요.", reason: "AI를 고르지 않았어요.", failure: true, settings: true, again: true,
    });
  });

  it("shows both the failure line and the fold when sounds were left out and screen effects went in", () => {
    const view = fxResult({ items: [{ at: 0, kind: "fade_in", label: "" }], error: { code: "sfx_missing", message: "효과음 묶음을 찾지 못했어요." } }, BOTH);
    expect(view).toEqual({
      fold: { title: "넣은 효과 1개", rows: ["0:00 · 페이드 인"] },
      line: "효과음은 넣지 못했어요. 효과음 묶음을 찾지 못했어요.", reason: "", failure: true, settings: false, again: true,
    });
  });

  it("offers no pick-again when only sounds are on and the sound set is missing: it could never pick", () => {
    const missing = { items: [], error: { code: "sfx_missing", message: "효과음 묶음을 찾지 못했어요." } };
    expect(fxResult(missing, { fxSound: true })?.again).toBe(false);
    expect(fxResult(missing, { fxSound: true, fxScreen: false })?.again).toBe(false);
    expect(fxResult(missing, BOTH)?.again).toBe(true);
    expect(fxResult(missing, { fxScreen: true })?.again).toBe(true);
    // another failure with sounds only can still pick next time
    expect(fxResult({ items: [], error: { code: "timeout", message: "느려요." } }, { fxSound: true })?.again).toBe(true);
  });

  it("hides the ✨ line on the finished screen while a failure or 'nothing picked' line is shown", () => {
    const failed = fxResult({ items: [], error: { code: "timeout", message: "느려요." } }, BOTH);
    expect(fxPromiseFinished(BOTH, failed)).toBe("");
    expect(fxPromiseFinished(BOTH, fxResult({ items: [] }, BOTH))).toBe("");
    const missing = fxResult({ items: [{ at: 0, kind: "fade_in", label: "" }], error: { code: "sfx_missing", message: "x" } }, BOTH);
    expect(fxPromiseFinished(BOTH, missing)).toBe("");
    // every other state: as before
    expect(fxPromiseFinished(BOTH, fxResult({ items: [{ at: 0, kind: "fade_in", label: "" }] }, BOTH))).toBe("✨ AI가 효과음과 화면 효과를 넣어요.");
    expect(fxPromiseFinished({ fxSound: true }, null)).toBe("✨ AI가 효과음을 넣어요.");
    expect(fxPromiseFinished({}, null)).toBe("");
  });

  it("names the quiet link that picks again", () => {
    expect(FX_AGAIN).toBe("↻ 효과 다시 골라 만들기");
  });

  it("offers to pick again only while a switch is on, and keeps the rest about the existing video", () => {
    const items = [{ at: 3.2, kind: "sfx", label: "휙" }];
    expect(fxResult({ items }, BOTH)?.again).toBe(true);
    expect(fxResult({ items: [] }, BOTH)?.again).toBe(true);
    const off = fxResult({ items, error: { code: "timeout", message: "느려요." } }, {});
    expect(off?.again).toBe(false);
    expect(off?.fold).toEqual({ title: "넣은 효과 1개", rows: ["0:03 · 효과음 · 휙"] });
    expect(off?.line).toBe("효과는 넣지 못했어요. 영상은 효과 없이 만들었어요.");
    expect(off?.reason).toBe("느려요.");
    expect(fxResult({ items: [] }, { fxSound: false, fxScreen: false })).toMatchObject({ line: FX_NOTHING, again: false });
    expect(fxResult(undefined, BOTH)).toBeNull();
  });
});
