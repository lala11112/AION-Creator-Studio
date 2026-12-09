import { describe, expect, it } from "vitest";
import {
  EXPECTED, expectedFor, formatElapsed, koreanMessage, minuteRange, progressTitleShown, setDraftAi, setRenderFx, shownFraction, timeHint,
} from "./progressRules";
import { jobScene } from "./productionRules";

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
    for (const action of ["topic-suggest", "recipe-suggest", "episode-draft", "voice-tts", "footage-capture", "episode-render", "production-start", "production-reshoot", "production-resume"]) {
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

  it("gives the MP4 more time when an AI picks effects first (AI 꾸미기)", () => {
    expect(expectedFor("episode-render")).toMatchObject({ seconds: 60, label: "1분 안팎" });
    setRenderFx(true);
    expect(expectedFor("episode-render")).toMatchObject({ seconds: 120, label: "2분 안팎", title: EXPECTED["episode-render"].title });
    expect(expectedFor("topic-suggest")).toEqual(EXPECTED["topic-suggest"]);
    setRenderFx(false);
    expect(expectedFor("episode-render")).toEqual(EXPECTED["episode-render"]);
    // the engine's Korean progress line is shown as it comes
    expect(koreanMessage("AI가 효과 자리를 고르고 있어요")).toBe("AI가 효과 자리를 고르고 있어요");
  });

  it("does not repeat the hero's sentence as the progress block's bold line (F15)", () => {
    expect(progressTitleShown("Gemini가 줄거리를 쓰는 중…", "Gemini가 줄거리를 쓰는 중…")).toBe(false);
    expect(progressTitleShown("줄거리를 쓰고 있어요", "구르기")).toBe(true);
    expect(progressTitleShown("MP4를 만드는 중이에요")).toBe(true);  // other screens pass no hero title
  });

  it("says the game is being made, not fixed, in a Python series (F11)", () => {
    expect(expectedFor("production-start", "python").title).toBe("AI가 게임을 만드는 중이에요");
    expect(expectedFor("production-start", "unity").title).toBe("AI가 게임을 고치는 중이에요");
    expect(expectedFor("production-start").title).toBe("AI가 게임을 고치는 중이에요");
    expect(expectedFor("production-reshoot", "python").title).toBe(EXPECTED["production-reshoot"].title);
    // Taking up a kept attempt is not the AI at work, and its time is its own (never a scene's measured time).
    expect(expectedFor("production-resume", "unity", { typical: 900, low: 600, high: 1500 } as never))
      .toEqual({ seconds: 240, label: "3~5분", title: "AI가 만든 것을 테스트하고 찍는 중이에요" });
  });

  it("tells each game kind its own scene time, measured in the 2026-12-06 runs (review 2)", () => {
    expect(expectedFor("production-start", "unity")).toMatchObject({ seconds: 660, label: "장면마다 8~16분" });
    expect(expectedFor("production-start")).toMatchObject({ seconds: 660, label: "장면마다 8~16분" });
    expect(expectedFor("production-start", "python")).toMatchObject({ seconds: 150, label: "장면마다 2~4분", title: "AI가 게임을 만드는 중이에요" });
    expect(expectedFor("production-start", "unity").measured).toBeFalsy();
  });

  it("says this PC's own scene times once it has them", () => {
    expect(minuteRange(480, 960)).toBe("8~16분");
    expect(minuteRange(95, 110)).toBe("2분쯤");
    expect(minuteRange(10, 20)).toBe("1분쯤");
    const sceneTime = { low: 300, high: 600, typical: 420, count: 4 };
    expect(expectedFor("production-start", "unity", sceneTime)).toMatchObject({ seconds: 420, label: "장면마다 5~10분", measured: true });
    expect(expectedFor("production-start", "python", sceneTime)).toMatchObject({ seconds: 420, label: "장면마다 5~10분", measured: true, title: "AI가 게임을 만드는 중이에요" });
    expect(expectedFor("production-start", "unity", null).label).toBe("장면마다 8~16분");
    // only the scene wait changes
    expect(expectedFor("production-reshoot", "unity", sceneTime)).toEqual(EXPECTED["production-reshoot"]);
    expect(timeHint(10, 660, "장면마다 8~16분")).toBe("보통 장면마다 8~16분 걸려요");
    expect(timeHint(10, 420, "장면마다 5~10분", true)).toBe("이 PC에서는 장면마다 5~10분 걸렸어요");
    expect(timeHint(700, 420, "장면마다 5~10분", true)).toBe("평소보다 오래 걸리지만 아직 진행 중이에요. 그대로 기다려 주세요");
  });

  it("puts the progress line in plain Korean and keeps the scene head (review 3)", () => {
    expect(koreanMessage("Starting Codex")).toBe("AI를 준비하는 중이에요");
    expect(koreanMessage("Codex completed a generation step")).toBe("AI가 한 단계를 마쳤어요");
    expect(koreanMessage("Checking local media")).toBe("영상 파일을 확인해요");
    expect(koreanMessage("Processing local media")).toBe("영상을 처리하고 있어요");
    expect(koreanMessage("Mixing voice and background music; burning captions")).toBe("목소리와 배경 음악을 섞고 자막을 넣어요");
    expect(koreanMessage("Validating complete video and audio decode")).toBe("완성 영상이 잘 나오는지 확인해요");
    expect(koreanMessage("Export validated")).toBe("확인을 마쳤어요");
    expect(koreanMessage("Rendering scene 3 of 7")).toBe("장면 3/7 영상을 만들고 있어요");
    expect(koreanMessage("장면 1 · Claude 시작 (claude-opus-5-5)")).toBe("장면 1 · AI가 일을 시작했어요");
    expect(koreanMessage("장면 1 · unity: manage_script")).toBe("장면 1 · 유니티에서 작업하고 있어요");
    expect(koreanMessage("장면 2 · Read DuelArena.Dust.cs")).toBe("장면 2 · 코드를 읽고 있어요");
    expect(koreanMessage("Read")).toBe("코드를 읽고 있어요");
    expect(koreanMessage("장면 2 · Edit X.cs")).toBe("장면 2 · 코드를 고치고 있어요");
    expect(koreanMessage("장면 2 · Write X.cs")).toBe("장면 2 · 코드를 고치고 있어요");
    expect(koreanMessage("장면 2 · Glob Assets")).toBe("장면 2 · 코드를 찾아보고 있어요");
    expect(koreanMessage("장면 2 · Grep Scripts")).toBe("장면 2 · 코드를 찾아보고 있어요");
    expect(koreanMessage("장면 1 · OBS 녹화를 시작했어요")).toBe("장면 1 · OBS 녹화를 시작했어요");
    expect(koreanMessage("Let me check the combat code first.")).toBe("AI가 작업하고 있어요");
    expect(koreanMessage("장면 3 · Let me check the combat code first.")).toBe("장면 3 · AI가 작업하고 있어요");
    expect(koreanMessage("전투 코드를 먼저 볼게요.")).toBe("전투 코드를 먼저 볼게요.");
    expect(koreanMessage("")).toBe("");
    expect(koreanMessage("Reading is fun")).toBe("AI가 작업하고 있어요");
    // the board still reads the scene from the engine's own line
    expect(jobScene("장면 2 · Read X.cs")).toBe("2");
  });
});
