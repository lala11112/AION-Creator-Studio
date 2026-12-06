import { episodeOf } from "./episodeSteps";
import type { EpisodeProject } from "./episodeTypes";
import type { GameKind } from "./seriesRules";

/** The outline screen shows one thing at a time: a draft on its way, nothing yet, an outline to approve, or one
 *  already approved. */
export type OutlineState = "receiving" | "empty" | "ready" | "confirmed";

export function outlineState(project: EpisodeProject | null, receiving: boolean): OutlineState {
  if (receiving) return "receiving";
  if (!project || !project.scenes.length) return "empty";
  return episodeOf(project).confirmedAt ? "confirmed" : "ready";
}

/** The outline is one line per scene: its title. */
export const outlineRows = (project: EpisodeProject) => project.scenes.map((s, i) => ({ n: i + 1, id: s.id, title: s.title }));

/** The one dark button of each state, and the line under it when pressing it starts work that takes minutes. */
export function primaryAction(state: OutlineState, gameMode: boolean, kind: GameKind = ""): { label: string; hint?: string } | null {
  if (state === "receiving") return null;
  if (state === "empty") return { label: "줄거리 받기" };
  if (state === "confirmed") return { label: gameMode ? "제작으로" : "촬영 목록으로" };
  if (!gameMode) return { label: "이대로 정하기" };
  return { label: "이대로 만들기", hint: kind === "python" ? "누르면 AI가 게임을 만들기 시작해요" : "누르면 AI가 게임을 고치기 시작해요" };
}

/** An engine message can be several sentences; a screen of few words shows the first. */
export function firstSentence(message: string) {
  const line = message.split(/\r?\n/)[0].trim();
  return /^.*?[.!?](?=\s|$)/.exec(line)?.[0] ?? line;
}
