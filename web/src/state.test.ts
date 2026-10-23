import { describe, it, expect } from "vitest";
import {
  newScene,
  moveScene,
  adoptHighlight,
  visibleCaptions,
  prepareMetadata,
  mergeJobProject,
} from "./state";
describe("scene workflow", () => {
  it("retains complete script and boards when moving scenes", () => {
    const a = {
      ...newScene(),
      script: "해작: 첫 줄\n시청자: 두 번째 줄",
      storyboards: [
        {
          id: "board",
          assetId: "asset",
          prompt: "shot",
          provider: "codex",
          createdAt: "",
        },
      ],
    };
    const b = newScene();
    const out = moveScene([a, b], a.id, 1);
    expect(out[1]).toEqual(a);
    expect(out[0]).toEqual(b);
  });
  it("adopts the exact source interval without mutating the candidate", () => {
    const h = {
      id: "h",
      start: 23,
      end: 29,
      title: "순간",
      reason: "반전",
      sourceAssetId: "source",
      included: false,
    };
    const s = adoptHighlight(h);
    expect([s.videoIn, s.videoOut, s.duration, s.videoAssetId]).toEqual([
      23,
      29,
      6,
      "source",
    ]);
    expect(h.included).toBe(false);
  });
  it("shows only captions active in scene local time", () => {
    expect(
      visibleCaptions(
        [
          { id: "a", start: 0, end: 2, text: "a" },
          { id: "b", start: 2, end: 4, text: "b" },
        ],
        2,
      ).map((c) => c.text),
    ).toEqual(["b"]);
  });
  it("requires explicit disclosure choices and defaults privacy to private", () => {
    expect(() => prepareMetadata("제목", "", "private", "", "")).toThrow();
    expect(prepareMetadata("제목", "", "private", "no", "yes")).toEqual({
      title: "제목",
      description: "",
      privacyStatus: "private",
      madeForKids: false,
      containsSyntheticMedia: true,
    });
  });
  it("preserves a local draft when a background job refreshed its base", () => {
    const base = {
      revision: 2,
      scenes: [{ id: "s", script: "old", shotPrompt: "old", storyboards: [] }],
    };
    const local = { ...base, scenes: [{ ...base.scenes[0], script: "new" }] };
    const remote = {
      revision: 3,
      scenes: [
        { ...base.scenes[0], shotPrompt: "AI", storyboards: [{ id: "b" }] },
      ],
    };
    const merged = mergeJobProject(base as any, local as any, remote as any);
    expect(merged.revision).toBe(3);
    expect(merged.scenes[0].script).toBe("new");
    expect(merged.scenes[0].shotPrompt).toBe("AI");
    expect(merged.scenes[0].storyboards).toEqual([{ id: "b" }]);
  });
});
