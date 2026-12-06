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

/** One line of mine until I am past the last one; then the voices TTS makes while one has no audio (the other
 *  speakers', and mine too once I asked for TTS instead of recording); then done. */
export function voiceStage(lines: ScriptLine[], index: number, withMine = false): "mine" | "others" | "done" {
  if (index < myQueue(lines).length) return "mine";
  return lines.some((l) => (withMine || !l.mine) && !isVoiced(l)) ? "others" : "done";
}

/** The small label on a line: where its voice came from, or what it still waits for. */
export function voiceChip(line: { mine: boolean; voice: VoiceLine["voice"] }, withMine = false): string {
  const source = line.voice?.source;
  if (isVoiced(line)) return source === "file" ? "파일 연결됨" : source === "record" ? "녹음됨" : "TTS 완료";
  if (source === "tts_pending") return "결과 기다림";
  if (source === "tts_submitting") return "접수 확인 필요";
  if (source === "tts_failed") return "TTS 실패";
  return line.mine && !withMine ? "녹음 전" : "TTS 전";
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
/** The free PC voice shows no amount: nothing is paid. */
export const ttsSummary = (quote: Pick<TtsQuote, "keys" | "usd" | "local">) =>
  quote.local ? `${quote.keys.length}줄` : `${quote.keys.length}줄 · 약 ${formatUsd(quote.usd)}`;

/** studio/tts.py PC_VOICE: Windows' own Korean voice, free, needs no fal key. */
export const PC_VOICE = "pc-voice";

/** The PC voice's one button: no amount and no confirm step; off with the reason while this PC lacks a Korean voice. */
export function ttsAction(quote: Pick<TtsQuote, "local" | "localReady" | "localProblem">): { label: string; note: string; disabled: boolean } {
  const ready = !!quote.localReady;
  return { label: "PC 목소리로 만들기", note: ready ? "무료예요. 이 PC의 목소리로 읽어요." : quote.localProblem ?? "", disabled: !ready };
}

/** Settings show the per-speaker voice names only for a paid model; with the PC voice they stay saved, unseen. */
export const asksVoiceNames = (ttsModel: string) => ttsModel !== PC_VOICE;

/** The quiet way to switch to the free PC voice: on every resting paid card (ready, voice names missing, no fal key,
 *  after a failure). Not while a job runs or the pay button is armed, not while paid results are still owed or
 *  uncertain, and not when the PC voice is chosen already. Whether Windows has a Korean voice is said by the card the
 *  switch lands on. */
export const offerPcVoice = (quote: Pick<TtsQuote, "local" | "pending" | "uncertain">, state: { busy: boolean; confirming: boolean }) =>
  !quote.local && !state.busy && !state.confirming && !quote.pending && !quote.uncertain;
