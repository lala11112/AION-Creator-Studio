import type { Summary } from "../types";
import type { MaterialsSummary, Series, SeriesState } from "./episodeTypes";
import type { Mood } from "./Mascot";

/** The series an episode belongs to: its own, or the default series for one made before series existed. */
export function seriesOf(state: SeriesState, seriesId?: string | null): Series | null {
  const id = seriesId ?? state.defaultId;
  return state.items.find((s) => s.id === id) ?? null;
}

/** The series in use (the first one if the stored choice is gone). */
export const activeSeries = (state: SeriesState): Series | null =>
  state.items.find((s) => s.id === state.activeId) ?? state.items[0] ?? null;

export type GameKind = "" | "python" | "unity";

/** What a series lets the AI do by default (studio/series_store.py AI_FLAGS). */
export type AiDefaults = { aiEdit: boolean; aiFinish: boolean; useFal: boolean };
type AiSwitches = { fxSound?: boolean; fxScreen?: boolean; videoFinish?: boolean };

/** The questions of a new series, in order. `only`: the game kinds that are asked (fal.ai makes things for a Unity
 *  game; voices are asked for where they are made). */
export const AI_ASKS: { key: keyof AiDefaults; icon: string; label: string; on: string; off: string; only?: GameKind[] }[] = [
  { key: "aiEdit", icon: "✂️", label: "AI 편집", on: "영상을 만들 때 AI가 효과음과 화면 효과(확대·강조 글자)를 넣어요.", off: "효과 없이 깔끔하게 만들어요." },
  { key: "aiFinish", icon: "🎬", label: "유튜브용 다듬기", on: "쇼츠용 세로 영상, 썸네일, 배경 음악, 제목까지 한 번에 만들어요.", off: "영상 한 편만 만들어요." },
  { key: "useFal", icon: "🧊", label: "fal.ai로 만들기 (유료)", on: "3D 모델·효과음·음악·화면 그림을 fal.ai로 만들 수 있게 먼저 보여 줘요. 만들 때마다 금액을 보고 눌러야 결제돼요.",
    off: "기본 도형과 앱에 든 무료 소리로 만들어요. 돈이 들지 않아요.", only: ["unity"] },
];

/** A new series' answers before anybody changed them: what the app's own settings do now, and fal.ai offered. */
export const aiDefaultsOf = (series: Pick<Series, "aiEdit" | "aiFinish" | "useFal"> | null | undefined, settings: AiSwitches = {}): AiDefaults => ({
  aiEdit: series?.aiEdit ?? (settings.fxSound === true || settings.fxScreen === true),
  aiFinish: series?.aiFinish ?? settings.videoFinish !== false,
  useFal: series?.useFal ?? true,
});

/** Whether the series was ever asked (one made before the question, or made from the lobby, was not). */
export const aiAsked = (series: Pick<Series, "aiEdit" | "aiFinish" | "useFal">) =>
  series.aiEdit !== undefined || series.aiFinish !== undefined || series.useFal !== undefined;

/** The settings a screen reads, as one series sets them: same rule as studio/series_store.py settings_for. */
export function settingsFor<T extends AiSwitches>(settings: T, series: Pick<Series, "aiEdit" | "aiFinish"> | null | undefined): T {
  const out = { ...settings };
  if (typeof series?.aiEdit === "boolean") Object.assign(out, { fxSound: series.aiEdit, fxScreen: series.aiEdit });
  if (typeof series?.aiFinish === "boolean") out.videoFinish = series.aiFinish;
  return out;
}

/** Same rule as studio/series_store.py game_kind: a game folder makes a Unity series (also one from before gameKind). */
export function gameKindOf(series: Pick<Series, "gameProjectPath" | "gameKind"> | null | undefined): GameKind {
  if (series?.gameProjectPath) return "unity";
  return series?.gameKind === "python" ? "python" : "";
}

/** A series whose episodes make a game (Unity or the simple Python game): the TV home and the AI's game work. */
export const isGameSeries = (series: Pick<Series, "gameProjectPath" | "gameKind"> | null | undefined) => gameKindOf(series) !== "";

export const KIND_LABELS: Record<GameKind, string> = { "": "게임 없음", python: "간단한 게임(파이썬)", unity: "유니티 게임" };
export const PYTHON_LINE = "AI가 간단한 게임을 만들고, 앱이 자동으로 찍어요. 유니티와 OBS가 필요 없어요.";

/** What SeriesSettings saves: the kind always goes along (the engine keeps a stored "python" otherwise and would clear
 *  a newly chosen folder), and only a Unity series keeps its game folder and OBS scene. */
export function seriesSaveBody<T extends Pick<Series, "gameProjectPath" | "obsScene">>(fields: T, kind: GameKind) {
  const unity = kind === "unity";
  return { ...fields, gameKind: kind, gameProjectPath: unity ? fields.gameProjectPath : "", obsScene: unity ? fields.obsScene : "" };
}

/** The home's "게임 상태" fold reads the Unity game's status document; a Python series' status is English text written
 *  for the AI, and its game already shows on the TV and in the scene list. */
export const showsGameStatus = (kind: GameKind) => kind === "unity";

/** A series with a game, or one without. */
export const seriesIcon = (series: Pick<Series, "gameProjectPath" | "gameKind">) => (isGameSeries(series) ? "🎮" : "🎬");

/** Episodes of one series; one without a series id belongs to the default series. */
export function episodesOf<T extends { seriesId?: string | null }>(items: T[], state: SeriesState, seriesId: string): T[] {
  return items.filter((p) => (p.seriesId ?? state.defaultId) === seriesId);
}

/** One line about the materials folder for the series card, or "" when the series has none. */
export function materialsLine(m?: MaterialsSummary | null): string {
  if (!m || !m.connected) return "";
  if (!m.available) return m.error ?? "자료 폴더를 찾지 못했어요.";
  if (!m.total) return "자료 폴더가 비어 있어요. 다른 컴퓨터에서 찍은 파일을 넣어 주세요.";
  const c = m.counts ?? { video: 0, image: 0, audio: 0 };
  return `자료 ${m.total}개 · 영상 ${c.video} · 사진 ${c.image} · 녹음 ${c.audio}`;
}

/** The shot list as plain text, to send to the computer or phone that records it. */
export function shotListText(seriesName: string, title: string,
  cuts: { code?: string; label: string; scene: string; content?: string }[], lines: { code?: string | null; text: string }[]) {
  const out = [`[${seriesName}] ${title} · 촬영 목록`, "파일 이름을 아래 번호로 시작해서 자료 폴더에 넣어 주세요. 예: S1-C1 화면.mp4", ""];
  for (const c of cuts) out.push(`${c.code ?? "-"} · ${c.label} · ${c.scene}${c.content ? ` — ${c.content}` : ""}`);
  if (lines.length) {
    out.push("", "내 대사 녹음");
    for (const l of lines) out.push(`${l.code ?? "-"} · ${l.text}`);
  }
  return out.join("\n");
}

/** Where one episode stands, for its card on the home screen: a label, the mascot pose and how far along it is (0–1). */
export function episodeStage(summary: Summary): { label: string; finished: boolean; mood: Mood; progress: number } {
  const episode = summary.episode;
  if (summary.exportCount) return { label: `완성 영상 ${summary.exportCount}개`, finished: true, mood: "trophy", progress: 1 };
  if (!episode?.topic) return { label: "주제 고르는 중", finished: false, mood: "idea", progress: 0.1 };
  if (!episode.recipe) return { label: "분위기 정하는 중", finished: false, mood: "mix", progress: 0.3 };
  if (!episode.confirmed) return { label: "대본 쓰는 중", finished: false, mood: "writing", progress: 0.5 };
  return { label: "촬영·목소리 단계", finished: false, mood: "clapper", progress: 0.75 };
}

/** First three readable lines of the game's status document for the series card. */
export function seriesSummary(status: string, count = 3, width = 90): string[] {
  return status
    .split(/\r?\n/)
    .map((line) =>
      line
        .replace(/^\s*[-*]\s+/, "")
        .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
        .replace(/`/g, "")
        .trim(),
    )
    .filter((line) => line && !line.startsWith("#"))
    .slice(0, count)
    .map((line) => (line.length > width ? line.slice(0, width - 1) + "…" : line));
}
