import { describe, expect, it } from "vitest";
import { isAllowedExternalUrl } from "../connectionRules";
import {
  type SetupItem, type SetupState, type ToolId,
  aiHelp, allReady, extraHint, groups, itemOf, loginHint, rowAction, runLine, setupNote, statusWord, stepsOf, todo,
} from "./setupRules";

const LABELS: Record<ToolId, string> = { claude: "Claude Code", codex: "Codex", gemini: "Gemini", ffmpeg: "영상 도구", git: "Git", uv: "uv", obs: "OBS Studio" };
const AIS: ToolId[] = ["claude", "codex", "gemini"];
const item = (id: ToolId, status: SetupItem["status"], needed = false, extra: Partial<SetupItem> = {}): SetupItem => ({
  id, label: LABELS[id], maker: "", why: "", page: "https://example.com/", ai: AIS.includes(id), status, message: "", needed, jobId: null, ...extra,
});
/** The seven rows, all ready and none needed unless named. */
const state = (set: Partial<Record<ToolId, [SetupItem["status"], boolean?]>> = {}, extra: Partial<SetupState> = {}): SetupState => {
  const items = (Object.keys(LABELS) as ToolId[]).map((id) => item(id, set[id]?.[0] ?? "ready", set[id]?.[1] ?? false));
  return { items, unset: false, missing: items.filter((i) => i.needed && (i.status === "install" || i.status === "login")).map((i) => i.id), ...extra };
};

describe("setupRules", () => {
  it("names each state on its chip", () => {
    expect((["ready", "install", "login", "unchecked"] as const).map((s) => statusWord(item("git", s)))).toEqual(["준비됨", "설치 필요", "로그인 필요", "확인 전"]);
  });

  it("offers one press per row: an AI is installed and signed in with the same press", () => {
    expect(rowAction(item("claude", "install"))).toEqual({ phase: "install", label: "딸깍 설치 · 로그인" });
    expect(rowAction(item("ffmpeg", "install"))).toEqual({ phase: "install", label: "딸깍 설치" });
    expect(rowAction(item("gemini", "login"))).toEqual({ phase: "login", label: "로그인 창 열기" });
    expect(rowAction(item("claude", "ready"))).toBeNull();
    expect(rowAction(item("codex", "unchecked"))).toBeNull();
  });

  it("lists the steps a tool still has", () => {
    expect(stepsOf(item("claude", "install"))).toEqual(["install", "login"]);
    expect(stepsOf(item("obs", "install"))).toEqual(["install"]);
    expect(stepsOf(item("codex", "login"))).toEqual(["login"]);
    expect(stepsOf(item("git", "ready"))).toEqual([]);
  });

  it("does all that is needed and missing with the strong button, and nothing else", () => {
    const s = state({ claude: ["install", true], ffmpeg: ["install", true], obs: ["install", false], gemini: ["login", false] });
    expect(todo(s)).toEqual(["claude", "ffmpeg"]);
    expect(todo(null)).toEqual([]);
    expect(allReady(s)).toBe(false);
    expect(allReady(state({ claude: ["ready", true], ffmpeg: ["ready", true], obs: ["install", false] }))).toBe(true);
    // Nothing is called ready before the first answer, or while an AI's login was never looked at.
    expect(allReady(null)).toBe(false);
    expect(allReady(state({ claude: ["unchecked", true] }))).toBe(false);
  });

  it("shows what is needed first and folds the rest away", () => {
    const s = state({ claude: ["ready", true], ffmpeg: ["ready", true] });
    expect(groups(s).needed.map((i) => i.id)).toEqual(["claude", "ffmpeg"]);
    expect(groups(s).extra.map((i) => i.id)).toEqual(["codex", "gemini", "git", "uv", "obs"]);
    expect(extraHint(s)).toBe("다른 AI · 유니티 게임 시리즈용");
    const unity = state({ claude: ["ready", true], ffmpeg: ["ready", true], git: ["ready", true], uv: ["ready", true], obs: ["ready", true] });
    expect(extraHint(unity)).toBe("다른 AI");
    expect(groups(null)).toEqual({ needed: [], extra: [] });
  });

  it("tells the lobby what is missing in one line", () => {
    expect(setupNote(null)).toBeNull();
    expect(setupNote(state({ claude: ["ready", true] }))).toBeNull();
    expect(setupNote(state({ claude: ["install", true] }))).toEqual({ text: "Claude Code 설치가 필요해요.", button: "딸깍 준비하기" });
    expect(setupNote(state({ codex: ["login", true] }))?.text).toBe("Codex 로그인이 필요해요.");
    expect(setupNote(state({ claude: ["install", true], ffmpeg: ["install", true], obs: ["install", true] }))?.text).toBe("시작하기 전에 챙길 준비물이 3개 있어요.");
    // What is not needed never reaches the lobby.
    expect(setupNote(state({ gemini: ["install", false], obs: ["install", false] }))).toBeNull();
  });

  it("says what is happening under a running row", () => {
    const claude = item("claude", "install");
    expect(runLine({ tool: "claude", phase: "install", fraction: .3, message: "Claude Code 설치 중…" }, claude)).toBe("Claude Code 설치 중…");
    expect(runLine({ tool: "claude", phase: "install", fraction: 0, message: "" }, claude)).toBe("Claude Code 설치를 준비하는 중…");
    expect(runLine({ tool: "gemini", phase: "login", fraction: 0, message: "" }, item("gemini", "login")))
      .toBe("열린 창에서 Google OAuth를 고르고, 브라우저에서 Google 계정으로 로그인해 주세요. 마치면 알아서 넘어가요.");
    expect(loginHint("codex")).toContain("ChatGPT 계정");
    expect(loginHint("claude")).toContain("Claude 계정");
  });

  it("gives the AI settings one button for a card that is not connected", () => {
    expect(aiHelp(item("claude", "install"))).toEqual({ line: "Claude Code가 아직 없어요. 버튼 한 번으로 설치하고 로그인까지 이어서 해요.", button: "딸깍 설치 · 로그인" });
    expect(aiHelp(item("gemini", "login"))).toEqual({ line: "Gemini 로그인이 필요해요. 로그인 창을 열어 드릴게요.", button: "로그인 창 열기" });
    expect(aiHelp(item("codex", "ready"))).toBeNull();
    expect(aiHelp(item("codex", "unchecked"))).toBeNull();
    expect(aiHelp(null)).toBeNull();
  });

  it("finds a row by its id", () => {
    expect(itemOf(state(), "uv")?.label).toBe("uv");
    expect(itemOf(null, "uv")).toBeNull();
  });

  it("can open each maker's install page from the app", () => {
    // The pages of studio/setup_tools.py SPEC, for [직접 설치하기].
    for (const page of ["https://code.claude.com/docs/en/setup", "https://github.com/openai/codex", "https://antigravity.google/docs/getting-started",
      "https://www.gyan.dev/ffmpeg/builds/", "https://gitforwindows.org/", "https://docs.astral.sh/uv/getting-started/installation/", "https://obsproject.com/"])
      expect(isAllowedExternalUrl(page), page).toBe(true);
  });
});
