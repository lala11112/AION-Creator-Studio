import { describe, expect, it } from "vitest";
import type { ManualIndex } from "./manualRules";
import { chapterAt, isLast, pageLabel, pageUrl, parseIndex, startPage, turn } from "./manualRules";

const raw = () => ({
  pdf: "guide.pdf",
  pages: Array.from({ length: 30 }, (_, i) => ({ file: `p${String(i + 1).padStart(2, "0")}.jpg`, title: `쪽 ${i + 1}` })),
  chapters: [
    { key: "series", label: "홈", page: 4 }, { key: "topic", label: "1 주제", page: 6 },
    { key: "outline", label: "2 줄거리", page: 8 }, { key: "board", label: "3 제작", page: 13 },
    { key: "voice", label: "4 목소리", page: 18 }, { key: "final", label: "5 완성", page: 26 },
    { key: "help", label: "막혔을 때", page: 29 },
  ],
});
const ix = parseIndex(raw()) as ManualIndex;

describe("manual rules", () => {
  it("parseIndex keeps a good index as it is", () => {
    expect(ix).toEqual(raw());
  });
  it("parseIndex refuses a wrong shape", () => {
    expect(parseIndex(null)).toBeNull();
    expect(parseIndex({})).toBeNull();
    expect(parseIndex({ ...raw(), pages: [] })).toBeNull();
    const bad = (change: (r: ReturnType<typeof raw>) => void) => {
      const r = raw();
      change(r);
      return parseIndex(r);
    };
    expect(bad((r) => { r.pages[3].file = "../x.jpg"; })).toBeNull();
    expect(bad((r) => { r.pages[3].file = "a/b.jpg"; })).toBeNull();
    expect(bad((r) => { r.chapters[0].page = 0; })).toBeNull();
    expect(bad((r) => { r.chapters[6].page = 31; })).toBeNull();
    expect(bad((r) => { (r.pages[0] as { title: unknown }).title = 3; })).toBeNull();
  });
  it("startPage opens the chapter of the step", () => {
    expect(startPage(ix, "topic")).toBe(6);
    expect(startPage(ix, "outline")).toBe(8);
    expect(startPage(ix, "recipe")).toBe(8);
    expect(startPage(ix, "script")).toBe(8);
    expect(startPage(ix, "lines")).toBe(8);
    expect(startPage(ix, "board")).toBe(13);
    expect(startPage(ix, "voice")).toBe(18);
    expect(startPage(ix, "final")).toBe(26);
    expect(startPage(ix, "series")).toBe(4);
    expect(startPage({ ...ix, chapters: [] }, "board")).toBe(1);
  });
  it("starts opens a step on its own page, the rest still on their chapter", () => {
    const own = parseIndex({ ...raw(), starts: { lines: 10, script: 10 } }) as ManualIndex;
    expect(own.starts).toEqual({ lines: 10, script: 10 });
    expect(startPage(own, "lines")).toBe(10);
    expect(startPage(own, "script")).toBe(10);
    expect(startPage(own, "outline")).toBe(8);
    expect(startPage(own, "board")).toBe(13);
    expect(startPage(own, "toString" as never)).toBe(1);
  });
  it("parseIndex refuses bad starts", () => {
    expect(parseIndex({ ...raw(), starts: { lines: 0 } })).toBeNull();
    expect(parseIndex({ ...raw(), starts: { lines: 31 } })).toBeNull();
    expect(parseIndex({ ...raw(), starts: { lines: "10" } })).toBeNull();
    expect(parseIndex({ ...raw(), starts: [10] })).toBeNull();
    expect(parseIndex({ ...raw(), starts: null })).toBeNull();
  });
  it("chapterAt names the chapter a page is in", () => {
    expect(chapterAt(ix, 1)).toBe("");
    expect(chapterAt(ix, 4)).toBe("series");
    expect(chapterAt(ix, 5)).toBe("series");
    expect(chapterAt(ix, 12)).toBe("outline");
    expect(chapterAt(ix, 30)).toBe("help");
  });
  it("turn stays inside the pages", () => {
    expect(turn(ix, 1, -1)).toBe(1);
    expect(turn(ix, 30, 1)).toBe(30);
    expect(turn(ix, 4, 1)).toBe(5);
    expect(turn(ix, 4, -1)).toBe(3);
  });
  it("label, last page and picture address", () => {
    expect(pageLabel(ix, 4)).toBe("4 / 30");
    expect(isLast(ix, 30)).toBe(true);
    expect(isLast(ix, 29)).toBe(false);
    expect(pageUrl(ix, 4)).toBe("/guide/p04.jpg");
  });
});
