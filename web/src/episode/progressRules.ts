import { draftWaitTitle } from "./aiRules";
import type { SceneTime } from "./episodeTypes";
import type { GameKind } from "./seriesRules";

type Expected = { seconds: number; label: string; title: string; measured?: boolean };
/** Usual duration of each AI wait (measured 2026-11-02 where noted), shown so a long wait never looks frozen. */
export const EXPECTED: Record<string, Expected> = {
  "topic-suggest": { seconds: 40, label: "30초~1분", title: "주제 카드를 만드는 중이에요" }, // measured 34 s at medium
  "recipe-suggest": { seconds: 25, label: "30초 안팎", title: "이번 편 레시피를 고르는 중이에요" },
  // The time of a short draft (3 scenes) is not measured yet; the numbers are those of the 7-scene drafts.
  "episode-draft": { seconds: 180, label: "2~4분", title: "줄거리를 쓰고 있어요" },
  "needs-suggest": { seconds: 60, label: "1분 안팎", title: "장면에 필요한 재료를 찾는 중이에요" }, // not measured yet
  "cut-sketch": { seconds: 25, label: "30초 안팎", title: "화면을 그림으로 그리는 중이에요" },
  "voice-tts": { seconds: 15, label: "줄마다 10초 안팎", title: "목소리를 만드는 중이에요" },
  "voice-tts-fetch": { seconds: 10, label: "10초 안팎", title: "TTS 결과를 가져오는 중이에요" },
  "footage-capture": { seconds: 30, label: "컷마다 20초 안팎", title: "유니티에서 촬영하는 중이에요" },
  "materials-match": { seconds: 8, label: "몇 초", title: "자료 폴더에서 번호가 맞는 파일을 붙이는 중이에요" },
  "episode-render": { seconds: 60, label: "1분 안팎", title: "MP4를 만드는 중이에요" },
  "episode-publish": { seconds: 30, label: "30초 안팎", title: "제목과 첫 화면 글자를 쓰는 중이에요" },
  // A Unity scene, measured in the two real runs of 2026-12-06.
  "production-start": { seconds: 660, label: "장면마다 8~16분", title: "AI가 게임을 고치는 중이에요" },
  "production-reshoot": { seconds: 30, label: "20초 안팎", title: "장면 영상을 다시 찍는 중이에요" }, // one clip, as footage-capture
  // The tests and the clip of an attempt that was kept; no AI runs (one real run, 2026-12-09).
  "production-resume": { seconds: 240, label: "3~5분", title: "AI가 만든 것을 테스트하고 찍는 중이에요" },
};
/** A simple (Python) game's scene, measured the same night. */
const PYTHON_SCENE: Expected = { seconds: 150, label: "장면마다 2~4분", title: "AI가 게임을 만드는 중이에요" };
const FALLBACK = { seconds: 60, label: "1분 안팎", title: "AI가 작업하는 중이에요" };
// The AI that writes the outline (settings › 🤖 AI), set when a draft wait starts; "" keeps the title above.
let draftAi = "";
export const setDraftAi = (name: string) => {
  draftAi = name;
};
// An AI picks the effects first (settings › AI 꾸미기), set when a render wait starts.
const RENDER_FX: Expected = { ...EXPECTED["episode-render"], seconds: 120, label: "2분 안팎" };
let renderFx = false;
export const setRenderFx = (on: boolean) => {
  renderFx = on;
};
// The vertical video for Shorts is made after the first one (settings › 영상 다듬기), set the same way.
let renderShorts = false;
export const setRenderShorts = (on: boolean) => {
  renderShorts = on;
};

/** Whole minutes for a time range: "8~16분", or "2분쯤" when both ends round to the same minute. */
export function minuteRange(low: number, high: number) {
  const a = Math.max(1, Math.round(low / 60));
  const b = Math.max(a, Math.round(high / 60));
  return a === b ? `${a}분쯤` : `${a}~${b}분`;
}

// kind: the series' game kind, where the caller knows it; a Python game is made, not fixed.
// sceneTime: how long scenes took on this PC (the engine's production answer); it replaces the measured default.
export function expectedFor(action: string, kind: GameKind = "", sceneTime?: SceneTime | null): Expected {
  if (action === "episode-draft" && draftAi) return { ...EXPECTED[action], title: draftWaitTitle(draftAi) };
  if (action === "episode-render") {
    const base = renderFx ? RENDER_FX : EXPECTED[action];
    return renderShorts ? { ...base, seconds: base.seconds + 40, label: renderFx ? "2~3분" : "1~2분" } : base;
  }
  if (action !== "production-start") return EXPECTED[action] ?? FALLBACK;
  const base = kind === "python" ? PYTHON_SCENE : EXPECTED[action];
  if (!sceneTime) return base;
  return { ...base, seconds: sceneTime.typical, label: `장면마다 ${minuteRange(sceneTime.low, sceneTime.high)}`, measured: true };
}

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

/** measured: the label is this PC's own past scenes, not the usual time. */
export function timeHint(elapsed: number, expected: number, label: string, measured = false) {
  if (elapsed > expected * 1.5) return "평소보다 오래 걸리지만 아직 진행 중이에요. 그대로 기다려 주세요";
  return measured ? `이 PC에서는 ${label} 걸렸어요` : `보통 ${label} 걸려요`;
}

// Older engine messages (studio/ai.py) are English; the episode screens speak Korean.
const KOREAN: Record<string, string> = {
  "Starting Codex": "AI를 준비하는 중이에요",
  "Codex is working": "AI에게 요청을 보냈어요",
  "Codex completed a generation step": "AI가 한 단계를 마쳤어요",
  // studio/media.py while the MP4 is made
  "Checking local media": "영상 파일을 확인해요",
  "Processing local media": "영상을 처리하고 있어요",
  "Mixing voice and background music; burning captions": "목소리와 배경 음악을 섞고 자막을 넣어요",
  "Validating complete video and audio decode": "완성 영상이 잘 나오는지 확인해요",
  "Export validated": "확인을 마쳤어요",
};
// studio/agent.py tool lines ("Read X.cs") and others, in order; the first match wins.
const PATTERNS: [RegExp, (m: RegExpExecArray) => string][] = [
  [/^Rendering scene (\d+) of (\d+)$/, (m) => `장면 ${m[1]}/${m[2]} 영상을 만들고 있어요`],
  [/^Claude 시작 \(/, () => "AI가 일을 시작했어요"],
  [/^unity: /, () => "유니티에서 작업하고 있어요"],
  [/^Read(?: |$)/, () => "코드를 읽고 있어요"],
  [/^(?:Edit|Write)(?: |$)/, () => "코드를 고치고 있어요"],
  [/^(?:Glob|Grep)(?: |$)/, () => "코드를 찾아보고 있어요"],
];

/** The progress line in plain Korean, for the screen only (review 3): the raw message stays the job's, so jobScene
 *  still reads its "장면 N · " head, which is kept here too. Korean lines pass as they are; anything else the AI
 *  wrote (English) becomes one plain sentence. */
export function koreanMessage(message: string) {
  const head = /^장면 \d+ · /.exec(message)?.[0] ?? "";
  const rest = message.slice(head.length);
  const known = KOREAN[rest];
  if (known) return head + known;
  for (const [pattern, say] of PATTERNS) {
    const m = pattern.exec(rest);
    if (m) return head + say(m);
  }
  if (rest && !/[가-힣]/.test(rest)) return head + "AI가 작업하고 있어요";
  return message;
}
