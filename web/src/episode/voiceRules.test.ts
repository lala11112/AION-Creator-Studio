import { describe, expect, it } from "vitest";
import type { EpisodeProject, VoiceLine } from "./episodeTypes";
import { allLines } from "./lineRules";
import {
  asksVoiceNames, cueLine, firstUnrecorded, formatUsd, isVoiced, myQueue, offerPcVoice, PC_VOICE, payArmed, recordButton, ttsAction, ttsSummary, unrecorded,
  voiceChip, voiceStage,
} from "./voiceRules";

const ME = "하이작";
const TAKE: VoiceLine["voice"] = { source: "record", assetId: "x", duration: 1 };
const TTS: VoiceLine["voice"] = { source: "tts", assetId: "y", duration: 2 };
const said = (key: string, sceneId: string, index: number, speaker: string, voice: VoiceLine["voice"] = null): VoiceLine =>
  ({ key, sceneId, index, speaker, text: key, mine: speaker === ME, voice });
const scene = (id: string) => ({ id, title: id, script: "", duration: 6 });
const project: EpisodeProject = { id: "p", title: "편", revision: 1, scenes: [scene("s1"), scene("s2")] };
const lines = (...voice: VoiceLine[]) => allLines(project, voice);

describe("voiceRules", () => {
  // s1: me (take), Claude (waiting for a paid TTS), me, me   s2: me, Claude (TTS)
  const all = lines(
    said("e", "s2", 0, ME), said("f", "s2", 1, "Claude", TTS),
    said("a", "s1", 0, ME, TAKE), said("b", "s1", 1, "Claude", { source: "tts_pending" }), said("c", "s1", 2, ME), said("d", "s1", 3, ME),
  );
  const queue = myQueue(all);

  it("counts a line as voiced only once its audio exists", () => {
    expect(isVoiced(all[0])).toBe(true);
    expect(isVoiced(all[1])).toBe(false);       // paid, still on its way
    expect(isVoiced(all[2])).toBe(false);
  });

  it("walks my lines only, in scene order", () => {
    expect(queue.map((l) => l.key)).toEqual(["a", "c", "d", "e"]);
  });

  it("opens on my first line without a take", () => {
    expect(firstUnrecorded(queue)).toBe(1);
    expect(firstUnrecorded(myQueue(lines(said("a", "s1", 0, ME))))).toBe(0);
    expect(unrecorded(queue)).toBe(3);
  });

  it("opens past my last line when every line of mine has a take", () => {
    const done = myQueue(lines(said("a", "s1", 0, ME, TAKE), said("b", "s1", 1, "Claude"), said("c", "s2", 0, ME, { source: "file", assetId: "z", duration: 3 })));
    expect(firstUnrecorded(done)).toBe(2);
    expect(unrecorded(done)).toBe(0);
    expect(firstUnrecorded([])).toBe(0);
  });

  it("shows one line of mine until I am past the last one", () => {
    expect(voiceStage(all, 0)).toBe("mine");
    expect(voiceStage(all, 3)).toBe("mine");
  });

  it("turns to the other voices after my last line while one of them has no audio", () => {
    expect(voiceStage(all, 4)).toBe("others");                                 // the paid one has not arrived
    expect(voiceStage(lines(said("a", "s1", 0, ME), said("b", "s1", 1, "Claude")), 1)).toBe("others");   // my take skipped
    expect(voiceStage(lines(said("b", "s1", 0, "Claude", { source: "tts_failed" })), 0)).toBe("others");
  });

  it("is done when the other voices are made or there are none", () => {
    expect(voiceStage(lines(said("a", "s1", 0, ME, TAKE), said("b", "s1", 1, "Claude", TTS)), 1)).toBe("done");
    expect(voiceStage(lines(said("a", "s1", 0, ME)), 1)).toBe("done");          // nobody else speaks
    expect(voiceStage([], 0)).toBe("done");
  });

  it("keeps the TTS card while a line of mine has no audio, once I asked for TTS instead of recording", () => {
    const solo = lines(said("a", "s1", 0, ME), said("b", "s1", 1, "Claude", TTS));
    expect(voiceStage(solo, 1)).toBe("done");                                   // not asked: my line waits for a take
    expect(voiceStage(solo, 1, true)).toBe("others");
    expect(voiceStage(solo, 0, true)).toBe("mine");                             // my cards stay reachable
    expect(voiceStage(lines(said("a", "s1", 0, ME, TTS), said("b", "s1", 1, "Claude", TTS)), 1, true)).toBe("done");
  });

  it("labels a line by where its voice came from, not by who says it", () => {
    const line = (speaker: string, voice: VoiceLine["voice"] = null) => lines(said("a", "s1", 0, speaker, voice))[0];
    expect(voiceChip(line(ME, TAKE))).toBe("녹음됨");
    expect(voiceChip(line(ME, TTS))).toBe("TTS 완료");                            // my line made by TTS
    expect(voiceChip(line(ME, { source: "file", assetId: "z", duration: 3 }))).toBe("파일 연결됨");
    expect(voiceChip(line("Claude", TTS))).toBe("TTS 완료");
    expect(voiceChip(line("Claude", { source: "tts_pending" }))).toBe("결과 기다림");
    expect(voiceChip(line("Claude", { source: "tts_submitting" }))).toBe("접수 확인 필요");
    expect(voiceChip(line("Claude", { source: "tts_failed" }))).toBe("TTS 실패");
    expect(voiceChip(line("Claude"))).toBe("TTS 전");
    expect(voiceChip(line(ME))).toBe("녹음 전");
    expect(voiceChip(line(ME), true)).toBe("TTS 전");                             // asked for TTS instead of recording
  });

  it("shows the line before mine only when someone else says it, in the same scene", () => {
    const by = (key: string) => all.find((l) => l.key === key)!;
    expect(cueLine(all, by("a"))).toBeNull();           // the first line of the scene
    expect(cueLine(all, by("c"))?.key).toBe("b");       // Claude spoke just before
    expect(cueLine(all, by("d"))).toBeNull();           // my own line is above
    expect(cueLine(all, by("e"))).toBeNull();           // a new scene
  });

  it("gives my line one dark button: record, stop, then on to the next line", () => {
    const fresh = all[2];
    const taken = all[0];
    expect(recordButton(fresh, false, false)).toEqual({ act: "record", label: "● 녹음" });
    expect(recordButton(fresh, true, false)).toEqual({ act: "stop", label: "■ 정지" });
    expect(recordButton(taken, false, false)).toEqual({ act: "next", label: "다음 줄" });
    expect(recordButton(taken, true, false)).toEqual({ act: "stop", label: "■ 정지" });      // recording again
    expect(recordButton(taken, false, true)).toEqual({ act: "next", label: "다 했어요" });
  });

  it("sums the other voices up in one line", () => {
    expect(ttsSummary({ keys: ["b", "f", "g"], usd: 0.04 })).toBe("3줄 · 약 $0.040");
  });

  it("shows no amount for the free PC voice", () => {
    expect(ttsSummary({ keys: ["b", "f"], usd: 0, local: true })).toBe("2줄");
    expect(ttsSummary({ keys: ["b", "f"], usd: 0, local: false })).toBe("2줄 · 약 $0.000");
  });

  it("makes the PC voice with one free button, off while this PC has no Korean voice", () => {
    expect(ttsAction({ local: true, localReady: true, localProblem: "" }))
      .toEqual({ label: "PC 목소리로 만들기", note: "무료예요. 이 PC의 목소리로 읽어요.", disabled: false });
    const problem = "이 PC에 한국어 목소리가 없어요. Windows 설정의 음성에서 한국어를 더해 주세요.";
    expect(ttsAction({ local: true, localReady: false, localProblem: problem }))
      .toEqual({ label: "PC 목소리로 만들기", note: problem, disabled: true });
  });

  it("offers the free PC voice on every resting paid card (F12)", () => {
    const paid = { local: false, falConnected: true, missingVoices: [] as string[], pending: 0, uncertain: 0, failed: 0 };
    const rest = { busy: false, confirming: false };
    const missing = { ...paid, missingVoices: ["Claude", "하이작"] };
    const noFal = { ...paid, falConnected: false };
    const failed = { ...paid, failed: 2 };
    expect(offerPcVoice(paid, rest)).toBe(true);                                        // quote ready
    expect(offerPcVoice(missing, rest)).toBe(true);                                     // voice names missing
    expect(offerPcVoice(noFal, rest)).toBe(true);                                       // fal not connected
    expect(offerPcVoice(failed, rest)).toBe(true);                                      // after a paid failure
    expect(offerPcVoice({ ...paid, local: undefined }, rest)).toBe(true);                // a quote from before the PC voice
    expect(offerPcVoice(paid, { ...rest, busy: true })).toBe(false);                     // a job is running
    expect(offerPcVoice({ ...paid, local: true }, rest)).toBe(false);                    // the PC voice is chosen already
    expect(offerPcVoice(paid, { ...rest, confirming: true })).toBe(false);               // the pay button is armed
    expect(offerPcVoice({ ...paid, pending: 1 }, rest)).toBe(false);                     // paid results still owed
    expect(offerPcVoice({ ...paid, uncertain: 1 }, rest)).toBe(false);
    expect(PC_VOICE).toBe("pc-voice");
  });

  it("asks for voice names only for a paid model", () => {
    expect(asksVoiceNames(PC_VOICE)).toBe(false);
    expect(asksVoiceNames("fal-ai/minimax/speech-2.8-hd")).toBe(true);
    expect(asksVoiceNames("elevenlabs/tts/eleven-v4")).toBe(true);
  });

  it("does not take the second click of a double click as the go-ahead to pay", () => {
    expect(payArmed(null, 5000)).toBe(false);            // the price was never asked for
    expect(payArmed(5000, 5200)).toBe(false);            // the same double click
    expect(payArmed(5000, 5700)).toBe(true);
  });

  it("shows dollars to a tenth of a cent", () => {
    expect(formatUsd(0.012)).toBe("$0.012");
    expect(formatUsd(0.1)).toBe("$0.100");
  });
});
