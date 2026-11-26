import { FUN_IDS, type FunId, type FunMix, type Recipe, type RecipeLibrary } from "./episodeTypes";

export const funSum = (fun: FunMix) => FUN_IDS.reduce((total, id) => total + fun[id], 0);

/** Set one fun ratio and rescale the others in proportion so the total stays 100 (whole numbers). */
export function setFun(fun: FunMix, id: FunId, value: number): FunMix {
  const fixed = Math.min(100, Math.max(0, Math.round(value)));
  const others = FUN_IDS.filter((key) => key !== id);
  const before = others.reduce((total, key) => total + fun[key], 0);
  const remaining = 100 - fixed;
  const next = { ...fun, [id]: fixed } as FunMix;
  if (before > 0) {
    for (const key of others) next[key] = Math.round((fun[key] * remaining) / before);
  } else {
    others.forEach((key, i) => (next[key] = Math.floor(remaining / others.length) + (i < remaining % others.length ? 1 : 0)));
  }
  const error = 100 - funSum(next);
  if (error !== 0 && remaining > 0) {
    const biggest = others.reduce((a, b) => (next[b] > next[a] ? b : a));
    next[biggest] += error;
  }
  return next;
}

export function applyPreset(library: RecipeLibrary, presetId: string): Recipe {
  const preset = library.presets.find((p) => p.id === presetId);
  if (!preset) throw new Error("프리셋을 찾을 수 없어요.");
  return {
    skeleton: preset.skeleton,
    principles: Object.fromEntries(library.principles.map((p) => [p.id, "mid"])),
    fun: { ...preset.fun },
    techniques: [],
    reason: "",
    presetId,
  };
}

/** Largest per-fun difference between the target recipe and what the draft actually does. */
export const mixGap = (target: FunMix, actual: FunMix) =>
  Math.max(...FUN_IDS.map((id) => Math.abs(target[id] - actual[id])));

/** Same rule as studio/recipe.py actual_mix: share of runtime per main fun. */
export function actualMix(scenes: { mainFun?: FunId | null; duration: number }[]): FunMix {
  const totals = Object.fromEntries(FUN_IDS.map((id) => [id, 0])) as FunMix;
  for (const scene of scenes) if (scene.mainFun) totals[scene.mainFun] += Math.max(0, scene.duration || 0);
  const whole = funSum(totals);
  if (!whole) return totals;
  const mix = Object.fromEntries(FUN_IDS.map((id) => [id, Math.round((totals[id] * 100) / whole)])) as FunMix;
  const biggest = FUN_IDS.reduce((a, b) => (totals[b] > totals[a] ? b : a));
  mix[biggest] += 100 - funSum(mix);
  return mix;
}
