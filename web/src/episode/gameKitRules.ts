import type { AssetPack, Model3D, ModelKind, ModelPrices, ModelStep, ModelStepState, Series } from "./episodeTypes";
import { fileSize } from "./publishRules";
import type { GameKind } from "./seriesRules";

// ---- what is saved with the series ----

/** The part of the game kit the series itself keeps (the 3D models are kept by their own routes). */
export type KitFields = { clipUi: boolean; assetPacks: string[] };

export const kitOf = (series: Pick<Series, "clipUi" | "assetPacks">): KitFields =>
  ({ clipUi: series.clipUi === true, assetPacks: [...(series.assetPacks ?? [])] });

/** Only a Unity series shows the kit, so only it sends it: a series of another kind keeps what it had. */
export const kitSaveBody = (kind: GameKind, kit: KitFields): Partial<KitFields> =>
  (kind === "unity" ? { clipUi: kit.clipUi, assetPacks: kit.assetPacks } : {});

// ---- Asset Store packages ----

/** studio/unitypackage.py MAX_PACKS: how many packages one series may name. */
export const MAX_PACKS = 12;
export const PACK_GONE = "이 PC에서 찾지 못했어요";

/** "1.4GB", "12.3MB", "840KB" */
export const packSize = (bytes: number) => (bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)}GB` : fileSize(bytes));

/** A package's name from its id alone (the file name without its ending). */
export const packName = (id: string) => (id.split("/").pop() ?? id).replace(/\.unitypackage$/i, "");

export type PackRow = { id: string; name: string; note: string; checked: boolean; missing: boolean };

/** The checklist: every package on this PC, then the chosen ones that are not here (any more), so they can be unticked. */
export function packRows(packs: AssetPack[], chosen: string[]): PackRow[] {
  const here = new Set(packs.map((p) => p.id));
  return [
    ...packs.map((p) => ({ id: p.id, name: p.name, note: [p.publisher, packSize(p.size)].filter(Boolean).join(" · "), checked: chosen.includes(p.id), missing: false })),
    ...chosen.filter((id) => !here.has(id)).map((id) => ({ id, name: packName(id), note: PACK_GONE, checked: true, missing: true })),
  ];
}

/** Tick or untick one package; a tick past the limit changes nothing. */
export function togglePack(chosen: string[], id: string, max = MAX_PACKS): string[] {
  if (chosen.includes(id)) return chosen.filter((other) => other !== id);
  return chosen.length < max ? [...chosen, id] : chosen;
}

// ---- money ----

// Whole cents, rounded up. A thousandth of a cent of slack: 0.04 + 0.2 is 0.24000000000000002 in floating point, and
// that is 24 cents, not the start of a 25th.
const cents = (usd: number) => Math.max(0, Math.ceil(usd * 100 - 1e-3));

/** "$0.24": always two decimals, and a part of a cent goes up (an amount is never shown smaller than it is). */
export const usdText = (usd: number) => `$${(cents(usd) / 100).toFixed(2)}`;

// ---- 3D models: steps and what they cost (studio/models3d.py steps_of, step_price, owed, quote_usd) ----

export const KIND_NAMES: Record<ModelKind, string> = { prop: "소품", character: "캐릭터" };
export const STEP_NAMES: Record<ModelStep, string> = { image: "컨셉 그림", mesh: "3D 모델", rig: "뼈대와 움직임" };
const STEP_STATES: Record<ModelStepState, string> = { todo: "아직", submitting: "확인 필요", pending: "결과 기다림", done: "완료", failed: "실패" };

/** The paid steps a model goes through, in order. */
export const stepsOf = (kind: ModelKind): ModelStep[] => (kind === "character" ? ["image", "mesh", "rig"] : ["image", "mesh"]);

/** The mesh step is priced by the model's kind. */
export const stepPrice = (prices: ModelPrices, kind: ModelKind, step: ModelStep): number => prices[step === "mesh" ? kind : step];

/** The steps still to pay for: one sent and not answered yet is waited for, not paid again. */
export const owedSteps = (model: Pick<Model3D, "kind" | "steps">): ModelStep[] =>
  stepsOf(model.kind).filter((step) => model.steps?.[step] !== "pending" && model.steps?.[step] !== "done");

/** What these steps cost together, in whole cents rounded up; null when the engine's price list lacks one of them. */
export function stepsUsd(prices: ModelPrices | null | undefined, kind: ModelKind, steps: ModelStep[]): number | null {
  let total = 0;
  for (const step of steps) {
    const price = prices ? stepPrice(prices, kind, step) : NaN;
    if (typeof price !== "number" || !Number.isFinite(price) || price < 0) return null;
    total += price;
  }
  return cents(total) / 100;
}

/** What a model of this kind will cost to make, before it is added (every step is owed). */
export const newQuoteUsd = (prices: ModelPrices | null | undefined, kind: ModelKind) => stepsUsd(prices, kind, stepsOf(kind));

/** "컨셉 그림 $0.04 + 3D 모델 $0.20", or "" when a price is missing. */
export function partsLine(prices: ModelPrices | null | undefined, kind: ModelKind, steps: ModelStep[]): string {
  if (stepsUsd(prices, kind, steps) === null) return "";
  return steps.map((step) => `${STEP_NAMES[step]} ${usdText(stepPrice(prices!, kind, step))}`).join(" + ");
}

/** The parts of what [만들기] would pay for this model; "" unless they add up to the amount the engine asks for
 *  (the engine's number is the one that is shown and sent). */
export function owedLine(prices: ModelPrices | null | undefined, model: Pick<Model3D, "kind" | "steps" | "quoteUsd">): string {
  const steps = owedSteps(model);
  const total = stepsUsd(prices, model.kind, steps);
  return total !== null && cents(total) === cents(model.quoteUsd) ? partsLine(prices, model.kind, steps) : "";
}

// ---- 3D models: where one stands ----

/** One step waits at most 25 minutes for fal (studio/models3d.py deadline) and every step touches updatedAt when it
 *  starts and ends: a model "working" with no change for longer was left so by an engine that was stopped. */
export const STUCK_AFTER_MS = 30 * 60 * 1000;

export function looksStuck(model: Pick<Model3D, "status" | "updatedAt">, now: number) {
  const at = Date.parse(model.updatedAt ?? "");
  return model.status === "working" && Number.isFinite(at) && now - at > STUCK_AFTER_MS;
}

/** ready: in the game's reach. working: a job is making it. uncertain: a request may have reached fal (and may be
 *  billed), so the creator looks at fal.ai before it is sent again. stopped: a run ended early. new: nothing sent. */
export type ModelPhase = "ready" | "working" | "uncertain" | "stopped" | "new";

export function modelPhase(model: Pick<Model3D, "status" | "steps" | "updatedAt">, now: number): ModelPhase {
  if (model.status === "ready") return "ready";
  if (model.status === "working" && !looksStuck(model, now)) return "working";
  if (Object.values(model.steps ?? {}).includes("submitting")) return "uncertain";
  return model.status === "new" ? "new" : "stopped";
}

export const PHASE_CHIPS: Record<ModelPhase, { label: string; tone: string }> = {
  ready: { label: "준비됨", tone: "status-done" },
  working: { label: "만드는 중", tone: "status-running" },
  uncertain: { label: "확인 필요", tone: "bad" },
  stopped: { label: "멈춤", tone: "bad" },
  new: { label: "만들기 전", tone: "quiet" },
};

export const NO_PROMPT = "생김새를 쓰지 않은 모델이라 만들 수 없어요. 빼고, 생김새를 써서 다시 더해 주세요.";
export const UNCERTAIN = "fal.ai에 접수됐는지 모르는 요청이 있어요(돈이 나갔을 수 있어요). fal.ai 대시보드에서 확인한 뒤 눌러 주세요.";
export const RELEASE = "다시 만들어도 돼요";
export const FETCH_NOTE = "이미 보낸 요청의 결과를 받아 와요. 돈이 더 들지 않아요.";
/** Where the fal key goes (the settings window's fal.ai 키 field); said next to the engine's own sentence. */
export const KEY_HINT = "fal.ai 키는 설정 창의 ‘fal.ai 키’ 칸에 넣어요.";

/** pay: fal is paid `usd` (the engine's quoteUsd, sent back as it is). fetch: every step left was paid for already,
 *  only its result is fetched. blocked: it cannot be made as it is. */
export type MakeAction = { kind: "pay"; usd: number; label: string } | { kind: "fetch"; label: string } | { kind: "blocked"; why: string };

/** The card's one button; null when there is nothing to make (ready, being made, or waiting for a look at fal.ai). */
export function makeAction(model: Pick<Model3D, "source" | "prompt" | "quoteUsd">, phase: ModelPhase): MakeAction | null {
  if (model.source === "file" || phase === "ready" || phase === "working" || phase === "uncertain") return null;
  if (!model.prompt.trim()) return { kind: "blocked", why: NO_PROMPT };
  return model.quoteUsd > 0 ? { kind: "pay", usd: model.quoteUsd, label: `만들기 · ${usdText(model.quoteUsd)}` } : { kind: "fetch", label: "이어서 받기" };
}

/** "1.7m", "6m" */
export const heightText = (metres: number) => `${Number(metres.toFixed(2))}m`;

/** "Hero · 캐릭터 · 1.7m" */
export const modelFacts = (model: Pick<Model3D, "name" | "kind" | "height">) =>
  `${model.name} · ${KIND_NAMES[model.kind]} · ${heightText(model.height)}`;

/** A character's moves by the names the screen uses; a file model's clips by their own names. */
export function movesLine(model: Pick<Model3D, "kind" | "moveNames" | "files">): string {
  if (model.kind !== "character") return "";
  const names = model.moveNames?.length ? model.moveNames.map((m) => m.label) : (model.files?.animations ?? []).map((clip) => clip.name);
  return names.length ? `움직임: ${names.join(", ")}` : "";
}

/** What went to fal for this model ("" when nothing did). Before a model is ready the sum also holds requests whose
 *  fate is not known, so it is called what it is: requests sent, not money spent. */
export function spentLine(model: Pick<Model3D, "usd">, phase: ModelPhase): string {
  if (!(model.usd > 0)) return "";
  return phase === "ready" ? `${usdText(model.usd)} 들었어요` : `지금까지 보낸 요청 ${usdText(model.usd)}`;
}

/** The card's line about cost; a model brought in as files says so. */
export function costLine(model: Pick<Model3D, "usd" | "source">, phase: ModelPhase): string {
  const spent = spentLine(model, phase);
  if (model.source !== "file") return spent;
  return spent ? `파일로 넣었어요 · ${spent}` : "파일로 넣었어요";
}

/** The engine keeps a model it holds as being made, even one a stopped engine left that way (remove, update): it can
 *  be taken out only after a run of it has ended. */
export const removable = (model: Pick<Model3D, "status">) => model.status !== "working";
export const STUCK = "만들다가 멈춘 것 같아요. 다시 만들면 이어서 해요. 빼는 것은 그 뒤에 할 수 있어요.";

/** How far a model that was started got: "컨셉 그림 완료 · 3D 모델 결과 기다림". "" before anything was sent and once ready.
 *  While a job is making it (phase "working") a request on its way is "보내는 중": "확인 필요" is only for a request
 *  nobody is following any more, which is what the phase "uncertain" says. */
export function stepsLine(model: Pick<Model3D, "kind" | "steps" | "status" | "source">, phase?: ModelPhase): string {
  if (model.status === "ready" || model.source === "file") return "";
  const steps = stepsOf(model.kind);
  if (steps.every((step) => (model.steps?.[step] ?? "todo") === "todo")) return "";
  const word = (state: ModelStepState) => (state === "submitting" && phase === "working" ? "보내는 중" : STEP_STATES[state]);
  return steps.map((step) => `${STEP_NAMES[step]} ${word(model.steps?.[step] ?? "todo")}`).join(" · ");
}

// ---- 3D models: a new one ----

/** studio/models3d.py NAME: the name becomes a folder and a prefab in the game. */
export const MODEL_NAME = /^[A-Za-z][A-Za-z0-9_]{0,30}$/;
/** The size the engine gives a model whose size was left empty (clean_spec). */
export const DEFAULT_HEIGHT: Record<ModelKind, number> = { character: 1.7, prop: 1 };
export const HEIGHT_HINTS: Record<ModelKind, string> = {
  character: `캐릭터의 키예요. 비우면 ${heightText(DEFAULT_HEIGHT.character)}로 해요.`,
  prop: `가장 긴 쪽의 길이예요. 비우면 ${heightText(DEFAULT_HEIGHT.prop)}로 해요.`,
};

/** A model as typed into the form; the size stays text so it can be empty. */
export type ModelDraft = { name: string; label: string; prompt: string; kind: ModelKind; height: string; moves: number[] };

export const emptyDraft = (defaultMoves: number[] = []): ModelDraft =>
  ({ name: "", label: "", prompt: "", kind: "prop", height: "", moves: [...defaultMoves] });

/** Choose or drop one move; a choice past the limit changes nothing. */
export function toggleMove(moves: number[], id: number, max: number): number[] {
  if (moves.includes(id)) return moves.filter((other) => other !== id);
  return moves.length < max ? [...moves, id] : moves;
}

/** The name, the label, the words and the size, by the engine's own limits (clean_spec, add). "" when all are fine. */
function basicsProblem(draft: Pick<ModelDraft, "name" | "label" | "prompt" | "height">, taken: string[]): string {
  if (!MODEL_NAME.test(draft.name)) return "이름은 영어 글자로 시작하고 영어·숫자·밑줄만 31자까지 써요 (예: Hero).";
  if (taken.some((name) => name.toLowerCase() === draft.name.toLowerCase())) return "같은 이름의 모델이 이미 있어요. 다른 이름을 써 주세요.";
  if (draft.label.trim().length > 40) return "보이는 이름은 40자 안으로 써 주세요.";
  if (draft.prompt.trim().length > 800) return "생김새는 800자 안으로 써 주세요.";
  const height = draft.height.trim();
  if (height && !(Number(height) >= 0.05 && Number(height) <= 30)) return "크기는 0.05~30미터로 써 주세요.";
  return "";
}

/** Why this model cannot be added yet ("" when it can). `taken`: the names of the series' models. */
export function draftProblem(draft: ModelDraft, taken: string[], maxMoves: number): string {
  const basics = basicsProblem(draft, taken);
  if (basics) return basics;
  // The engine would take a model without words, but fal could never make it.
  if (!draft.prompt.trim()) return "어떻게 생겼는지 글로 써 주세요.";
  if (draft.kind === "character" && draft.moves.length > maxMoves) return `움직임은 ${maxMoves}개까지 골라요.`;
  return "";
}

const basicsBody = (draft: Pick<ModelDraft, "name" | "label" | "prompt" | "kind" | "height">) => ({
  name: draft.name, label: draft.label.trim(), prompt: draft.prompt.trim(), kind: draft.kind,
  ...(draft.height.trim() ? { height: Number(draft.height) } : {}),
});

/** POST /api/series/{id}/models. An empty size is left out (the engine then uses its own); only a character has moves. */
export const draftBody = (draft: ModelDraft) => ({ ...basicsBody(draft), ...(draft.kind === "character" ? { moves: draft.moves } : {}) });

// ---- 3D models: one brought in as files (studio/models3d.py import_files) ----

export type ClipDraft = { name: string; path: string };
export type FileDraft = Omit<ModelDraft, "moves"> & { model: string; concept: string; clips: ClipDraft[] };

export const emptyFileDraft = (): FileDraft => ({ name: "", label: "", prompt: "", kind: "prop", height: "", model: "", concept: "", clips: [] });

/** A path as Explorer's "경로로 복사" gives it: the spaces and the quotes around it are dropped. */
export const cleanPath = (text: string) => text.trim().replace(/^"(.*)"$/, "$1").trim();

const endsWith = (path: string, endings: string[]) => endings.some((ending) => cleanPath(path).toLowerCase().endsWith(ending));
const MODEL_FILES = [".glb", ".fbx"];
const IMAGE_FILES = [".png", ".jpg", ".jpeg"];

/** The clip rows that were filled in at all; only a character has clips. */
const usedClips = (draft: Pick<FileDraft, "kind" | "clips">) =>
  (draft.kind === "character" ? draft.clips.filter((clip) => clip.name.trim() || cleanPath(clip.path)) : []);

/** Why these files cannot be brought in yet ("" when they can). The engine looks at the files themselves. */
export function fileProblem(draft: FileDraft, taken: string[]): string {
  const basics = basicsProblem(draft, taken);
  if (basics) return basics;
  if (!endsWith(draft.model, MODEL_FILES)) return "모델 파일은 .glb나 .fbx 파일의 전체 경로로 써 주세요.";
  if (cleanPath(draft.concept) && !endsWith(draft.concept, IMAGE_FILES)) return "그림은 PNG나 JPG 파일로 골라 주세요.";
  const clips = usedClips(draft);
  if (clips.some((clip) => !MODEL_NAME.test(clip.name.trim()))) return "움직임 이름은 영어 글자로 시작하고 영어·숫자·밑줄만 써요 (예: Run).";
  if (clips.some((clip) => !endsWith(clip.path, MODEL_FILES))) return "움직임 파일은 .glb나 .fbx 파일의 전체 경로로 써 주세요.";
  // Two clips of one name would be kept as one file.
  if (new Set(clips.map((clip) => clip.name.trim().toLowerCase())).size < clips.length) return "움직임 이름이 겹쳐요. 서로 다르게 써 주세요.";
  return "";
}

/** POST /api/series/{id}/models/import. */
export function fileBody(draft: FileDraft) {
  const clips = usedClips(draft).map((clip) => ({ name: clip.name.trim(), path: cleanPath(clip.path) }));
  return {
    ...basicsBody(draft), model: cleanPath(draft.model),
    ...(cleanPath(draft.concept) ? { concept: cleanPath(draft.concept) } : {}),
    ...(clips.length ? { animations: clips } : {}),
  };
}
