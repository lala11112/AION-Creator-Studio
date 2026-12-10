import type { EpisodeProject, EpisodeState, Step, VideoLength } from "./episodeTypes";

export const STEPS: { id: Step; label: string }[] = [
  { id: "series", label: "시리즈" },
  { id: "topic", label: "주제" },
  { id: "outline", label: "줄거리" },
  { id: "board", label: "제작" },
  { id: "voice", label: "목소리" },
  { id: "final", label: "완성" },
];

/** The mood, the full script, the line view and the choosing of what to make are opened from the outline and stay
 *  under it in the header. */
export const litStep = (step: Step): Step =>
  (step === "recipe" || step === "script" || step === "lines" || step === "prep" ? "outline" : step);

/** Without a game the board is the list of what to record elsewhere, so its step says so. */
export const stepLabel = (step: { id: Step; label: string }, gameMode: boolean) =>
  step.id === "board" && !gameMode ? "촬영 목록" : step.label;

/** The topic screen's choice of how long the video is (studio/episode_prompts.py SIZE, SIZE_LONG). A game scene
 *  takes the AI ten minutes or more to build, so the long one says so before it is picked. */
export const VIDEO_LENGTHS: { id: VideoLength; label: string; hint: string }[] = [
  { id: "short", label: "짧게 · 1분쯤", hint: "장면 3개" },
  { id: "long", label: "길게 · 3~5분", hint: "장면 7개쯤" },
];
export const LONG_GAME_NOTE = "길게 고르면 AI가 장면을 7개쯤 만들어서, 게임을 고치는 데 한두 시간 걸려요.";

const EMPTY: EpisodeState = { topic: null, topicCandidates: [], recipe: null, recipeSuggestion: null, flow: [], confirmedAt: null };
export const episodeOf = (project: EpisodeProject | null): EpisodeState => ({ ...EMPTY, ...(project?.episode ?? {}) });

export function canEnter(step: Step, project: EpisodeProject | null): boolean {
  if (step === "series") return true;
  if (!project) return false;
  const episode = episodeOf(project);
  if (step === "topic") return true;
  if (step === "outline" || step === "recipe") return !!episode.topic;
  if (step === "script" || step === "lines" || step === "prep") return !!episode.topic && project.scenes.length > 0;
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
