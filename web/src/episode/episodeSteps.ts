import type { EpisodeProject, EpisodeState, Step } from "./episodeTypes";

export const STEPS: { id: Step; label: string }[] = [
  { id: "series", label: "시리즈" },
  { id: "topic", label: "주제" },
  { id: "outline", label: "줄거리" },
  { id: "board", label: "제작" },
  { id: "voice", label: "목소리" },
  { id: "final", label: "완성" },
];

/** The mood, the full script and the line view are opened from the outline and stay under it in the header. */
export const litStep = (step: Step): Step => (step === "recipe" || step === "script" || step === "lines" ? "outline" : step);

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
  if (step === "outline" || step === "recipe") return !!episode.topic;
  if (step === "script" || step === "lines") return !!episode.topic && project.scenes.length > 0;
  return !!episode.confirmedAt;
}

/** Where a reopened episode lands: the topic until there is one, the outline until it is confirmed, then the board
 *  (voice and finish are chosen). */
export function firstOpenStep(project: EpisodeProject | null): Step {
  if (!project) return "series";
  const episode = episodeOf(project);
  if (!episode.topic) return "topic";
  return episode.confirmedAt ? "board" : "outline";
}
