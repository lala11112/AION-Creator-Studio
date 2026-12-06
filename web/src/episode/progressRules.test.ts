import { describe, expect, it } from "vitest";
import { EXPECTED, expectedFor, formatElapsed, koreanMessage, setDraftAi, shownFraction, timeHint } from "./progressRules";

describe("progressRules", () => {
  it("moves with time, follows the engine when it is ahead, and never claims to be done", () => {
    expect(shownFraction(0, 0, 40)).toBe(0);
    expect(shownFraction(0, 20, 40)).toBeCloseTo(0.425, 3);
    expect(shownFraction(0.7, 10, 40)).toBe(0.7);
    expect(shownFraction(0, 400, 40)).toBeLessThan(0.97 + 1e-9);
    expect(shownFraction(1, 5, 40)).toBe(0.97);
    expect(shownFraction(0, 41, 40)).toBeGreaterThan(shownFraction(0, 40, 40));
  });

  it("shows elapsed time as m:ss", () => {
    expect(formatElapsed(7)).toBe("0:07");
    expect(formatElapsed(125)).toBe("2:05");
  });

  it("tells the usual time, then that it is still working when it runs long", () => {
    expect(timeHint(10, 40, "30초~1분")).toBe("보통 30초~1분 걸려요");
    expect(timeHint(100, 40, "30초~1분")).toContain("아직 진행 중");
  });

  it("knows every AI wait and speaks Korean", () => {
    for (const action of ["topic-suggest", "recipe-suggest", "episode-draft", "voice-tts", "footage-capture", "episode-render", "production-start", "production-reshoot"]) {
      expect(EXPECTED[action].seconds).toBeGreaterThan(0);
    }
    expect(koreanMessage("Codex is working")).toBe("AI에게 요청을 보냈어요");
    expect(koreanMessage("AI가 답을 쓰고 있어요 · 300자")).toBe("AI가 답을 쓰고 있어요 · 300자");
  });

  it("names the AI that writes the outline, and keeps the old title when none is known", () => {
    setDraftAi("Gemini");
    expect(expectedFor("episode-draft").title).toBe("Gemini가 줄거리를 쓰는 중…");
    expect(expectedFor("episode-draft").seconds).toBe(EXPECTED["episode-draft"].seconds);
    expect(expectedFor("topic-suggest").title).toBe(EXPECTED["topic-suggest"].title);
    setDraftAi("");
    expect(expectedFor("episode-draft").title).toBe("줄거리를 쓰고 있어요");
  });
});
