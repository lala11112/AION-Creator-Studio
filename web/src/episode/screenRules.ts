import type { CameraPreset, Cut, CutSketch, EpisodeScene, ImageModel, Series } from "./episodeTypes";

/** What is on screen while a line is spoken (studio/screens.py): the cut's words, changed right beside the line, and
 *  a picture of it. */
export const SCREEN_LIMIT = 300;

/** The picture model the settings chose (studio/images.py chosen): the saved one, else the default. Null when the
 *  engine sent no list, and then nothing is offered for money. */
export function pictureModel(settings: { imageModel?: string; imageModels?: ImageModel[] }): ImageModel | null {
  const models = settings.imageModels ?? [];
  return models.find((m) => m.id === settings.imageModel) ?? models.find((m) => m.default) ?? null;
}

export const CAMERA_NAMES: { id: CameraPreset; label: string }[] = [
  { id: "game", label: "게임 카메라" }, { id: "side", label: "측면" }, { id: "top", label: "위쪽" },
  { id: "diagonal", label: "사선" }, { id: "closeup", label: "클로즈업" }, { id: "orbit", label: "회전" },
];

type Spoken = { key: string; sceneId: string; text: string };

/** The cut on screen while this line is spoken. Cuts share a scene's time equally (studio/assemble.py); before the
 *  voices exist a line's place in that time is read from the length of the lines' text. */
export function cutAt(scene: Pick<EpisodeScene, "cuts"> | undefined, lines: Spoken[], line: Spoken): { cut: Cut; index: number; count: number } | null {
  const cuts = scene?.cuts ?? [];
  if (!cuts.length) return null;
  const own = lines.filter((l) => l.sceneId === line.sceneId);
  const weight = (l: Spoken) => Math.max(1, l.text.length);
  const total = own.reduce((sum, l) => sum + weight(l), 0);
  let before = 0;
  for (const l of own) {
    if (l.key === line.key) break;
    before += weight(l);
  }
  const middle = total ? (before + weight(line) / 2) / total : 0;
  const index = Math.min(cuts.length - 1, Math.max(0, Math.floor(middle * cuts.length)));
  return { cut: cuts[index], index, count: cuts.length };
}

/** The film of the AI at work is the app's own: it has no words to change and nothing to draw. */
export const editable = (cut: Pick<Cut, "source">) => cut.source !== "dev";
/** Only what the app films inside the game has a camera to choose. */
export const hasCamera = (cut: Pick<Cut, "source">) => cut.source === "demo" || cut.source === "camera";
export const DEV_WORDS = "AI가 이 장면을 만드는 모습이 빨리 감기로 나와요. 앱이 알아서 찍어요.";

/** none: no picture. ready: drawn from the words as they are. stale: drawn from earlier words. fetch: sent, its
 *  answer still to be fetched (nothing new is paid). unsure: sent and the answer lost (it may be billed). */
export type SketchState = "none" | "ready" | "stale" | "fetch" | "unsure";
export function sketchState(sketch: CutSketch | null | undefined, cut: Pick<Cut, "content">): SketchState {
  const state = sketch?.request?.state;
  if (state === "submitting") return "unsure";
  if (state === "pending") return "fetch";
  if (!sketch?.file) return "none";
  return (sketch.content ?? "") === cut.content ? "ready" : "stale";
}

/** Paid pictures are offered only in a series that uses fal.ai (a series never asked does, as before). */
export const offersSketch = (series: Pick<Series, "useFal"> | null | undefined) => series?.useFal !== false;

export function screenProblem(text: string): string | null {
  const words = text.replace(/\s+/g, " ").trim();
  if (!words) return "화면에 무엇이 보이는지 써 주세요.";
  if (words.length > SCREEN_LIMIT) return `화면 설명은 ${SCREEN_LIMIT}자까지예요.`;
  return null;
}

/** "화면 2/3" when the scene has more than one cut. */
export const cutPlace = (index: number, count: number) => (count > 1 ? `화면 ${index + 1}/${count}` : "화면");
export const BUILT_NOTE = "이미 찍은 장면이에요. 바꾼 화면은 제작 화면에서 [다시 만들기]를 해야 영상에 나와요.";
