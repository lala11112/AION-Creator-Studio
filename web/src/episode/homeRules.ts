import type { Job, Summary } from "../types";
import type { HomeGame, SeriesOverview, SeriesState, TvPhase } from "./episodeTypes";
import { activeSeries, episodesOf, isGameSeries } from "./seriesRules";

/** Every word the home screen shows above "지난 편". Five chunks at most are on screen at once. */
export const HOME_COPY = {
  line: "기능 하나 만들 때마다 영상 한 편",
  tagline: "게임 개발 영상 메이커",
  empty: "내 게임이 여기에 나와요",
  shooting: "내 게임을 찍고 있어요…",
  noTool: "이 게임에는 아직 촬영 도구가 없어요",
  folder: "게임 폴더를 찾지 못했어요",
};
export const BUTTON = { connect: "내 게임 연결하기", new: "이번 편 만들기", reuse: "이번 편 만들기", resume: "만들던 편 이어서" };
/** The simple Python game: the quiet link under [내 게임 연결하기], the settings button, the TV's play button. */
export const PY_COPY = { link: "유니티 없이 간단한 게임 만들기", settings: "간단한 게임 만들기", play: "▶ 해보기" };

/** What the one strong button does. "plain" is a series without a game: it keeps the earlier home screen. */
export type HomeAction =
  | { kind: "connect" }
  | { kind: "plain" }
  | { kind: "new" }
  | { kind: "reuse"; id: string }
  | { kind: "resume"; id: string; title: string };

export function homeAction(state: SeriesState, projects: Summary[]): HomeAction {
  const series = activeSeries(state);
  if (!series) return { kind: "connect" };
  if (!isGameSeries(series)) return { kind: "plain" };
  // The episode touched last, whatever order the list came in.
  let latest: Summary | null = null;
  for (const p of episodesOf(projects, state, series.id)) {
    if (!latest || Date.parse(p.updatedAt) > Date.parse(latest.updatedAt)) latest = p;
  }
  if (!latest || (latest.exportCount ?? 0) > 0) return { kind: "new" };
  // An episode with no topic yet is reused instead of piling up empty ones.
  if (!latest.episode?.topic) return { kind: "reuse", id: latest.id };
  return { kind: "resume", id: latest.id, title: latest.episode.topic };
}

/** The TV's one line and its button. A playing clip shows neither, except [▶ 해보기] (`play`) for a Python game; the
 *  strong button below never depends on this. */
export function tvView(action: HomeAction, game: HomeGame | null, phase: TvPhase):
  { text: string | null; button: "내 게임 찍기" | "다시 찍기" | null; play: boolean } {
  const python = game?.kind === "python";
  const view = ((): { text: string | null; button: "내 게임 찍기" | "다시 찍기" | null } => {
    if (action.kind === "connect" || !game) return { text: HOME_COPY.empty, button: null };
    // Until the AI has written the game there is nothing to film.
    if (python && !game.hasGame) return { text: HOME_COPY.empty, button: null };
    if (phase.kind === "shooting") return { text: HOME_COPY.shooting, button: null };
    if (phase.kind === "rejected") return { text: phase.text, button: "내 게임 찍기" };
    if (phase.kind === "failed") return { text: phase.text, button: "다시 찍기" };
    if (game.clip) return { text: null, button: null };
    if (!game.packageOk) return { text: HOME_COPY.noTool, button: null };
    return { text: HOME_COPY.empty, button: "내 게임 찍기" };
  })();
  // Without the game folder there is nothing to shoot.
  const shown = game && !game.folderOk ? { ...view, button: null } : view;
  return { ...shown, play: python && !!game?.clip && shown.text === null };
}

/** The single extra line of the home screen: the first of these that applies. */
export function extraLine(input: { error: string; folderOk: boolean | null; tvText: string | null; resumeTitle: string | null }):
  { where: "under"; kind: "error" | "folder" | "resume"; text: string } | { where: "tv"; text: string } | null {
  if (input.error) return { where: "under", kind: "error", text: input.error };
  if (input.folderOk === false) return { where: "under", kind: "folder", text: HOME_COPY.folder };
  if (input.tvText) return { where: "tv", text: input.tvText };
  if (input.resumeTitle) return { where: "under", kind: "resume", text: input.resumeTitle };
  return null;
}

/** An engine error cut to its first sentence, so a file path or a second hint never reaches the TV. */
export function firstSentence(text: string): string {
  const found = /^.*?[.!?](?=\s)/s.exec(text);
  return (found ? found[0] : text).trim();
}

/** What a shoot that has ended leaves on the TV. `fresh` (the switch-on) is for the first clip a series gets. */
export function shotEnd(job: Pick<Job, "status" | "error">, hadClip: boolean): { phase: TvPhase; fresh: boolean } {
  if (job.status === "failed") return { phase: { kind: "failed", text: firstSentence(job.error || "내 게임을 찍지 못했어요.") }, fresh: false };
  return { phase: { kind: "idle" }, fresh: job.status === "succeeded" && !hadClip };
}

/** The active series' warnings from GET /api/series (for the gear's dot); none while that reply is about another series. */
export function seriesWarnings(overview: SeriesOverview | null, activeId: string | null): string[] {
  return overview?.context?.series?.id === activeId ? overview.context.warnings : [];
}
