/** The AI choice (settings › 🤖 AI): one main AI for every job, and per job an AI, a model and an effort that
 *  override it. Empty means "follow the main" or "automatic". Mirrors studio/ai_router.py `resolve`. */
export type AiId = "claude" | "codex" | "gemini";
export type PartId = "topic" | "draft" | "game";
export type PartChoice = { ai: AiId | ""; model: string; effort: string };
export type AiBlock = { main: AiId | ""; model: string; effort: string; parts: Record<PartId, PartChoice> };
export type Connection = {
  status: "ready" | "login" | "install" | "error" | "unchecked"; message: string; checkedAt: string | null; apiMode: boolean;
  models: { id: string; label: string }[]; efforts: string[]; freeModel: boolean;
};
export type AiState = {
  ai: AiBlock; legacy: boolean; unset: boolean;
  resolved: Record<PartId, { ai: AiId | ""; label: string; model: string; effort: string }>;
  connections: Record<AiId, Connection>;
};

export const AIS: AiId[] = ["claude", "codex", "gemini"];
export const PARTS: PartId[] = ["topic", "draft", "game"];
export const AI_LABEL: Record<AiId, string> = { claude: "Claude Code", codex: "Codex", gemini: "Gemini" };
export const PART_LABEL: Record<PartId, string> = { topic: "주제 고르기", draft: "줄거리·대본", game: "게임 만들기" };
export const EFFORT_LABEL: Record<string, string> = { "": "자동", low: "낮게", medium: "보통", high: "높게", xhigh: "아주 높게", max: "최대" };
/** The job's name as the subject of a sentence (fixed particles, so "은(는)" never shows). */
const PART_SUBJECT: Record<PartId, string> = { topic: "주제 고르기는", draft: "줄거리·대본은", game: "게임 만들기는" };
/** The AI's name in a script ("[Gemini]"), as studio/ai_router.py SPEAKERS. */
const SPEAKER: Record<AiId, string> = { claude: "Claude", codex: "Codex", gemini: "Gemini" };
const UNITY_LINE = "유니티 게임 고치기는 아직 Claude Code만 할 수 있어요.";
const GAME_NOTE = "유니티 게임은 아직 Claude Code만 고칠 수 있어요. 간단한 게임(파이썬)은 돼요.";
export const FOLD_DEFAULT = "모델 · 추론 강도 · 일마다 다른 AI";
export const UNCHECKED: Connection = { status: "unchecked", message: "", checkedAt: null, apiMode: false, models: [], efforts: [], freeModel: false };

const label = (id: AiId | "") => (id ? AI_LABEL[id] : "");

/** The job's AI (or the main), and its model and effort (or the main's when it is the main AI); "" = automatic. */
export function resolvePart(ai: AiBlock, part: PartId): PartChoice {
  const item = ai.parts[part];
  const chosen = item.ai || ai.main;
  const same = chosen === ai.main;
  return { ai: chosen, model: item.model || (same ? ai.model : ""), effort: item.effort || (same ? ai.effort : "") };
}

/** A job that uses its own AI rather than the main one. */
const overridden = (ai: AiBlock, part: PartId) => !!ai.parts[part].ai && ai.parts[part].ai !== ai.main;

export function statusWord(c: Connection): string {
  if (c.apiMode) return "API 모드";
  return { ready: "연결됨", login: "로그인 필요", error: "로그인 필요", install: "설치 필요", unchecked: "" }[c.status];
}

/** Under the cards: who does what (spec 6.1). */
export function summaryLines(ai: AiBlock): string[] {
  if (!ai.main) return [];
  const own = PARTS.filter((p) => overridden(ai, p));
  const first = own.length
    ? own.map((p) => `${PART_SUBJECT[p]} ${AI_LABEL[ai.parts[p].ai as AiId]}가 해요.`).join(" ")
      + (own.length < PARTS.length ? ` 나머지는 ${AI_LABEL[ai.main]}.` : "")
    : `${AI_LABEL[ai.main]}가 주제·줄거리·대본·게임 만들기를 다 해요.`;
  return resolvePart(ai, "game").ai === "claude" ? [first] : [first, UNITY_LINE];
}

/** What a row has set of its own, in words ("Gemini", "높게"). */
function ownWords(item: { ai?: AiId | ""; model: string; effort: string }) {
  return [label(item.ai ?? ""), item.model, item.effort ? EFFORT_LABEL[item.effort] : ""].filter(Boolean).join(" ");
}

/** The folded advanced part's line: what was changed, or what can be changed. */
export function foldHint(ai: AiBlock): string {
  const rows = [["메인 AI", ownWords({ model: ai.model, effort: ai.effort })], ...PARTS.map((p) => [PART_LABEL[p], ownWords(ai.parts[p])])];
  const changed = rows.filter(([, words]) => words).map(([name, words]) => `${name} ${words}`);
  return changed.length ? changed.join(" · ") : FOLD_DEFAULT;
}

export function rowSummary(ai: AiBlock, row: "main" | PartId): string {
  if (row === "main") {
    if (!ai.main) return "쓸 AI를 골라 주세요.";
    return `${AI_LABEL[ai.main]} · 모델 ${ai.model || "자동"} · 추론 강도 ${EFFORT_LABEL[ai.effort] ?? ai.effort}`;
  }
  const item = ai.parts[row];
  if (!item.ai && !item.model && !item.effort) return "메인 따름";
  const r = resolvePart(ai, row);
  return [label(r.ai), r.model || "자동", EFFORT_LABEL[r.effort] ?? r.effort].filter(Boolean).join(" · ");
}

export const isHelper = (ai: AiBlock, part: PartId) => overridden(ai, part);

export function gameNote(ai: AiBlock): string | null {
  const game = resolvePart(ai, "game").ai;
  return game === "codex" || game === "gemini" ? GAME_NOTE : null;
}

/** A card press: a connected (or never checked) AI becomes the main; any other gets how to connect it. The main's
 *  model belongs to the old AI, and an effort the new one does not take is dropped. */
export function pickCard(ai: AiBlock, id: AiId, c: Connection): { ai: AiBlock } | { help: string } {
  if (c.status === "login" || c.status === "install" || c.status === "error") return { help: `${AI_LABEL[id]}를 설치하고 로그인한 뒤 눌러 주세요.` };
  if (id === ai.main) return { ai };
  return { ai: { ...ai, main: id, model: "", effort: c.efforts.includes(ai.effort) ? ai.effort : "" } };
}

/** The chosen main AI's card is not connected (설치 필요 / 로그인 필요): the screen shows its help line and [다시 확인]
 *  in place of the summary under the cards, which would claim it does everything. */
export const chosenNeedsHelp = (ai: AiBlock, c: Connection) => !!ai.main && "help" in pickCard(ai, ai.main, c);

/** Change one job's choice. A new AI (or the main, for 메인 따름) forgets the model (it was the other AI's) and an
 *  effort it does not take; `c` is the connection of the AI the job will use. */
export function withPart(ai: AiBlock, part: PartId, patch: Partial<PartChoice>, c: Connection = UNCHECKED): AiBlock {
  let item = { ...ai.parts[part], ...patch };
  if (patch.ai !== undefined && patch.ai !== ai.parts[part].ai)
    item = { ...item, model: "", effort: patch.effort ?? (c.efforts.includes(item.effort) ? item.effort : "") };
  return { ...ai, parts: { ...ai.parts, [part]: item } };
}

/** The effort a row will really use: its own, or the main's it inherits ("" = automatic). */
export const effortInUse = (ai: AiBlock, row: "main" | PartId) => (row === "main" ? ai.effort : resolvePart(ai, row).effort);

export const effortChoices = (c: Connection) => ["", ...c.efforts];

export const hasOverrides = (ai: AiBlock) => PARTS.some((p) => !!(ai.parts[p].ai || ai.parts[p].model || ai.parts[p].effort));

export const resetParts = (ai: AiBlock): AiBlock =>
  ({ ...ai, parts: { topic: { ai: "", model: "", effort: "" }, draft: { ai: "", model: "", effort: "" }, game: { ai: "", model: "", effort: "" } } });

/** No AI chosen (a new install). */
export const NO_AI: AiBlock = resetParts({ main: "", model: "", effort: "" } as AiBlock);

/** Saved only when changed: an earlier user who never touches the AI keeps reading as before (no `ai` written). */
export function aiChanged(before: AiBlock, after: AiBlock): boolean {
  const same = (a: PartChoice | AiBlock, b: PartChoice | AiBlock) => a.model === b.model && a.effort === b.effort;
  return before.main !== after.main || !same(before, after)
    || PARTS.some((p) => before.parts[p].ai !== after.parts[p].ai || !same(before.parts[p], after.parts[p]));
}

export const draftWaitTitle = (name: string) => `${name}가 줄거리를 쓰는 중…`;

/** The AI that writes the outline, by name ("" when none is chosen). */
export const draftLabel = (ai?: AiBlock) => (ai ? label(resolvePart(ai, "draft").ai) : "");

/** The script's AI speaker: the AI that makes the game (spec 7.6). */
export function speakerOf(ai?: AiBlock): string {
  const game = ai ? resolvePart(ai, "game").ai : "";
  return game ? SPEAKER[game] : "Claude";
}

/** An error the settings fix: no AI chosen, the chosen one not connected, a Unity game with an AI other than
 *  Claude Code, or a Python game grown past what the chosen AI can take. */
export const needsSettings = (code?: string | null) =>
  code === "ai_unset" || code === "ai_not_connected" || code === "ai_unity_only" || code === "too_long";
