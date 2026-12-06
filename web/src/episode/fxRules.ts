import { formatElapsed } from "./progressRules";

/** One effect that went into a finished video (the export's `fx.items`, sorted by time). */
export type FxItem = { at: number; kind: string; label: string };
/** exports[i].fx: present only when a switch was on for that render; `error` only when something was left out. */
export type FxRecord = { items: FxItem[]; error?: { message: string; code: string } };

const KIND: Record<string, string> = {
  sfx: "효과음", fade_in: "페이드 인", fade_out: "페이드 아웃", dip: "장면 전환", zoom: "줌", title: "장면 제목", keyword: "강조 글자",
};
export const FX_AGAIN = "↻ 효과 다시 골라 만들기";
export const FX_NOTHING = "AI가 넣을 자리를 고르지 않았어요.";

type Switches = { fxSound?: boolean; fxScreen?: boolean };
/** A switch is on only when it is exactly true (missing means off). */
export const fxOn = (settings: Switches) => settings.fxSound === true || settings.fxScreen === true;

/** The quiet line before making, so the user knows an AI will be asked; "" when both switches are off. */
export function fxPromise(settings: Switches): string {
  const sound = settings.fxSound === true;
  const screen = settings.fxScreen === true;
  if (sound && screen) return "✨ AI가 효과음과 화면 효과를 넣어요.";
  if (sound) return "✨ AI가 효과음을 넣어요.";
  if (screen) return "✨ AI가 화면 효과를 넣어요.";
  return "";
}

/** "0:03 · 효과음 · 휙": time m:ss rounded down, the kind word (an unknown kind as it is), the label when not empty. */
export function fxRow(item: FxItem): string {
  return [formatElapsed(item.at), KIND[item.kind] ?? item.kind, item.label].filter(Boolean).join(" · ");
}

export const fxCount = (record: FxRecord) => `넣은 효과 ${record.items.length}개`;

/** What was left out (`text`, the strong line) and why (`reason`, the engine's message as it came, shown quieter
 *  under it; "" for the one-line `sfx_missing`); `settings` when the settings are the fix (no AI chosen, or not connected). */
export function fxFailure(error: { message: string; code: string }): { text: string; reason: string; settings: boolean } {
  if (error.code === "sfx_missing") return { text: "효과음은 넣지 못했어요. 효과음 묶음을 찾지 못했어요.", reason: "", settings: false };
  return {
    text: "효과는 넣지 못했어요. 영상은 효과 없이 만들었어요.",
    reason: error.message,
    settings: error.code === "ai_unset" || error.code === "ai_not_connected",
  };
}

/** What the finished screen shows from the latest export's `fx`; null (nothing at all) when it has none.
 *  fold: the effects that went in. line (+ reason): the failure, or that nothing was picked ("" when neither).
 *  again: the quiet "pick again" link shows only while a switch is on (with both off it would make a video without
 *  effects), and not when only sounds are on and the sound set is missing (it could never pick anything);
 *  it goes inside the fold when there is one, else beside the line. */
export function fxResult(record: FxRecord | null | undefined, settings: Switches) {
  if (!record) return null;
  const items = Array.isArray(record.items) ? record.items : [];
  const fold = items.length ? { title: fxCount({ items }), rows: items.map(fxRow) } : null;
  if (record.error) {
    const failure = fxFailure(record.error);
    const again = fxOn(settings) && !(record.error.code === "sfx_missing" && settings.fxScreen !== true);
    return { fold, line: failure.text, reason: failure.reason, failure: true, settings: failure.settings, again };
  }
  return { fold, line: fold ? "" : FX_NOTHING, reason: "", failure: false, settings: false, again: fxOn(settings) };
}

/** The ✨ line on the finished screen: not while a failure or "nothing picked" line speaks for the latest video. */
export const fxPromiseFinished = (settings: Switches, result: ReturnType<typeof fxResult>) => (result?.line ? "" : fxPromise(settings));
