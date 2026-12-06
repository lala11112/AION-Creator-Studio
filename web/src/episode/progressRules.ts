import { draftWaitTitle } from "./aiRules";
import type { GameKind } from "./seriesRules";

/** Usual duration of each AI wait (measured 2026-11-02 where noted), shown so a long wait never looks frozen. */
export const EXPECTED: Record<string, { seconds: number; label: string; title: string }> = {
  "topic-suggest": { seconds: 40, label: "30초~1분", title: "주제 카드를 만드는 중이에요" }, // measured 34 s at medium
  "recipe-suggest": { seconds: 25, label: "30초 안팎", title: "이번 편 레시피를 고르는 중이에요" },
  // The time of a short draft (3 scenes) is not measured yet; the numbers are those of the 7-scene drafts.
  "episode-draft": { seconds: 180, label: "2~4분", title: "줄거리를 쓰고 있어요" },
  "voice-tts": { seconds: 15, label: "줄마다 10초 안팎", title: "목소리를 만드는 중이에요" },
  "voice-tts-fetch": { seconds: 10, label: "10초 안팎", title: "TTS 결과를 가져오는 중이에요" },
  "footage-capture": { seconds: 30, label: "컷마다 20초 안팎", title: "유니티에서 촬영하는 중이에요" },
  "materials-match": { seconds: 8, label: "몇 초", title: "자료 폴더에서 번호가 맞는 파일을 붙이는 중이에요" },
  "episode-render": { seconds: 60, label: "1분 안팎", title: "MP4를 만드는 중이에요" },
  "production-start": { seconds: 240, label: "장면마다 3~5분", title: "AI가 게임을 고치는 중이에요" }, // measured 170–226 s
  "production-reshoot": { seconds: 30, label: "20초 안팎", title: "장면 영상을 다시 찍는 중이에요" }, // one clip, as footage-capture
};
const FALLBACK = { seconds: 60, label: "1분 안팎", title: "AI가 작업하는 중이에요" };
// The AI that writes the outline (settings › 🤖 AI), set when a draft wait starts; "" keeps the title above.
let draftAi = "";
export const setDraftAi = (name: string) => {
  draftAi = name;
};
// kind: the series' game kind, where the caller knows it; a Python game is made, not fixed.
export const expectedFor = (action: string, kind: GameKind = "") =>
  action === "episode-draft" && draftAi ? { ...EXPECTED[action], title: draftWaitTitle(draftAi) }
    : action === "production-start" && kind === "python" ? { ...EXPECTED[action], title: "AI가 게임을 만드는 중이에요" }
      : EXPECTED[action] ?? FALLBACK;

/** The progress block's bold line, unless the screen's hero already says the same sentence above it. */
export const progressTitleShown = (title: string, heroTitle?: string) => title !== heroTitle;

/** The bar never claims to be done: it follows the engine when that is ahead, else elapsed time against the usual
 *  duration (85% at the usual time, then slowly toward 97%). */
export function shownFraction(reported: number, elapsed: number, expected: number) {
  const timed = elapsed <= expected ? 0.85 * (elapsed / expected) : 0.85 + 0.12 * (1 - Math.exp(-(elapsed - expected) / expected));
  return Math.min(0.97, Math.max(reported || 0, timed));
}

export function formatElapsed(seconds: number) {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function timeHint(elapsed: number, expected: number, label: string) {
  return elapsed <= expected * 1.5 ? `보통 ${label} 걸려요` : "평소보다 오래 걸리지만 아직 진행 중이에요. 그대로 기다려 주세요";
}

// Older engine messages (studio/ai.py) are English; the episode screens speak Korean.
const KOREAN: Record<string, string> = {
  "Starting Codex": "AI를 준비하는 중이에요",
  "Codex is working": "AI에게 요청을 보냈어요",
  "Codex completed a generation step": "AI가 한 단계를 마쳤어요",
};
export const koreanMessage = (message: string) => KOREAN[message] ?? message;
