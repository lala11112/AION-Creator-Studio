import { describe, expect, it } from "vitest";
import type { AssetPack, Model3D, ModelPrices } from "./episodeTypes";
import {
  FETCH_NOTE, KEY_HINT, KIND_NAMES, MAX_PACKS, MODEL_NAME, NO_PROMPT, PACK_GONE, PHASE_CHIPS, RELEASE, STEP_NAMES, STUCK, STUCK_AFTER_MS, UNCERTAIN,
  cleanPath, costLine, draftBody, draftProblem, emptyDraft, emptyFileDraft, fileBody, fileProblem, heightText, kitOf, kitSaveBody, looksStuck,
  makeAction, modelFacts, modelPhase, movesLine, newQuoteUsd, owedLine, owedSteps, packName, packRows, packSize, partsLine, removable, spentLine,
  stepPrice, stepsLine, stepsOf, stepsUsd, toggleMove, togglePack, usdText,
} from "./gameKitRules";

// studio/models3d.py PRICES (fal pricing, checked 2026-12-08)
const PRICES: ModelPrices = { image: 0.04, prop: 0.2, character: 0.8, rig: 0.8 };
const NOW = Date.parse("2026-12-09T12:00:00+00:00");
const model = (over: Partial<Model3D> = {}): Model3D => ({
  id: "m1", name: "Torii", label: "도리이", prompt: "붉은 도리이", kind: "prop", height: 6, moves: [], turn: 0, pivot: "bottom", status: "new",
  source: "fal", error: null, files: {}, steps: { image: "todo", mesh: "todo" }, usd: 0, quoteUsd: 0.24, moveNames: [],
  createdAt: "2026-12-09T11:00:00+00:00", updatedAt: "2026-12-09T11:59:00+00:00", ...over,
});

describe("what the series saves", () => {
  it("reads a series from before the kit as off and empty, and never hands out the series' own list", () => {
    expect(kitOf({})).toEqual({ clipUi: false, assetPacks: [] });
    const series = { clipUi: true, assetPacks: ["A/b.unitypackage"] };
    const kit = kitOf(series);
    expect(kit).toEqual(series);
    kit.assetPacks.push("x");
    expect(series.assetPacks).toEqual(["A/b.unitypackage"]);
  });
  it("sends the kit only for a Unity series", () => {
    const kit = { clipUi: true, assetPacks: ["A/b.unitypackage"] };
    expect(kitSaveBody("unity", kit)).toEqual(kit);
    expect(kitSaveBody("python", kit)).toEqual({});
    expect(kitSaveBody("", kit)).toEqual({});
  });
});

describe("Asset Store packages", () => {
  const packs: AssetPack[] = [
    { id: "Hovl Studio/Particle Systems/Sword slashes.unitypackage", name: "Sword slashes", publisher: "Hovl Studio", category: "Particle Systems", size: 12.3 * 1024 * 1024 },
    { id: "Loose.unitypackage", name: "Loose", publisher: "", category: "", size: 2048 },
  ];
  it("lists what is on this PC with its publisher and size, ticked when chosen", () => {
    expect(packRows(packs, ["Loose.unitypackage"])).toEqual([
      { id: packs[0].id, name: "Sword slashes", note: "Hovl Studio · 12.3MB", checked: false, missing: false },
      { id: "Loose.unitypackage", name: "Loose", note: "2KB", checked: true, missing: false },
    ]);
  });
  it("keeps a chosen package that is not here any more, so it can be unticked", () => {
    expect(packRows([], ["Maker/Tools/Old Pack.unitypackage"])).toEqual([
      { id: "Maker/Tools/Old Pack.unitypackage", name: "Old Pack", note: PACK_GONE, checked: true, missing: true },
    ]);
    expect(packName("Old.UnityPackage")).toBe("Old");
  });
  it("ticks and unticks, and stops at the engine's limit", () => {
    expect(togglePack([], "a")).toEqual(["a"]);
    expect(togglePack(["a", "b"], "a")).toEqual(["b"]);
    const full = Array.from({ length: MAX_PACKS }, (_, i) => `p${i}`);
    expect(togglePack(full, "one-more")).toBe(full);
    expect(togglePack(full, "p0")).toHaveLength(MAX_PACKS - 1);
    expect(MAX_PACKS).toBe(12);   // studio/unitypackage.py MAX_PACKS
  });
  it("writes a size in the unit that fits", () => {
    expect(packSize(840 * 1024)).toBe("840KB");
    expect(packSize(1.5 * 1024 ** 3)).toBe("1.5GB");
  });
});

describe("money", () => {
  it("shows two decimals and never less than the amount", () => {
    expect(usdText(0.24)).toBe("$0.24");
    expect(usdText(1.64)).toBe("$1.64");
    expect(usdText(0)).toBe("$0.00");
    expect(usdText(2)).toBe("$2.00");
    expect(usdText(0.241)).toBe("$0.25");
    expect(usdText(0.2449)).toBe("$0.25");
  });
  it("does not take floating point dust for part of a cent", () => {
    expect(0.04 + 0.2).not.toBe(0.24);
    expect(usdText(0.04 + 0.2)).toBe("$0.24");
    expect(usdText(0.04 + 0.8 + 0.8)).toBe("$1.64");
    expect(usdText(0.1 + 0.2)).toBe("$0.30");
  });
});

describe("what a model costs (studio/models3d.py steps_of, step_price, quote_usd)", () => {
  it("a prop is a picture and a mesh; a character also gets a rig", () => {
    expect(stepsOf("prop")).toEqual(["image", "mesh"]);
    expect(stepsOf("character")).toEqual(["image", "mesh", "rig"]);
    expect(stepPrice(PRICES, "prop", "mesh")).toBe(0.2);
    expect(stepPrice(PRICES, "character", "mesh")).toBe(0.8);
    expect(stepPrice(PRICES, "character", "image")).toBe(0.04);
  });
  it("quotes a new model as the engine does: $0.24 for a prop, $1.64 for a character", () => {
    expect(newQuoteUsd(PRICES, "prop")).toBe(0.24);
    expect(newQuoteUsd(PRICES, "character")).toBe(1.64);
    expect(partsLine(PRICES, "prop", stepsOf("prop"))).toBe("컨셉 그림 $0.04 + 3D 모델 $0.20");
    expect(partsLine(PRICES, "character", stepsOf("character"))).toBe("컨셉 그림 $0.04 + 3D 모델 $0.80 + 뼈대와 움직임 $0.80");
  });
  it("rounds a part of a cent up, never down", () => {
    expect(newQuoteUsd({ ...PRICES, image: 0.041 }, "prop")).toBe(0.25);
    expect(newQuoteUsd({ ...PRICES, image: 0.0449 }, "prop")).toBe(0.25);
  });
  it("gives no quote when the price list lacks a step", () => {
    expect(newQuoteUsd(null, "prop")).toBeNull();
    expect(newQuoteUsd({ image: 0.04, prop: 0.2 } as ModelPrices, "character")).toBeNull();
    expect(newQuoteUsd({ ...PRICES, rig: Number.NaN }, "character")).toBeNull();
    expect(newQuoteUsd({ ...PRICES, rig: Number.NaN }, "prop")).toBe(0.24);
    expect(partsLine(null, "prop", stepsOf("prop"))).toBe("");
    expect(stepsUsd(PRICES, "prop", [])).toBe(0);
  });
  it("owes only the steps that were not sent or that came back failed", () => {
    expect(owedSteps(model())).toEqual(["image", "mesh"]);
    expect(owedSteps(model({ steps: { image: "done", mesh: "pending" } }))).toEqual([]);
    expect(owedSteps(model({ steps: { image: "done", mesh: "failed" } }))).toEqual(["mesh"]);
    expect(owedSteps(model({ kind: "character", steps: { image: "done", mesh: "done", rig: "submitting" } }))).toEqual(["rig"]);
    expect(owedSteps(model({ kind: "character", steps: {} }))).toEqual(["image", "mesh", "rig"]);
  });
  it("names the parts of what is owed only when they add up to the engine's amount", () => {
    expect(owedLine(PRICES, model())).toBe("컨셉 그림 $0.04 + 3D 모델 $0.20");
    expect(owedLine(PRICES, model({ steps: { image: "done", mesh: "failed" }, quoteUsd: 0.2 }))).toBe("3D 모델 $0.20");
    expect(owedLine(PRICES, model({ quoteUsd: 0.3 }))).toBe("");
    expect(owedLine(null, model())).toBe("");
  });
});

describe("where a model stands", () => {
  it("reads the engine's status and steps", () => {
    expect(modelPhase(model(), NOW)).toBe("new");
    expect(modelPhase(model({ status: "working" }), NOW)).toBe("working");
    expect(modelPhase(model({ status: "ready" }), NOW)).toBe("ready");
    expect(modelPhase(model({ status: "failed", steps: { image: "done", mesh: "pending" } }), NOW)).toBe("stopped");
    expect(modelPhase(model({ status: "failed", steps: { image: "submitting", mesh: "todo" } }), NOW)).toBe("uncertain");
  });
  it("takes a model working with no change for half an hour as left behind by a stopped engine", () => {
    const old = new Date(NOW - STUCK_AFTER_MS - 1000).toISOString();
    expect(looksStuck(model({ status: "working" }), NOW)).toBe(false);
    expect(looksStuck(model({ status: "working", updatedAt: old }), NOW)).toBe(true);
    expect(looksStuck(model({ status: "failed", updatedAt: old }), NOW)).toBe(false);
    expect(looksStuck(model({ status: "working", updatedAt: undefined }), NOW)).toBe(false);
    expect(modelPhase(model({ status: "working", updatedAt: old }), NOW)).toBe("stopped");
    expect(modelPhase(model({ status: "working", updatedAt: old, steps: { image: "submitting" } }), NOW)).toBe("uncertain");
    expect(STUCK_AFTER_MS).toBeGreaterThan(1500 * 1000);   // longer than one step's wait (studio/models3d.py deadline)
  });
  it("offers to pay the engine's own amount, to fetch what was paid for, or nothing", () => {
    expect(makeAction(model(), "new")).toEqual({ kind: "pay", usd: 0.24, label: "만들기 · $0.24" });
    expect(makeAction(model({ kind: "character", quoteUsd: 1.64 }), "stopped")).toEqual({ kind: "pay", usd: 1.64, label: "만들기 · $1.64" });
    expect(makeAction(model({ status: "failed", quoteUsd: 0 }), "stopped")).toEqual({ kind: "fetch", label: "이어서 받기" });
    expect(makeAction(model({ prompt: "  " }), "new")).toEqual({ kind: "blocked", why: NO_PROMPT });
    expect(makeAction(model({ status: "ready", quoteUsd: 0 }), "ready")).toBeNull();
    expect(makeAction(model({ status: "working" }), "working")).toBeNull();
    expect(makeAction(model(), "uncertain")).toBeNull();
    expect(makeAction(model({ source: "file", status: "ready", quoteUsd: 0 }), "ready")).toBeNull();
  });
  it("says what a model is in one line", () => {
    expect(modelFacts(model())).toBe("Torii · 소품 · 6m");
    expect(modelFacts(model({ name: "Hero", kind: "character", height: 1.7 }))).toBe("Hero · 캐릭터 · 1.7m");
    expect([heightText(1.7000000001), heightText(0.05), heightText(30)]).toEqual(["1.7m", "0.05m", "30m"]);
  });
  it("lists a character's moves by their Korean names, a file model's clips by their own", () => {
    const moveNames = [{ id: 89, name: "Combat_Stance", label: "전투 자세" }, { id: 4, name: "Attack", label: "베기" }];
    expect(movesLine(model({ kind: "character", moveNames }))).toBe("움직임: 전투 자세, 베기");
    expect(movesLine(model({ kind: "character", files: { animations: [{ name: "Idle", file: "anim_Idle.fbx", loop: true }] } }))).toBe("움직임: Idle");
    expect(movesLine(model({ kind: "character" }))).toBe("");
    expect(movesLine(model({ moveNames }))).toBe("");
  });
  it("says what it cost, and calls an unfinished model's sum what it is", () => {
    expect(costLine(model(), "new")).toBe("");
    expect(costLine(model({ usd: 0.24 }), "ready")).toBe("$0.24 들었어요");
    expect(costLine(model({ usd: 0.04 }), "stopped")).toBe("지금까지 보낸 요청 $0.04");
    expect(costLine(model({ source: "file" }), "ready")).toBe("파일로 넣었어요");
    expect(costLine(model({ source: "file", usd: 1.64 }), "ready")).toBe("파일로 넣었어요 · $1.64 들었어요");
    // The same words go into the question asked before a model is taken out.
    expect(spentLine(model(), "new")).toBe("");
    expect(spentLine(model({ usd: 0.24 }), "ready")).toBe("$0.24 들었어요");
    expect(spentLine(model({ usd: 0.04 }), "uncertain")).toBe("지금까지 보낸 요청 $0.04");
    expect(spentLine(model({ source: "file" }), "ready")).toBe("");
  });
  it("does not offer to take out a model the engine holds as being made, even a stuck one", () => {
    // studio/models3d.py remove(): "만드는 중인 모델이에요. 끝난 뒤에 지워 주세요."
    expect(removable(model({ status: "working" }))).toBe(false);
    expect(removable(model({ status: "working", updatedAt: new Date(NOW - STUCK_AFTER_MS - 1000).toISOString() }))).toBe(false);
    for (const status of ["new", "failed", "ready"] as const) expect(removable(model({ status }))).toBe(true);
    expect(STUCK).toContain("다시 만들면 이어서 해요");
  });
  it("shows how far a started model got", () => {
    expect(stepsLine(model())).toBe("");
    expect(stepsLine(model({ status: "failed", steps: { image: "done", mesh: "pending" } }))).toBe("컨셉 그림 완료 · 3D 모델 결과 기다림");
    expect(stepsLine(model({ kind: "character", status: "working", steps: { image: "done", mesh: "failed" } }))).toBe("컨셉 그림 완료 · 3D 모델 실패 · 뼈대와 움직임 아직");
    expect(stepsLine(model({ status: "ready", steps: { image: "done", mesh: "done" } }))).toBe("");
    expect(stepsLine(model({ source: "file", status: "ready" }))).toBe("");
    // a request on its way while a job follows it is not something to go and check
    const sending = model({ status: "working", steps: { image: "submitting" } });
    expect(stepsLine(sending, "working")).toBe("컨셉 그림 보내는 중 · 3D 모델 아직");
    expect(stepsLine(sending, "uncertain")).toBe("컨셉 그림 확인 필요 · 3D 모델 아직");
    expect(stepsLine(sending)).toBe("컨셉 그림 확인 필요 · 3D 모델 아직");
  });
});

describe("a new model", () => {
  const draft = { ...emptyDraft([89, 16]), name: "Hero", prompt: "네온 사무라이 로봇" };
  it("starts as a prop with the engine's usual moves kept for a character", () => {
    const moves = [89, 16];
    const made = emptyDraft(moves);
    expect(made).toEqual({ name: "", label: "", prompt: "", kind: "prop", height: "", moves: [89, 16] });
    made.moves.push(4);
    expect(moves).toEqual([89, 16]);
  });
  it("takes the names the engine takes", () => {
    for (const good of ["Hero", "a", "Sword_2", "A".repeat(31)]) expect(MODEL_NAME.test(good)).toBe(true);
    for (const bad of ["", "2Hero", "_x", "주인공", "My Hero", "a-b", "A".repeat(32)]) expect(MODEL_NAME.test(bad)).toBe(false);
  });
  it("says what is missing before the engine has to", () => {
    expect(draftProblem(draft, [], 10)).toBe("");
    expect(draftProblem({ ...draft, name: "주인공" }, [], 10)).toContain("영어 글자로 시작");
    expect(draftProblem(draft, ["Torii", "hero"], 10)).toContain("같은 이름");
    expect(draftProblem({ ...draft, label: "가".repeat(41) }, [], 10)).toContain("40자");
    expect(draftProblem({ ...draft, prompt: " " }, [], 10)).toBe("어떻게 생겼는지 글로 써 주세요.");
    expect(draftProblem({ ...draft, prompt: "가".repeat(801) }, [], 10)).toContain("800자");
    for (const height of ["0", "0.04", "31", "큰", "1,7"]) expect(draftProblem({ ...draft, height }, [], 10)).toContain("0.05~30미터");
    for (const height of ["", " ", "0.05", "1.7", "30"]) expect(draftProblem({ ...draft, height }, [], 10)).toBe("");
    const many = Array.from({ length: 11 }, (_, i) => i);
    expect(draftProblem({ ...draft, kind: "character", moves: many }, [], 10)).toBe("움직임은 10개까지 골라요.");
    expect(draftProblem({ ...draft, kind: "prop", moves: many }, [], 10)).toBe("");
  });
  it("sends a size only when one was typed, and moves only for a character", () => {
    expect(draftBody({ ...draft, label: " 주인공 ", prompt: " 네온 사무라이 로봇 " }))
      .toEqual({ name: "Hero", label: "주인공", prompt: "네온 사무라이 로봇", kind: "prop" });
    expect(draftBody({ ...draft, kind: "character", height: " 1.8 " }))
      .toEqual({ name: "Hero", label: "", prompt: "네온 사무라이 로봇", kind: "character", height: 1.8, moves: [89, 16] });
  });
  it("chooses moves up to the limit", () => {
    expect(toggleMove([89], 4, 10)).toEqual([89, 4]);
    expect(toggleMove([89, 4], 89, 10)).toEqual([4]);
    const full = [1, 2];
    expect(toggleMove(full, 3, 2)).toBe(full);
    expect(toggleMove(full, 2, 2)).toEqual([1]);
  });
});

describe("a model brought in as files", () => {
  const files = { ...emptyFileDraft(), name: "Hero", model: "D:\\모델\\hero.fbx" };
  it("takes a path as Explorer copies it", () => {
    expect(cleanPath('  "D:\\내 모델\\hero.fbx"  ')).toBe("D:\\내 모델\\hero.fbx");
    expect(cleanPath("D:\\a.glb")).toBe("D:\\a.glb");
    expect(cleanPath('"')).toBe('"');
  });
  it("asks for a model file, and checks the picture and the clips only when given", () => {
    expect(fileProblem(files, [])).toBe("");
    expect(fileProblem({ ...files, model: '"D:\\모델\\HERO.GLB"' }, [])).toBe("");
    expect(fileProblem({ ...files, model: "" }, [])).toContain(".glb나 .fbx");
    expect(fileProblem({ ...files, model: "D:\\hero.obj" }, [])).toContain(".glb나 .fbx");
    expect(fileProblem({ ...files, name: "" }, [])).toContain("영어 글자로 시작");
    expect(fileProblem(files, ["HERO"])).toContain("같은 이름");
    expect(fileProblem({ ...files, concept: "D:\\hero.webp" }, [])).toContain("PNG나 JPG");
    expect(fileProblem({ ...files, concept: "D:\\hero.JPG" }, [])).toBe("");
    const character = { ...files, kind: "character" as const };
    expect(fileProblem({ ...character, clips: [{ name: "", path: "" }] }, [])).toBe("");
    expect(fileProblem({ ...character, clips: [{ name: "달리기", path: "D:\\run.fbx" }] }, [])).toContain("움직임 이름");
    expect(fileProblem({ ...character, clips: [{ name: "Run", path: "D:\\run.mp4" }] }, [])).toContain("움직임 파일");
    expect(fileProblem({ ...character, clips: [{ name: "Run", path: "D:\\a.fbx" }, { name: "run", path: "D:\\b.fbx" }] }, [])).toContain("겹쳐요");
    // A prop has no clips: rows left over from a character are not looked at.
    expect(fileProblem({ ...files, clips: [{ name: "달리기", path: "x" }] }, [])).toBe("");
  });
  it("sends clean paths, and clips only for a character", () => {
    expect(fileBody({ ...files, label: "주인공", height: "1.7", concept: ' "D:\\hero.png" ' }))
      .toEqual({ name: "Hero", label: "주인공", prompt: "", kind: "prop", height: 1.7, model: "D:\\모델\\hero.fbx", concept: "D:\\hero.png" });
    const clips = [{ name: " Run ", path: '"D:\\run.fbx"' }, { name: "", path: " " }];
    expect(fileBody({ ...files, kind: "character", clips }))
      .toEqual({ name: "Hero", label: "", prompt: "", kind: "character", model: "D:\\모델\\hero.fbx", animations: [{ name: "Run", path: "D:\\run.fbx" }] });
    expect(fileBody({ ...files, clips })).not.toHaveProperty("animations");
  });
});

describe("정해 둔 글", () => {
  it("names kinds, steps and states in plain words", () => {
    expect(KIND_NAMES).toEqual({ prop: "소품", character: "캐릭터" });
    expect(STEP_NAMES).toEqual({ image: "컨셉 그림", mesh: "3D 모델", rig: "뼈대와 움직임" });
    expect(Object.fromEntries(Object.entries(PHASE_CHIPS).map(([phase, chip]) => [phase, chip.label])))
      .toEqual({ ready: "준비됨", working: "만드는 중", uncertain: "확인 필요", stopped: "멈춤", new: "만들기 전" });
  });
  it("uses the engine's own name for the button that sends an uncertain request again", () => {
    // studio/models3d.py make(): "…fal.ai 대시보드에서 확인한 뒤 [다시 만들어도 돼요]를 눌러 주세요."
    expect(RELEASE).toBe("다시 만들어도 돼요");
    expect(UNCERTAIN).toContain("돈이 나갔을 수 있어요");
    expect(FETCH_NOTE).toContain("돈이 더 들지 않아요");
    expect(KEY_HINT).toContain("fal.ai 키");
  });
});
