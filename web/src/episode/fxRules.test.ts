import { describe, expect, it } from "vitest";
import { FX_AGAIN, FX_NOTHING, fxCount, fxFailure, fxOn, fxPromise, fxResult, fxRow } from "./fxRules";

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

  it("says what was left out, and offers the settings only when they are the fix", () => {
    expect(fxFailure({ code: "sfx_missing", message: "효과음 묶음을 찾지 못했어요." }))
      .toEqual({ text: "효과음은 넣지 못했어요. 효과음 묶음을 찾지 못했어요.", settings: false });
    expect(fxFailure({ code: "timeout", message: "느려요." }))
      .toEqual({ text: "효과는 넣지 못했어요. 느려요. 영상은 효과 없이 만들었어요.", settings: false });
    expect(fxFailure({ code: "ai_unset", message: "AI를 고르지 않았어요." }).settings).toBe(true);
    expect(fxFailure({ code: "ai_not_connected", message: "연결되지 않았어요." }).settings).toBe(true);
    expect(fxFailure({ code: "fx_encode", message: "효과를 입히다가 문제가 생겼어요." }))
      .toEqual({ text: "효과는 넣지 못했어요. 효과를 입히다가 문제가 생겼어요. 영상은 효과 없이 만들었어요.", settings: false });
  });

  it("shows nothing after making when the video has no effect record", () => {
    expect(fxResult(undefined, true)).toBeNull();
    expect(fxResult(null, true)).toBeNull();
  });

  it("folds the effects that went in, with no line under the buttons", () => {
    const view = fxResult({ items: [{ at: 12, kind: "zoom", label: "" }, { at: 3.2, kind: "sfx", label: "휙" }] }, true);
    expect(view).toEqual({ fold: { title: "넣은 효과 2개", rows: ["0:12 · 줌", "0:03 · 효과음 · 휙"] }, line: "", failure: false, settings: false, again: true });
  });

  it("says when the AI picked no place, with no fold", () => {
    expect(fxResult({ items: [] }, true)).toEqual({ fold: null, line: FX_NOTHING, failure: false, settings: false, again: true });
    expect(FX_NOTHING).toBe("AI가 넣을 자리를 고르지 않았어요.");
    // an engine record without items reads as none
    expect(fxResult({} as never, true)).toEqual({ fold: null, line: FX_NOTHING, failure: false, settings: false, again: true });
  });

  it("shows only the failure line when nothing went in because of an error", () => {
    expect(fxResult({ items: [], error: { code: "ai_unset", message: "AI를 고르지 않았어요." } }, true)).toEqual({
      fold: null, line: "효과는 넣지 못했어요. AI를 고르지 않았어요. 영상은 효과 없이 만들었어요.", failure: true, settings: true, again: true,
    });
  });

  it("shows both the failure line and the fold when sounds were left out and screen effects went in", () => {
    const view = fxResult({ items: [{ at: 0, kind: "fade_in", label: "" }], error: { code: "sfx_missing", message: "효과음 묶음을 찾지 못했어요." } }, true);
    expect(view).toEqual({
      fold: { title: "넣은 효과 1개", rows: ["0:00 · 페이드 인"] },
      line: "효과음은 넣지 못했어요. 효과음 묶음을 찾지 못했어요.", failure: true, settings: false, again: true,
    });
  });

  it("names the quiet link that picks again", () => {
    expect(FX_AGAIN).toBe("↻ 효과 다시 골라 만들기");
  });

  it("offers to pick again only while a switch is on, and keeps the rest about the existing video", () => {
    const items = [{ at: 3.2, kind: "sfx", label: "휙" }];
    expect(fxResult({ items }, true)?.again).toBe(true);
    expect(fxResult({ items: [] }, true)?.again).toBe(true);
    const off = fxResult({ items, error: { code: "timeout", message: "느려요." } }, false);
    expect(off?.again).toBe(false);
    expect(off?.fold).toEqual({ title: "넣은 효과 1개", rows: ["0:03 · 효과음 · 휙"] });
    expect(off?.line).toBe("효과는 넣지 못했어요. 느려요. 영상은 효과 없이 만들었어요.");
    expect(fxResult({ items: [] }, false)).toMatchObject({ line: FX_NOTHING, again: false });
    expect(fxResult(undefined, true)).toBeNull();
  });
});
