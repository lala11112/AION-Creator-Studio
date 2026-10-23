import { describe, it, expect } from "vitest";
import * as state from "./state";
import type { Scene } from "./types";

const scene = (): Scene => ({
  id: "scene",
  title: "장면",
  script: "사용자 원문",
  speaker: "나",
  description: "",
  shotPrompt: "",
  status: "filmed",
  included: true,
  duration: 10,
  videoIn: 5,
  videoOut: 15,
  videoAssetId: "video",
  voiceAssetId: null,
  imageAssetId: null,
  storyboards: [],
  captions: [{ id: "caption", start: 0, end: 10, text: "이전 자막" }],
});

describe("AION real clip editing", () => {
  it("keeps script and original scene when replacing the displayed caption", () => {
    const fn = (state as any).withSceneCaption;
    expect(fn).toBeTypeOf("function");
    const original = scene();
    const changed = fn(original, "새 자막");
    expect(changed.script).toBe("사용자 원문");
    expect(changed.captions[0]).toMatchObject({
      start: 0,
      end: 10,
      text: "새 자막",
    });
    expect(original.captions[0].text).toBe("이전 자막");
  });
  it("rejects out-of-source trims and clamps subtitle duration to the new clip", () => {
    const fn = (state as any).editClip;
    expect(fn).toBeTypeOf("function");
    expect(() => fn(scene(), -1, 4, 20)).toThrow();
    expect(() => fn(scene(), 4, 25, 20)).toThrow();
    expect(() => fn(scene(), 4, 4, 20)).toThrow();
    const changed = fn(scene(), 7, 10, 20);
    expect(changed).toMatchObject({
      videoIn: 7,
      videoOut: 10,
      duration: 3,
      script: "사용자 원문",
    });
    expect(changed.captions[0].end).toBe(3);
  });
});
