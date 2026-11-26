import { describe, expect, it } from "vitest";
import { countLines, speakerLines } from "./scriptRules";

describe("speakerLines", () => {
  it("assigns lines to the last [speaker] above them", () => {
    expect(speakerLines("[하이작]\n가\n나\n[Codex]\n다")).toEqual([
      { speaker: "하이작", text: "가" },
      { speaker: "하이작", text: "나" },
      { speaker: "Codex", text: "다" },
    ]);
  });
  it("ignores blank lines and text before the first speaker", () => {
    expect(speakerLines("머리말\n\n[하이작]\n\n  가  \n")).toEqual([{ speaker: "하이작", text: "가" }]);
    expect(speakerLines("")).toEqual([]);
  });
  it("counts one speaker's lines like the engine does", () => {
    const script = "[하이작]\n가\n나\n\n[Codex]\n다\n[하이작]\n라";
    expect(countLines(script, "하이작")).toBe(3);
    expect(countLines(script, "Codex")).toBe(1);
    expect(countLines(script, "없음")).toBe(0);
  });
});
