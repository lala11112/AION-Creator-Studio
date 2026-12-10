import type { EpisodeProject, VoiceLine } from "./episodeTypes";
import { primaryAction } from "./outlineRules";

/** One spoken line as the engine keys it (studio/voice.py). The screen never works out a key itself. */
export type ScriptLine = { key: string; sceneId: string; sceneIndex: number; speaker: string; text: string; mine: boolean; voice: VoiceLine["voice"] };
/** POST line-edit (studio/lines.py). */
export type LineOp =
  | { op: "change"; key: string; text: string }
  | { op: "remove"; key: string }
  | { op: "insert"; sceneId: string; after: string | null; speaker: string; text: string };

/** What the input takes; the engine takes more so that an older, longer line can still be put back. */
export const LINE_LIMIT = 200;
const SPEAKER = /^\[([^\]\n]{1,20})\]\s*$/;

/** Every speaker's lines in scene order. */
export function allLines(project: EpisodeProject, voice: VoiceLine[]): ScriptLine[] {
  const order = new Map(project.scenes.map((s, i) => [s.id, i]));
  return voice
    .filter((l) => order.has(l.sceneId))
    .sort((a, b) => order.get(a.sceneId)! - order.get(b.sceneId)! || a.index - b.index)
    .map((l) => ({ key: l.key, sceneId: l.sceneId, sceneIndex: order.get(l.sceneId)!, speaker: l.speaker, text: l.text, mine: l.mine, voice: l.voice }));
}

/** The line said just before, only if it is in the same scene. */
export function previousInScene(lines: ScriptLine[], index: number): ScriptLine | null {
  const line = lines[index];
  const before = lines[index - 1];
  return line && before && before.sceneId === line.sceneId ? before : null;
}

export type KeyMode = "view" | "edit" | "end";
type Pressed = { key: string; isComposing: boolean; repeat: boolean };

/** Reading: Enter and → go on, ← goes back. Editing: Enter saves, Esc cancels. The end card ignores Enter, so
 *  walking through with Enter never starts the build. A key held down, or pressed in the middle of a Korean
 *  syllable, does nothing. */
export function keyAction(mode: KeyMode, e: Pressed): "next" | "prev" | "save" | "cancel" | null {
  if (e.isComposing) return null;
  if (mode === "edit") {
    if (e.key === "Enter") return e.repeat ? null : "save";
    return e.key === "Escape" ? "cancel" : null;
  }
  if (e.key === "ArrowLeft") return "prev";
  if (mode === "end") return null;
  if (e.key === "ArrowRight") return "next";
  return e.key === "Enter" && !e.repeat ? "next" : null;
}

/** Undo is the opposite edit. `before` is the list the edit was made on; `key` is what the engine answered. */
export function inverse(op: LineOp, before: ScriptLine[], key: string | null): LineOp {
  if (op.op === "insert") return { op: "remove", key: key! };
  const at = before.findIndex((l) => l.key === op.key);
  const line = before[at];
  if (op.op === "change") return { op: "change", key: key!, text: line.text };
  return { op: "insert", sceneId: line.sceneId, after: previousInScene(before, at)?.key ?? null, speaker: line.speaker, text: line.text };
}

/** The end card's one button: the outline's own button until the episode is confirmed, then the way back. */
export function endAction(confirmed: boolean, gameMode: boolean, prep = false): { label: string; hint?: string; go: "build" | "outline" } {
  if (confirmed) return { label: "줄거리로", go: "outline" };
  return { ...primaryAction("ready", gameMode, "", prep)!, go: "build" };
}

/** Who can say a new line: me first, then the people already speaking in this episode. No new names here. */
export function speakersOf(lines: ScriptLine[], me: string) {
  return [me, ...new Set(lines.map((l) => l.speaker).filter((s) => s !== me))];
}
export function nextSpeaker(speakers: string[], current: string) {
  return speakers[(speakers.indexOf(current) + 1) % speakers.length];
}
export const speakerLabel = (speaker: string, me: string) => (speaker === me ? "나" : speaker);

export function textProblem(text: string, limit = LINE_LIMIT): string | null {
  const line = text.trim();
  if (!line) return '대사를 써 주세요. 줄을 없애려면 "이 줄 빼기"를 눌러요.';
  if (line.length > limit) return `한 줄은 ${limit}자까지예요.`;
  if (/[\r\n]/.test(line)) return "한 줄로 써 주세요.";
  if (SPEAKER.test(line)) return "[이름] 꼴은 말하는 사람 표시라서 대사로 쓸 수 없어요.";
  return null;
}

/** Saving a changed text leaves the line without its voice. A paid TTS still on its way counts as a TTS line. */
export function voiceWarning(line: ScriptLine): string | null {
  const source = line.voice?.source;
  if (source === "record" || source === "file") return "저장하면 이 줄은 다시 녹음해야 해요";
  if (source === "tts" || source === "tts_pending" || source === "tts_submitting") return "저장하면 이 줄 목소리를 다시 만들어야 해요. 새로 결제돼요";
  return null;
}

/** The asset of a scene's clip once I accepted it; before that the card leaves no room for it. */
export function acceptedClip(project: EpisodeProject, sceneId: string): string | null {
  const record = project.production?.scenes?.[sceneId];
  return record?.status === "done" && record.previewAssetId ? record.previewAssetId : null;
}

/** A scene keeps at least one line. */
export const canRemove = (lines: ScriptLine[], line: ScriptLine) => lines.filter((l) => l.sceneId === line.sceneId).length > 1;

/** One edit at a time: while one is on its way, another press (a second Enter) sends nothing and gets `skipped`. */
export async function oneAtATime<T>(flight: { current: boolean }, run: () => Promise<T>, skipped: T): Promise<T> {
  if (flight.current) return skipped;
  flight.current = true;
  try {
    return await run();
  } finally {
    flight.current = false;
  }
}
