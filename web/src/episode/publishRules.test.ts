import { describe, expect, it } from "vitest";
import {
  bgmOptions, chapterText, descriptionText, fileSize, finishErrors, finishLine, finishPromise, finishStale, finishSwitches, shortsTooLong,
} from "./publishRules";

describe("the YouTube finish", () => {
  it("is on until a switch is exactly false, and the three under it need the first", () => {
    expect(finishSwitches({})).toEqual({ on: true, bgm: true, hook: true, shorts: true });
    expect(finishSwitches({ videoBgm: false })).toEqual({ on: true, bgm: false, hook: true, shorts: true });
    expect(finishSwitches({ videoFinish: false, videoBgm: true })).toEqual({ on: false, bgm: false, hook: false, shorts: false });
  });

  it("promises before making only what is switched on", () => {
    expect(finishPromise({})).toBe("🎵 배경 음악과 눈길 끄는 첫 화면을 넣고, 쇼츠와 썸네일도 같이 만들어요.");
    expect(finishPromise({ videoHook: false, videoShorts: false })).toBe("🎵 배경 음악을 넣고, 썸네일도 같이 만들어요.");
    expect(finishPromise({ videoBgm: false, videoHook: false })).toBe("🖼 쇼츠와 썸네일도 같이 만들어요.");
    expect(finishPromise({ videoFinish: false })).toBe("");
  });

  it("says what the latest video got", () => {
    expect(finishLine(undefined)).toBe("");
    expect(finishLine({ bgm: { id: "proud", name: "뿌듯한" }, hook: "점프가 한 번뿐?", loudness: { target: -14, measured: -25, gain: 11 } }))
      .toBe("🎵 배경 음악 ‘뿌듯한’ · 🎬 결과를 먼저 보여 줘요 · 🔊 유튜브 소리 크기에 맞췄어요");
    expect(finishLine({ bgm: null, hook: null, loudness: { target: -14, measured: null, gain: null } })).toBe("");
    // A long video's music changes on the way: the tracks are named in the order heard.
    const arc = [{ id: "proud", name: "뿌듯한" }, { id: "tense", name: "긴장되는" }, { id: "proud", name: "뿌듯한" }];
    expect(finishLine({ bgm: { id: "proud", name: "뿌듯한", arc }, hook: null })).toBe("🎵 배경 음악 ‘뿌듯한 → 긴장되는 → 뿌듯한’");
    expect(finishErrors({ bgm: null, hook: null, errors: [{ message: "쇼츠용 세로 영상은 만들지 못했어요.", code: "shorts_failed" }] }))
      .toEqual(["쇼츠용 세로 영상은 만들지 못했어요."]);
    expect(finishErrors(null)).toEqual([]);
  });

  it("lists the music choices with what 'auto' would pick", () => {
    const tracks = [{ id: "bright", name: "신나는", use: "가볍게 달릴 때" }, { id: "proud", name: "뿌듯한", use: "해냈을 때" }];
    expect(bgmOptions({ choice: "auto", auto: "proud", tracks, on: true })).toEqual([
      { value: "auto", label: "알아서 고르기 (뿌듯한)" },
      { value: "bright", label: "신나는 · 가볍게 달릴 때" },
      { value: "proud", label: "뿌듯한 · 해냈을 때" },
      { value: "off", label: "넣지 않기" },
    ]);
    expect(bgmOptions({ choice: "auto", auto: null, tracks: [], on: true })[0].label).toBe("알아서 고르기");
  });

  it("writes the description with its tags as hashtags", () => {
    expect(descriptionText({ description: "2단 점프를 넣었어요.", tags: ["게임개발", "AI 코딩"] })).toBe("2단 점프를 넣었어요.\n\n#게임개발 #AI코딩");
    expect(descriptionText({ description: "", tags: [] })).toBe("");
  });

  it("puts the latest video's chapters between the sentences and the tags", () => {
    const chapters = [{ at: 0, title: "미리 보기" }, { at: 12, title: "모델" }, { at: 125, title: "보스" }];
    expect(chapterText(chapters)).toBe("0:00 미리 보기\n0:12 모델\n2:05 보스");
    expect(chapterText(undefined)).toBe("");
    expect(descriptionText({ description: "검을 휘둘러요.", tags: ["게임 개발"] }, chapters))
      .toBe("검을 휘둘러요.\n\n0:00 미리 보기\n0:12 모델\n2:05 보스\n\n#게임개발");
    expect(descriptionText({ description: "검을 휘둘러요.", tags: [] }, null)).toBe("검을 휘둘러요.");
  });

  it("says which of the long video's cards went in", () => {
    const base = { bgm: null, hook: null };
    expect(finishLine({ ...base, long: { chapters: 7, models: 9, closing: true } })).toBe("📑 장면 표지 7장 · 🧊 3D 모델 9개 소개");
    expect(finishLine({ ...base, long: { chapters: 0, models: 0, closing: true } })).toBe("");
    expect(finishLine({ ...base, long: { chapters: 7, models: 0, closing: true, tease: 4 } })).toBe("⚡ 예고 컷 4개 · 📑 장면 표지 7장");
  });

  it("knows when the video is older than the words", () => {
    expect(finishStale("2026-12-07T10:00:05Z", "2026-12-07T10:00:00Z")).toBe(true);
    expect(finishStale("2026-12-07T09:00:00Z", "2026-12-07T10:00:00Z")).toBe(false);
    expect(finishStale(null, "2026-12-07T10:00:00Z")).toBe(false);
    expect(finishStale("2026-12-07T10:00:05Z", undefined)).toBe(false);
  });

  it("warns about a vertical video YouTube would not take as a Short", () => {
    expect(shortsTooLong(180)).toBe(false);
    expect(shortsTooLong(180.5)).toBe(true);
    expect(shortsTooLong(undefined)).toBe(false);
  });

  it("writes file sizes", () => {
    expect(fileSize(87312)).toBe("85KB");
    expect(fileSize(1613358)).toBe("1.5MB");
    expect(fileSize(10)).toBe("1KB");
  });
});
