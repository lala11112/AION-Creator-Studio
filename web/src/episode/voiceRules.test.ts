import { describe, expect, it } from "vitest";
import type { VoiceLine } from "./episodeTypes";
import { formatUsd, isVoiced, nextToRecord, voiceProgress } from "./voiceRules";

const line = (key: string, mine: boolean, voice: VoiceLine["voice"] = null): VoiceLine => ({
  key, sceneId: "s1", index: 0, speaker: mine ? "하이작" : "Claude", text: key, mine, voice,
});

describe("voiceRules", () => {
  const lines = [
    line("a", true, { source: "record", assetId: "x", duration: 1 }),
    line("b", true),
    line("c", false, { source: "tts_pending" }),
    line("d", false, { source: "tts", assetId: "y", duration: 2 }),
    line("e", true),
  ];

  it("counts a line as voiced only once its audio exists", () => {
    expect(isVoiced(lines[0])).toBe(true);
    expect(isVoiced(lines[2])).toBe(false);
    expect(voiceProgress(lines)).toEqual({ mine: { done: 1, total: 3 }, others: { done: 1, total: 2, pending: 1 } });
  });

  it("walks to the next line of mine that still needs a take", () => {
    expect(nextToRecord(lines)?.key).toBe("b");
    expect(nextToRecord(lines, "b")?.key).toBe("e");
    expect(nextToRecord(lines, "e")?.key).toBe("b");
    expect(nextToRecord([lines[0]])).toBeNull();
  });

  it("shows dollars to a tenth of a cent", () => {
    expect(formatUsd(0.012)).toBe("$0.012");
    expect(formatUsd(0.1)).toBe("$0.100");
  });
});
