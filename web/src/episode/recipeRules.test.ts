import { describe, expect, it } from "vitest";
import { applyPreset, funSum, mixGap, setFun } from "./recipeRules";
import type { FunMix, RecipeLibrary } from "./episodeTypes";

const base: FunMix = { laugh: 45, tension: 25, achieve: 20, empathy: 10, learn: 0 };
const library = {
  skeletons: [{ id: "try_fail", name: "시도-실패 반복", summary: "", source: "" }],
  principles: [{ id: "value_turn", name: "가치 전환", summary: "", source: "" }],
  fun: [],
  techniques: [],
  presets: [
    { id: "variety", name: "예능형", skeleton: "try_fail", fun: { laugh: 50, tension: 25, achieve: 15, empathy: 10, learn: 0 } },
  ],
} as RecipeLibrary;

describe("setFun", () => {
  it("keeps the total at 100 and the chosen value", () => {
    const next = setFun(base, "laugh", 60);
    expect(next.laugh).toBe(60);
    expect(funSum(next)).toBe(100);
    expect(next.tension).toBeLessThan(25);
  });
  it("clamps below zero and above 100", () => {
    expect(setFun(base, "laugh", -5).laugh).toBe(0);
    expect(funSum(setFun(base, "laugh", -5))).toBe(100);
    const all = setFun(base, "laugh", 101);
    expect(all).toEqual({ laugh: 100, tension: 0, achieve: 0, empathy: 0, learn: 0 });
  });
  it("spreads evenly when the others were all zero", () => {
    const next = setFun({ laugh: 100, tension: 0, achieve: 0, empathy: 0, learn: 0 }, "laugh", 60);
    expect(next.laugh).toBe(60);
    expect(funSum(next)).toBe(100);
    expect(next.tension).toBe(10);
  });
  it("rounds to whole numbers", () => {
    const next = setFun(base, "empathy", 33);
    expect(Object.values(next).every(Number.isInteger)).toBe(true);
    expect(funSum(next)).toBe(100);
  });
});

describe("applyPreset and mixGap", () => {
  it("copies the preset skeleton and fun", () => {
    const recipe = applyPreset(library, "variety");
    expect(recipe.fun.laugh).toBe(50);
    expect(recipe.skeleton).toBe("try_fail");
    expect(recipe.presetId).toBe("variety");
    expect(recipe.principles.value_turn).toBe("mid");
  });
  it("reports the largest difference", () => {
    expect(mixGap(base, { laugh: 30, tension: 25, achieve: 30, empathy: 15, learn: 0 })).toBe(15);
  });
});
