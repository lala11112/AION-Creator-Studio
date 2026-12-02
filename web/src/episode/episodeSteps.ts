import type { EpisodeProject, EpisodeState, Step } from "./episodeTypes";

export const STEPS: { id: Step; label: string }[] = [
  { id: "series", label: "시리즈" },
  { id: "topic", label: "주제" },
  { id: "recipe", label: "레시피" },
  { id: "script", label: "대본·화면" },
  { id: "board", label: "제작" },
  { id: "voice", label: "목소리" },
  { id: "final", label: "완성" },
];

/** Without a game the board is the list of what to record elsewhere, so its step says so. */
export const stepLabel = (step: { id: Step; label: string }, gameMode: boolean) =>
  step.id === "board" && !gameMode ? "촬영 목록" : step.label;

const EMPTY: EpisodeState = { topic: null, topicCandidates: [], recipe: null, recipeSuggestion: null, flow: [], confirmedAt: null };
export const episodeOf = (project: EpisodeProject | null): EpisodeState => ({ ...EMPTY, ...(project?.episode ?? {}) });

export function canEnter(step: Step, project: EpisodeProject | null): boolean {
  if (step === "series") return true;
  if (!project) return false;
  const episode = episodeOf(project);
  if (step === "topic") return true;
  if (step === "recipe") return !!episode.topic;
  if (step === "script") return !!episode.topic && !!episode.recipe;
  return !!episode.confirmedAt;
}

/** Where a reopened episode lands: the furthest planning step, at most the board (voice and finish are chosen). */
export function firstOpenStep(project: EpisodeProject | null): Step {
  const planning = STEPS.slice(0, STEPS.findIndex((s) => s.id === "board") + 1);
  return [...planning].reverse().find((s) => canEnter(s.id, project))!.id;
}
