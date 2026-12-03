import type { TtsQuote, VoiceLine } from "./episodeTypes";
import { previousInScene, type ScriptLine } from "./lineRules";

/** A line counts once its audio exists; a paid TTS still waiting for its result does not. */
export const isVoiced = (line: { voice: VoiceLine["voice"] }) => !!line.voice?.assetId && line.voice.source !== "tts_pending";

/** The lines I say, in scene order: the voice screen walks these one at a time. */
export const myQueue = (lines: ScriptLine[]) => lines.filter((l) => l.mine);
export const unrecorded = (queue: ScriptLine[]) => queue.filter((l) => !isVoiced(l)).length;

/** Where the screen opens: my first line without a take, or past the last one when every line has one. */
export function firstUnrecorded(queue: ScriptLine[]) {
  const at = queue.findIndex((l) => !isVoiced(l));
  return at < 0 ? queue.length : at;
}

/** One line of mine until I am past the last one; then the other voices while one has no audio; then done. */
export function voiceStage(lines: ScriptLine[], index: number): "mine" | "others" | "done" {
  if (index < myQueue(lines).length) return "mine";
  return lines.some((l) => !l.mine && !isVoiced(l)) ? "others" : "done";
}

/** The dim line above mine: what was said just before in the same scene, only when someone else said it. */
export function cueLine(lines: ScriptLine[], line: ScriptLine): ScriptLine | null {
  const before = previousInScene(lines, lines.indexOf(line));
  return before && !before.mine ? before : null;
}

/** My line's one dark button: record, stop, and once there is a take, on to the next line. */
export function recordButton(line: ScriptLine, recording: boolean, last: boolean): { act: "record" | "stop" | "next"; label: string } {
  if (recording) return { act: "stop", label: "■ 정지" };
  if (!isVoiced(line)) return { act: "record", label: "● 녹음" };
  return { act: "next", label: last ? "다 했어요" : "다음 줄" };
}

/** The pay button takes a press only half a second after the price was asked for, so the second click of a
 *  double click on [TTS 만들기] never pays. */
export const payArmed = (askedAt: number | null, now: number) => askedAt !== null && now - askedAt >= 500;

export const formatUsd = (usd: number) => `$${usd.toFixed(3)}`;
export const ttsSummary = (quote: Pick<TtsQuote, "keys" | "usd">) => `${quote.keys.length}줄 · 약 ${formatUsd(quote.usd)}`;
