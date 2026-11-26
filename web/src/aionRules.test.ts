import { describe, it, expect } from "vitest";
import {
  draftMismatch,
  estimateAnalysis,
  isPristineScene,
  newProjectTitle,
  packedChunkCount,
  projectDateLabel,
  renderBlockers,
  settingsSummary,
} from "./aionRules";
import { newScene } from "./state";
import type { Scene } from "./types";

const filmed = (scene: Scene): Scene => ({ ...scene, videoAssetId: "v1" });

describe("new project naming", () => {
  it("uses the date and adds a counter only when the name is taken", () => {
    const now = new Date(2026, 9, 26);
    expect(newProjectTitle([], now)).toBe("나의 새 영상 · 10월 26일");
    expect(newProjectTitle(["나의 새 영상 · 10월 26일"], now)).toBe(
      "나의 새 영상 · 10월 26일 2",
    );
    expect(
      newProjectTitle(
        ["나의 새 영상 · 10월 26일", "나의 새 영상 · 10월 26일 2"],
        now,
      ),
    ).toBe("나의 새 영상 · 10월 26일 3");
  });
  it("shows a Korean month and day for the project list", () => {
    expect(projectDateLabel(new Date(2026, 9, 5, 12).toISOString())).toBe(
      "10월 5일",
    );
    expect(projectDateLabel("not a date")).toBe("");
  });
});

describe("default scene replacement and render checks", () => {
  it("treats only the untouched default scene as replaceable", () => {
    expect(isPristineScene(newScene())).toBe(true);
    expect(isPristineScene({ ...newScene(), script: "내 대본" })).toBe(false);
    expect(isPristineScene(filmed(newScene()))).toBe(false);
    expect(isPristineScene({ ...newScene(), title: "1장면" })).toBe(false);
  });
  it("lists only included scenes that lack a clip or storyboard image", () => {
    const scenes = [
      filmed(newScene()),
      { ...newScene(), title: "빈 장면" },
      { ...newScene(), title: "제외된 장면", included: false },
      { ...newScene(), title: "콘티", imageAssetId: "img" },
    ];
    const blockers = renderBlockers(scenes);
    expect(blockers.map((b) => [b.index, b.scene.title])).toEqual([
      [1, "빈 장면"],
    ]);
  });
});

describe("packed map-call estimate", () => {
  it("counts shared chunks, not files, and matches the server packing rule", () => {
    // Same fixtures as tests/test_channel_setup.py::test_packing_rule_matches_the_web_estimate.
    expect(
      packedChunkCount([
        { relPath: "a.md", chars: 5000 },
        { relPath: "b.md", chars: 5000 },
        { relPath: "c.md", chars: 5000 },
        { relPath: "d.md", chars: 13000 },
      ]),
    ).toBe(3);
    expect(
      packedChunkCount([
        { relPath: "a.md", chars: 1 },
        { relPath: "b.md", chars: 24001 },
      ]),
    ).toBe(3);
    expect(
      packedChunkCount(
        Array.from({ length: 16 }, (_, i) => ({ relPath: `p${i}.md`, chars: 2000 })),
      ),
    ).toBe(4);
  });
  it("reports requests as map calls plus one reduce call", () => {
    const result = estimateAnalysis([
      { relPath: "a.md", chars: 1 },
      { relPath: "b.md", chars: 24001 },
    ]);
    expect(result).toMatchObject({ chars: 24002, mapCalls: 3, requests: 4, problem: null });
  });
  it("blocks over-limit selections with the explicit reason", () => {
    expect(
      estimateAnalysis([{ relPath: "big.md", chars: 150001 }]).problem,
    ).toContain("150,000자");
    // 13 files of 11,000 characters stay under the total limit but need 13 map calls.
    const thirteen = Array.from({ length: 13 }, (_, i) => ({ relPath: `p${i}.md`, chars: 11000 }));
    expect(estimateAnalysis(thirteen).problem).toContain("12회");
    expect(estimateAnalysis([]).problem).toContain("선택해");
  });
});

describe("applied style values", () => {
  it("summarizes only the explicit candidate settings in Korean", () => {
    expect(
      settingsSummary({ captionColor: "#FFFFFF", captionPosition: "bottom" }),
    ).toEqual(["자막 색 #FFFFFF", "위치 하단"]);
    expect(settingsSummary({ fontSize: 40, stroke: 0 })).toEqual([
      "글자 크기 40",
      "외곽선 0",
    ]);
    expect(settingsSummary({})).toEqual([]);
  });
});

describe("scene draft binding", () => {
  it("flags drafts whose planning document changed", () => {
    expect(draftMismatch({ documentId: "a" }, "a")).toBe(false);
    expect(draftMismatch({ documentId: "a" }, "b")).toBe(true);
    expect(draftMismatch({ documentId: "a" }, undefined)).toBe(true);
    expect(draftMismatch(undefined, "b")).toBe(false);
  });
});
