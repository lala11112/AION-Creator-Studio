import { describe, expect, it } from "vitest";
import type { Cut } from "./episodeTypes";
import { cutAt, cutPlace, editable, hasCamera, offersSketch, pictureModel, screenProblem, sketchState } from "./screenRules";

const MODELS = [
  { id: "google/nano-banana-3", name: "Nano Banana 3", maker: "Google", usd: 0.05, note: "", default: true },
  { id: "blackforestlabs/flux-3.1/text-to-image", name: "FLUX 3.1", maker: "Black Forest Labs", usd: 0.03, note: "", default: false },
];

describe("pictureModel", () => {
  it("is the saved model, else the engine's default, else none", () => {
    expect(pictureModel({ imageModel: "blackforestlabs/flux-3.1/text-to-image", imageModels: MODELS })?.usd).toBe(0.03);
    expect(pictureModel({ imageModels: MODELS })?.name).toBe("Nano Banana 3");
    expect(pictureModel({ imageModel: "gone/model", imageModels: MODELS })?.name).toBe("Nano Banana 3");
    expect(pictureModel({ imageModel: "google/nano-banana-3" })).toBeNull();
  });
});

const cut = (id: string, source: Cut["source"] = "demo"): Cut => ({ id, source, content: `화면 ${id}`, camera: "game", effects: [] });
const line = (key: string, text: string, sceneId = "s1") => ({ key, sceneId, text });

describe("대사 때 화면", () => {
  it("finds the cut a line is spoken over by its place in the scene", () => {
    const scene = { cuts: [cut("a"), cut("b")] };
    const lines = [line("1", "가나다라"), line("2", "마바사아"), line("3", "자차카타"), line("4", "파하가나"), line("x", "다른 장면", "s2")];
    expect(cutAt(scene, lines, lines[0])?.cut.id).toBe("a");
    expect(cutAt(scene, lines, lines[1])?.cut.id).toBe("a");
    expect(cutAt(scene, lines, lines[2])?.cut.id).toBe("b");
    expect(cutAt(scene, lines, lines[3])).toMatchObject({ index: 1, count: 2 });
    expect(cutAt({ cuts: [cut("only")] }, lines, lines[3])?.cut.id).toBe("only");
    expect(cutAt({ cuts: [] }, lines, lines[0])).toBeNull();
    expect(cutAt(undefined, lines, lines[0])).toBeNull();
  });

  it("weighs a long line more than a short one", () => {
    const scene = { cuts: [cut("a"), cut("b")] };
    const lines = [line("1", "아주 아주 아주 긴 대사예요. 화면의 대부분을 차지해요."), line("2", "짧아요")];
    expect(cutAt(scene, lines, lines[0])?.cut.id).toBe("a");
    expect(cutAt(scene, lines, lines[1])?.cut.id).toBe("b");
  });

  it("knows what can be changed and drawn", () => {
    expect(editable(cut("a", "dev"))).toBe(false);
    expect(editable(cut("a", "demo"))).toBe(true);
    expect(hasCamera(cut("a", "camera"))).toBe(true);
    expect(hasCamera(cut("a", "screen"))).toBe(false);
    expect(offersSketch({ useFal: false })).toBe(false);
    expect(offersSketch({})).toBe(true);
    expect(offersSketch(null)).toBe(true);
    expect(cutPlace(1, 3)).toBe("화면 2/3");
    expect(cutPlace(0, 1)).toBe("화면");
  });

  it("reads a picture's state", () => {
    const c = cut("a");
    expect(sketchState(undefined, c)).toBe("none");
    expect(sketchState({ file: "a.png", content: c.content }, c)).toBe("ready");
    expect(sketchState({ file: "a.png", content: "옛 화면" }, c)).toBe("stale");
    expect(sketchState({ request: { state: "pending" } }, c)).toBe("fetch");
    expect(sketchState({ file: "a.png", content: c.content, request: { state: "submitting" } }, c)).toBe("unsure");
  });

  it("refuses empty and too long words", () => {
    expect(screenProblem("   ")).toContain("써 주세요");
    expect(screenProblem("가".repeat(301))).toContain("300자");
    expect(screenProblem("주인공이 문을 연다")).toBeNull();
  });
});
