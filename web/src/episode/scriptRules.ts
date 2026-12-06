import type { CutSource, EpisodeProject } from "./episodeTypes";
import type { GameKind } from "./seriesRules";

/** The game cut kinds a series can film, and whether a game cut offers camera views. A Python game is filmed only as
 *  its automatic demo, from its one fixed view (design 6.3); a series without a game films no game cuts. */
export function gameCuts(kind: GameKind): { sources: CutSource[]; cameras: boolean } {
  if (kind === "python") return { sources: ["demo"], cameras: false };
  if (kind === "unity") return { sources: ["dev", "demo", "camera"], cameras: true };
  return { sources: [], cameras: true };
}

/** "＋ 화면 추가" adds a game cut only in a Unity series: in a Python series only a scene's own first demo cut gets
 *  the scene clip, so an added cut is the plain one a series without a game gets. */
export const addsGameCut = (kind: GameKind) => kind === "unity";

/** Cuts the 완성 screen offers to film automatically: none in a Python series (that filming is Unity's; such a cut
 *  goes in as a card, as any cut without footage does). */
export const autoCaptureCount = (kind: GameKind, cuts: { kind: string; footage?: unknown }[]) =>
  kind === "python" ? 0 : cuts.filter((c) => c.kind === "capture" && !c.footage).length;

const SPEAKER = /^\[([^\]\n]{1,20})\]\s*$/;

/** Spoken lines in order; a line belongs to the last [speaker] above it (same rule as studio/production.py). */
export function speakerLines(script: string): { speaker: string; text: string }[] {
  const lines: { speaker: string; text: string }[] = [];
  let speaker = "";
  for (const raw of script.split(/\r?\n/)) {
    const line = raw.trim();
    const match = SPEAKER.exec(line);
    if (match) speaker = match[1].trim();
    else if (line && speaker) lines.push({ speaker, text: line });
  }
  return lines;
}

export const countLines = (script: string, speaker: string) => speakerLines(script).filter((l) => l.speaker === speaker).length;

type StoredVoice = { source?: string; assetId?: string };

/** What a new draft leaves behind: every scene and cut gets a new id, so takes, paid TTS, built scenes and
 *  captures keyed by the old ids stop applying (the files themselves stay in the project). */
export function redraftLoss(project: EpisodeProject) {
  const voice = Object.values(((project.voice as { lines?: Record<string, StoredVoice> } | undefined)?.lines) ?? {});
  const current = new Set(project.scenes.map((s) => s.id));
  const built = Object.entries(project.production?.scenes ?? {})
    .filter(([id, record]) => current.has(id) && ["done", "preview", "needs_check"].includes(record.status));
  return {
    takes: voice.filter((v) => (v.source === "record" || v.source === "file") && v.assetId).length,
    tts: voice.filter((v) => v.source === "tts" && v.assetId).length,
    built: built.length,
    captures: Object.keys(((project.footage as { cuts?: Record<string, unknown> } | undefined)?.cuts) ?? {}).length,
  };
}

/** Whether a new draft would throw away something the user made or decided; only then the screen asks first.
 *  A fresh outline nobody touched is replaced without a question. Scenes that are not known to be such a draft
 *  (an episode from before the mark, a project of the old editor) count as made by hand. */
export function redraftAsks(project: EpisodeProject) {
  if (!project.scenes.length) return false;
  if (!project.episode?.draftedAt) return true;
  const loss = redraftLoss(project);
  return !!project.episode?.confirmedAt || !!project.episode?.linesEditedAt || loss.takes + loss.tts + loss.built + loss.captures > 0;
}

export function redraftQuestion(loss: ReturnType<typeof redraftLoss>, confirmed: boolean) {
  const parts = [
    loss.takes ? `녹음 ${loss.takes}줄` : "", loss.tts ? `유료 TTS ${loss.tts}줄` : "",
    loss.built ? `제작 결과 ${loss.built}장면` : "", loss.captures ? `촬영 ${loss.captures}컷` : "",
  ].filter(Boolean);
  const lines = ["지금 장면을 새 초안으로 바꿀까요? 고친 대사도 바뀌어요."];
  if (parts.length) lines.push(`이미 만든 것(${parts.join(" · ")})은 새 장면에 이어지지 않아요. 파일은 프로젝트에 남아요.`);
  if (confirmed) lines.push("대본 확정도 풀려서 제작·목소리·완성 단계가 잠겨요.");
  return lines.join("\n");
}
