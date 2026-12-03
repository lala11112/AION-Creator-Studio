import { describe, expect, it } from "vitest";
import type { EpisodeProject, VoiceLine } from "./episodeTypes";
import {
  acceptedClip, allLines, canRemove, endAction, inverse, keyAction, nextSpeaker, oneAtATime, previousInScene, speakerLabel, speakersOf,
  textProblem, voiceWarning, type ScriptLine,
} from "./lineRules";

const ME = "하이작";
const voiced = (key: string, sceneId: string, index: number, speaker: string, text: string, voice: VoiceLine["voice"] = null): VoiceLine =>
  ({ key, sceneId, index, speaker, text, mine: speaker === ME, voice });
const scene = (id: string) => ({ id, title: id, script: "", duration: 6 });
const project = (extra: Partial<EpisodeProject> = {}): EpisodeProject =>
  ({ id: "p", title: "편", revision: 1, scenes: [scene("s1"), scene("s2")], ...extra });
const VOICE = [
  voiced("k1", "s1", 0, ME, "첫 줄"), voiced("k2", "s1", 1, "Claude", "둘째 줄"), voiced("k3", "s2", 0, ME, "셋째 줄"),
];
const lines = allLines(project(), VOICE);
const key = (k: string, more: Partial<{ isComposing: boolean; repeat: boolean }> = {}) => ({ key: k, isComposing: false, repeat: false, ...more });

describe("lineRules", () => {
  it("lists every speaker's lines in scene order", () => {
    expect(lines.map((l) => [l.key, l.sceneIndex, l.mine])).toEqual([["k1", 0, true], ["k2", 0, false], ["k3", 1, true]]);
    const shuffled = [VOICE[2], voiced("gone", "old-scene", 0, ME, "없는 장면"), VOICE[1], VOICE[0]];
    expect(allLines(project(), shuffled).map((l) => l.key)).toEqual(["k1", "k2", "k3"]);
  });

  it("shows only the line right above in the same scene", () => {
    expect(previousInScene(lines, 0)).toBeNull();
    expect(previousInScene(lines, 1)?.key).toBe("k1");
    expect(previousInScene(lines, 2)).toBeNull();      // the first line of scene 2
    expect(previousInScene(lines, 9)).toBeNull();
  });

  it("turns Enter and the arrows into moves while reading", () => {
    expect(keyAction("view", key("Enter"))).toBe("next");
    expect(keyAction("view", key("ArrowRight"))).toBe("next");
    expect(keyAction("view", key("ArrowLeft"))).toBe("prev");
    expect(keyAction("view", key("a"))).toBeNull();
    expect(keyAction("view", key("Enter", { repeat: true }))).toBeNull();        // a held key must not race through
    expect(keyAction("view", key("Enter", { isComposing: true }))).toBeNull();
  });

  it("saves on Enter while editing, but never in the middle of a Korean syllable", () => {
    expect(keyAction("edit", key("Enter"))).toBe("save");
    expect(keyAction("edit", key("Enter", { isComposing: true }))).toBeNull();
    expect(keyAction("edit", key("Enter", { repeat: true }))).toBeNull();        // one press, one save
    expect(keyAction("edit", key("Escape"))).toBe("cancel");
    expect(keyAction("edit", key("ArrowRight"))).toBeNull();                     // the arrows move the caret
    expect(keyAction("edit", key("ArrowLeft"))).toBeNull();
  });

  it("sends one edit at a time: a second press before the answer sends nothing", async () => {
    const flight = { current: false };
    const waiting: ((ok: boolean) => void)[] = [];
    const run = () => new Promise<boolean>((done) => { waiting.push(done); });
    const first = oneAtATime(flight, run, false);
    expect(await oneAtATime(flight, run, false)).toBe(false);
    expect(waiting.length).toBe(1);
    waiting[0](true);
    expect(await first).toBe(true);
    const next = oneAtATime(flight, run, false);            // once the answer is in, the next edit goes out
    expect(waiting.length).toBe(2);
    waiting[1](true);
    expect(await next).toBe(true);
  });

  it("lets the next edit out after one that failed", async () => {
    const flight = { current: false };
    await expect(oneAtATime(flight, () => Promise.reject(new Error("꺼짐")), false)).rejects.toThrow("꺼짐");
    expect(await oneAtATime(flight, () => Promise.resolve(true), false)).toBe(true);
  });

  it("does nothing for Enter on the end card", () => {
    expect(keyAction("end", key("Enter"))).toBeNull();
    expect(keyAction("end", key("ArrowRight"))).toBeNull();
    expect(keyAction("end", key("ArrowLeft"))).toBe("prev");
  });

  it("undoes with the opposite edit", () => {
    expect(inverse({ op: "change", key: "k1", text: "새 글" }, lines, "k1-new")).toEqual({ op: "change", key: "k1-new", text: "첫 줄" });
    expect(inverse({ op: "remove", key: "k2" }, lines, null))
      .toEqual({ op: "insert", sceneId: "s1", after: "k1", speaker: "Claude", text: "둘째 줄" });
    expect(inverse({ op: "remove", key: "k3" }, lines, null))                   // a scene's first line goes back to the top
      .toEqual({ op: "insert", sceneId: "s2", after: null, speaker: ME, text: "셋째 줄" });
    expect(inverse({ op: "insert", sceneId: "s1", after: "k1", speaker: ME, text: "새 줄" }, lines, "k-new")).toEqual({ op: "remove", key: "k-new" });
  });

  it("ends with the outline's own button until the episode is confirmed", () => {
    expect(endAction(false, true)).toEqual({ label: "이대로 만들기", hint: "누르면 AI가 게임을 고치기 시작해요", go: "build" });
    expect(endAction(false, false)).toEqual({ label: "이대로 정하기", go: "build" });
    expect(endAction(true, true)).toEqual({ label: "줄거리로", go: "outline" });
  });

  it("turns the speaker button from me through the people of this episode", () => {
    expect(speakersOf(lines, ME)).toEqual([ME, "Claude"]);
    expect(speakersOf([lines[1]], ME)).toEqual([ME, "Claude"]);                  // I can speak even if no line is mine yet
    expect(nextSpeaker([ME, "Claude"], ME)).toBe("Claude");
    expect(nextSpeaker([ME, "Claude"], "Claude")).toBe(ME);
    expect(nextSpeaker([ME], ME)).toBe(ME);
    expect(nextSpeaker([ME, "Claude"], "누구")).toBe(ME);
    expect([speakerLabel(ME, ME), speakerLabel("Claude", ME)]).toEqual(["나", "Claude"]);
  });

  it("says what is wrong with a line's text", () => {
    expect(textProblem("")).toContain("이 줄 빼기");
    expect(textProblem("   ")).toContain("이 줄 빼기");
    expect(textProblem("가".repeat(200))).toBeNull();
    expect(textProblem("가".repeat(201))).toContain("200자");
    expect(textProblem("가".repeat(300), 300)).toBeNull();                       // an older, longer line keeps its length
    expect(textProblem("한 줄\n두 줄")).not.toBeNull();
    expect(textProblem("[Claude]")).not.toBeNull();
    expect(textProblem("[Claude] 라고 말했어요")).toBeNull();
  });

  it("warns before saving over a line that already has a voice", () => {
    const withVoice = (voice: VoiceLine["voice"]): ScriptLine => ({ ...lines[0], voice });
    expect(voiceWarning(withVoice({ source: "record", assetId: "a" }))).toBe("저장하면 이 줄은 다시 녹음해야 해요");
    expect(voiceWarning(withVoice({ source: "file", assetId: "a" }))).toBe("저장하면 이 줄은 다시 녹음해야 해요");
    const paid = "저장하면 이 줄 목소리를 다시 만들어야 해요. 새로 결제돼요";
    expect(voiceWarning(withVoice({ source: "tts", assetId: "a" }))).toBe(paid);
    expect(voiceWarning(withVoice({ source: "tts_pending" }))).toBe(paid);       // paid for, result on its way
    expect(voiceWarning(withVoice({ source: "tts_submitting" }))).toBe(paid);
    expect(voiceWarning(withVoice({ source: "tts_failed" }))).toBeNull();
    expect(voiceWarning(withVoice(null))).toBeNull();
  });

  it("shows a scene's clip only after it was accepted", () => {
    const built = (status: string, previewAssetId: string | null = "clip-1") =>
      project({ production: { scenes: { s1: { status, previewAssetId } as never } } });
    expect(acceptedClip(built("done"), "s1")).toBe("clip-1");
    expect(acceptedClip(built("preview"), "s1")).toBeNull();                    // still waiting for my answer
    expect(acceptedClip(built("done", null), "s1")).toBeNull();
    expect(acceptedClip(built("done"), "s2")).toBeNull();
    expect(acceptedClip(project(), "s1")).toBeNull();
  });

  it("keeps the last line of a scene", () => {
    expect(canRemove(lines, lines[0])).toBe(true);
    expect(canRemove(lines, lines[2])).toBe(false);
  });
});
