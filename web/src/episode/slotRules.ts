import type { Summary } from "../types";
import type { SeriesState } from "./episodeTypes";
import { lobbyAction } from "./homeRules";
import { activeSeries, episodesOf, gameKindOf, type GameKind } from "./seriesRules";

/** One series as a save file on "시리즈 고르기", the list after the title. */
export type SeriesSlot = {
  id: string;
  /** Its place among the series as they were made, from 1: the number on the file. */
  no: number;
  name: string;
  kind: GameKind;
  kindLabel: string;
  /** Episodes that were started (they have a topic or a finished video). */
  count: number;
  /** Episodes with a finished video. */
  finished: number;
  /** When the series was last worked on, in words ("오늘", "3일 전", "12월 3일"); "" when it has no date. */
  last: string;
  /** Where the series stands, in one line. */
  line: string;
  /** The title of the episode in the making, which choosing the series goes on with; null when the next one is new. */
  resume: string | null;
  /** The series in use: the one the last visit left. */
  active: boolean;
};

/** The kind of a series in a word or two, short enough for the badge on its file. */
export const SLOT_KINDS: Record<GameKind, string> = { "": "영상만 기록", python: "간단한 게임", unity: "유니티 게임" };

const time = (iso?: string | null) => {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isNaN(t) ? 0 : t;
};

/** How long ago, as a person would say it: today, yesterday, a few days, then the date. */
export function agoLabel(at: number, now: number): string {
  if (!at) return "";
  const day = (t: number) => {
    const d = new Date(t);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  };
  const days = Math.round((day(now) - day(at)) / 86_400_000);
  if (days <= 0) return "오늘";
  if (days === 1) return "어제";
  if (days < 7) return `${days}일 전`;
  const d = new Date(at);
  const date = `${d.getMonth() + 1}월 ${d.getDate()}일`;
  return d.getFullYear() === new Date(now).getFullYear() ? date : `${d.getFullYear()}년 ${date}`;
}

/** The save files: the series in use first, then the ones worked on most recently. */
export function seriesSlots(state: SeriesState, projects: Summary[], now = Date.now()): SeriesSlot[] {
  const inUse = activeSeries(state)?.id ?? null;
  const slots = state.items.map((series, i) => {
    const own = episodesOf(projects, state, series.id);
    const started = own.filter((p) => !!p.episode?.topic || (p.exportCount ?? 0) > 0);
    const finished = own.filter((p) => (p.exportCount ?? 0) > 0).length;
    const at = Math.max(time(series.updatedAt), time(series.createdAt), ...own.map((p) => time(p.updatedAt)));
    // The same rule as the lobby's strong button, read for this series.
    const next = lobbyAction({ ...state, activeId: series.id }, projects);
    const resume = next.kind === "resume" ? next.title : null;
    const line = resume !== null ? `만들던 편 · «${resume}»`
      : !started.length ? "아직 편이 없어요 · 첫 편을 만들 차례예요"
        : `${finished ? `완성한 영상 ${finished}편 · ` : ""}다음 편을 만들 차례예요`;
    const kind = gameKindOf(series);
    const slot: SeriesSlot = { id: series.id, no: i + 1, name: series.name, kind, kindLabel: SLOT_KINDS[kind], count: started.length, finished, last: agoLabel(at, now), line, resume,
      active: series.id === inUse };
    return { slot, at };
  });
  slots.sort((a, b) => Number(b.slot.active) - Number(a.slot.active) || b.at - a.at || a.slot.no - b.slot.no);
  return slots.map((s) => s.slot);
}
