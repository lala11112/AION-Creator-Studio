import type { EpisodeState, FreeSound, GameSound, Model3D, ModelPrices, NeedItem, NeedKind, Series } from "./episodeTypes";
import { newQuoteUsd, usdText } from "./gameKitRules";
import type { Mood } from "./Mascot";
import { gameKindOf } from "./seriesRules";

/** 재료 고르기 (studio/needs.py): after the outline and before the build, the AI lists the 3D models, music and sound
 *  effects the scenes need, and the creator chooses for each one to have fal.ai make it or to go without. Only a
 *  Unity game has models and sounds to bring in. */
export const asksPrep = (series: Pick<Series, "gameProjectPath" | "gameKind"> | null | undefined) => gameKindOf(series) === "unity";

/** Where the outline's dark button leads first: the choosing, until it was done once for these scenes. */
export const prepPending = (series: Pick<Series, "gameProjectPath" | "gameKind"> | null | undefined, episode: EpisodeState) =>
  asksPrep(series) && !episode.confirmedAt && !episode.needs?.decidedAt;

export const KIND_WORDS: Record<NeedKind, { label: string; icon: string }> = {
  model: { label: "3D 모델", icon: "🧊" },
  music: { label: "배경 음악", icon: "🎵" },
  sfx: { label: "효과음", icon: "🔊" },
};

/** USD a second (studio/sounds.py RATES); a request costs a cent at least. */
export const SOUND_RATES = { sfx: 0.002, music: 0.01 } as const;
export const soundUsd = (kind: "sfx" | "music", seconds: number) => Math.max(0.01, Math.ceil(SOUND_RATES[kind] * seconds * 100 - 1e-9) / 100);

/** What making one item costs before anything of it was paid; null until the prices are known. */
export function needUsd(item: NeedItem, prices: ModelPrices | null | undefined): number | null {
  if (item.kind === "model") return newQuoteUsd(prices, item.modelKind ?? "prop");
  return soundUsd(item.kind, item.seconds ?? (item.kind === "music" ? 30 : 2));
}

/** The series' model or sound an item became, or null. */
export type Linked = Model3D | GameSound;

/** open: nothing chosen. basic: goes without. chosen: to be made, not paid yet. sketched: a model whose picture is
 *  drawn and whose mesh waits. making: a request is running. ready: made. failed: its last request failed.
 *  unsure: a request was sent and its answer lost (it may be billed). */
export type NeedState = "open" | "basic" | "chosen" | "sketched" | "making" | "ready" | "failed" | "unsure";

export function needState(item: Pick<NeedItem, "choice">, linked: Linked | null | undefined, running: boolean): NeedState {
  if (running || linked?.status === "working") return "making";
  const paid = linked && linked.source !== "free" && linked.source !== "file";
  if (paid && linked.status === "ready") return "ready";
  if (item.choice === "basic") return "basic";
  if (item.choice !== "make") return "open";
  const steps: (string | undefined)[] = !linked ? [] : "steps" in linked ? Object.values(linked.steps ?? {}) : [linked.step];
  if (steps.includes("submitting")) return "unsure";
  if (linked?.status === "failed") return "failed";
  if (linked && "steps" in linked && linked.steps?.image === "done") return "sketched";
  return "chosen";
}

/** The free side of a card. */
export function basicLabel(item: Pick<NeedItem, "kind">, free: FreeSound | null | undefined): string {
  if (item.kind === "model") return "기본 도형으로";
  if (item.kind === "music") return free ? `무료 음악 «${free.name}»` : "음악 없이";
  return free ? `무료 효과음 «${free.name}»` : "소리 없이";
}
export function basicHint(item: Pick<NeedItem, "kind">, free: FreeSound | null | undefined): string {
  if (item.kind === "model") return "큐브·구·캡슐 같은 도형을 조합해서 만들어요. 돈이 들지 않아요.";
  if (!free) return "지금은 이 소리 없이 가요.";
  return `앱에 들어 있는 소리예요. ${free.use ? `${free.use}에 써요. ` : ""}돈이 들지 않아요.`;
}
export const makeLabel = (usd: number | null) => (!usd ? "fal.ai로 만들기" : `fal.ai로 만들기 · ${usdText(usd)}`);

/** "장면 2·3" for the card's chip; "" when the AI named no scene. */
export const sceneWords = (scenes: number[]) => (scenes.length ? `장면 ${scenes.join("·")}` : "");

export const STATE_CHIPS: Record<NeedState, { label: string; tone: string } | null> = {
  open: null,
  basic: { label: "무료로 가요", tone: "quiet" },
  chosen: { label: "만들 거예요", tone: "on" },
  sketched: { label: "그림 완성", tone: "on" },
  making: { label: "만드는 중", tone: "status-running" },
  ready: { label: "만들었어요", tone: "status-done" },
  failed: { label: "못 만들었어요", tone: "bad" },
  unsure: { label: "확인 필요", tone: "bad" },
};

export type PrepSummary = {
  /** Not chosen yet: they go the free way when the build starts. */
  open: number;
  /** Chosen to be made but not made: the build would use basic shapes or no sound for them. */
  unmade: number;
  making: number;
  ready: number;
  /** What the unmade ones would still cost together. */
  usd: number;
};

export function prepSummary(rows: { state: NeedState; usd: number | null }[]): PrepSummary {
  const count = (...states: NeedState[]) => rows.filter((r) => states.includes(r.state)).length;
  const owing = rows.filter((r) => r.state === "chosen" || r.state === "sketched" || r.state === "failed");
  return { open: count("open"), unmade: count("chosen", "sketched", "failed", "unsure"), making: count("making"), ready: count("ready"),
    usd: Math.round(owing.reduce((sum, r) => sum + (r.usd ?? 0), 0) * 100) / 100 };
}

/** The line under the dark button: what pressing it does with what is still open. */
export function startHint(summary: PrepSummary): string {
  if (summary.making) return "만드는 중인 재료가 끝나면 시작할 수 있어요.";
  const left = [summary.open ? `정하지 않은 ${summary.open}개` : "", summary.unmade ? `아직 안 만든 ${summary.unmade}개` : ""].filter(Boolean).join("와 ");
  return left ? `${left}는 무료 쪽으로 가요. 누르면 AI가 게임을 고치기 시작해요.` : "누르면 AI가 게임을 고치기 시작해요.";
}

/** What 별바람 says on the screen. */
export function prepSay(count: number, summary: PrepSummary): { mood: Mood; text: string } {
  if (!count) return { mood: "thumbsup", text: "이번 편은 지금 있는 것만으로 만들 수 있어요!" };
  if (summary.making) return { mood: "waiting", text: "만드는 동안 다른 재료도 골라 봐요." };
  if (summary.open) return { mood: "pointing", text: `재료 ${count}개를 찾았어요. 하나씩 만들지 말지 골라 주세요.` };
  return { mood: "check", text: "다 골랐어요! 이대로 만들러 가요." };
}
