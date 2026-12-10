import { describe, expect, it } from "vitest";
import type { EpisodeState, GameSound, Model3D, NeedItem } from "./episodeTypes";
import { asksPrep, basicLabel, needState, needUsd, prepPending, prepSay, prepSummary, sceneWords, soundUsd, startHint } from "./prepRules";

const unity = { gameProjectPath: "C:\\Game", gameKind: "unity" as const };
const python = { gameProjectPath: "", gameKind: "python" as const };
const item = (over: Partial<NeedItem> = {}): NeedItem => ({ id: "n1", kind: "model", name: "Slime", label: "슬라임", why: "장면 2에 나와요", look: "a green slime",
  scenes: [2], choice: null, refId: null, ...over } as NeedItem);
const model = (over: Partial<Model3D> = {}) => ({ id: "m1", status: "new", source: "fal", quoteUsd: 0.24, steps: {}, ...over } as unknown as Model3D);
const sound = (over: Partial<GameSound> = {}) => ({ id: "s1", status: "new", source: "fal", quoteUsd: 0.01, step: "", ...over } as unknown as GameSound);

describe("재료 고르기", () => {
  it("is asked only for a Unity game, until it was decided once or the outline is confirmed", () => {
    expect(asksPrep(unity)).toBe(true);
    expect(asksPrep(python)).toBe(false);
    expect(asksPrep(null)).toBe(false);
    expect(prepPending(unity, {} as EpisodeState)).toBe(true);
    expect(prepPending(unity, { needs: { items: [], askedAt: "t", decidedAt: null } } as unknown as EpisodeState)).toBe(true);
    expect(prepPending(unity, { needs: { items: [], askedAt: "t", decidedAt: "t" } } as unknown as EpisodeState)).toBe(false);
    expect(prepPending(unity, { confirmedAt: "t" } as EpisodeState)).toBe(false);
    expect(prepPending(python, {} as EpisodeState)).toBe(false);
  });

  it("prices a sound by its seconds, a cent at least", () => {
    expect(soundUsd("sfx", 2)).toBe(0.01);
    expect(soundUsd("sfx", 10)).toBe(0.02);
    expect(soundUsd("music", 30)).toBe(0.3);
    expect(needUsd(item({ kind: "music", seconds: 20 }), null)).toBe(0.2);
    expect(needUsd(item(), null)).toBeNull();           // a model's price waits for the price list
  });

  it("reads a card's state from the choice and what the series holds", () => {
    expect(needState(item(), null, false)).toBe("open");
    expect(needState(item({ choice: "basic" }), null, false)).toBe("basic");
    expect(needState(item({ choice: "make" }), model(), false)).toBe("chosen");
    expect(needState(item({ choice: "make" }), model({ steps: { image: "done" } } as Partial<Model3D>), false)).toBe("sketched");
    expect(needState(item({ choice: "make" }), model(), true)).toBe("making");
    expect(needState(item({ choice: "make" }), model({ status: "working" } as Partial<Model3D>), false)).toBe("making");
    expect(needState(item({ choice: "make" }), model({ status: "ready" } as Partial<Model3D>), false)).toBe("ready");
    expect(needState(item({ choice: "make" }), model({ status: "failed" } as Partial<Model3D>), false)).toBe("failed");
    expect(needState(item({ choice: "make" }), model({ steps: { mesh: "submitting" } } as Partial<Model3D>), false)).toBe("unsure");
    expect(needState(item({ kind: "sfx", choice: "make" }), sound({ step: "submitting" } as Partial<GameSound>), false)).toBe("unsure");
    // A free stand-in is ready in the game, yet the card still shows the free choice.
    expect(needState(item({ kind: "sfx", choice: "basic" }), sound({ source: "free", status: "ready" } as Partial<GameSound>), false)).toBe("basic");
  });

  it("names the free side", () => {
    expect(basicLabel(item(), null)).toBe("기본 도형으로");
    expect(basicLabel(item({ kind: "music" }), { id: "calm", name: "잔잔한", use: "" } as never)).toBe("무료 음악 «잔잔한»");
    expect(basicLabel(item({ kind: "sfx" }), null)).toBe("소리 없이");
    expect(sceneWords([2, 3])).toBe("장면 2·3");
    expect(sceneWords([])).toBe("");
  });

  it("sums what is open and what is owed", () => {
    const summary = prepSummary([{ state: "open", usd: 0.24 }, { state: "chosen", usd: 0.24 }, { state: "sketched", usd: 0.2 },
      { state: "ready", usd: 0 }, { state: "basic", usd: 0.01 }, { state: "making", usd: 0.3 }]);
    expect(summary).toEqual({ open: 1, unmade: 2, making: 1, ready: 1, usd: 0.44 });
    expect(startHint(summary)).toContain("끝나면");
    expect(startHint({ ...summary, making: 0 })).toContain("정하지 않은 1개와 아직 안 만든 2개");
    expect(startHint({ open: 0, unmade: 0, making: 0, ready: 2, usd: 0 })).toBe("누르면 AI가 게임을 고치기 시작해요.");
    expect(prepSay(0, summary).mood).toBe("thumbsup");
    expect(prepSay(3, { ...summary, making: 0 }).text).toContain("3개");
    expect(prepSay(2, { open: 0, unmade: 0, making: 0, ready: 2, usd: 0 }).mood).toBe("check");
  });
});
