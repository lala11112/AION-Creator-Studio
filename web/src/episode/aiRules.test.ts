import { describe, expect, it } from "vitest";
import {
  type AiBlock, type AiId, type Connection, type PartId,
  aiChanged, chosenNeedsHelp, draftWaitTitle, effortChoices, effortInUse, foldHint, gameNote, hasOverrides, isHelper, needsSettings, pickCard,
  resetParts, rowSummary, speakerOf, statusWord, summaryLines, withPart,
} from "./aiRules";

type PartPatch = Partial<{ ai: AiId | ""; model: string; effort: string }>;
const block = (main: AiId | "", parts: Partial<Record<PartId, PartPatch>> = {}, extra: Partial<AiBlock> = {}): AiBlock => ({
  main, model: "", effort: "",
  parts: {
    topic: { ai: "", model: "", effort: "", ...parts.topic },
    draft: { ai: "", model: "", effort: "", ...parts.draft },
    game: { ai: "", model: "", effort: "", ...parts.game },
  },
  ...extra,
});
const conn = (status: Connection["status"], extra: Partial<Connection> = {}): Connection => ({
  status, message: "", checkedAt: null, apiMode: false, models: [], efforts: ["low", "medium", "high", "xhigh", "max"], freeModel: false, ...extra,
});

describe("aiRules", () => {
  it("says in one line who does what under the cards", () => {
    expect(summaryLines(block("claude"))).toEqual(["Claude Code가 주제·줄거리·대본·게임 만들기를 다 해요."]);
    expect(summaryLines(block("codex", { game: { ai: "claude" } }))).toEqual(["게임 만들기는 Claude Code가 해요. 나머지는 Codex."]);
    expect(summaryLines(block("codex"))).toEqual([
      "Codex가 주제·줄거리·대본·게임 만들기를 다 해요.",
      "유니티 게임 고치기는 아직 Claude Code만 할 수 있어요.",
    ]);
    expect(summaryLines(block(""))).toEqual([]);
  });

  it("drops 나머지 when every job has its own AI", () => {
    expect(summaryLines(block("claude", { topic: { ai: "codex" }, draft: { ai: "gemini" }, game: { ai: "codex" } }))).toEqual([
      "주제 고르기는 Codex가 해요. 줄거리·대본은 Gemini가 해요. 게임 만들기는 Codex가 해요.",
      "유니티 게임 고치기는 아직 Claude Code만 할 수 있어요.",
    ]);
  });

  it("sums up the folded advanced part", () => {
    expect(foldHint(block("claude"))).toBe("모델 · 추론 강도 · 일마다 다른 AI");
    expect(foldHint(block("claude", { draft: { ai: "gemini" }, game: { effort: "high" } }))).toBe("줄거리·대본 Gemini · 게임 만들기 높게");
  });

  it("sums up each row", () => {
    const ai = block("claude", { draft: { ai: "gemini", effort: "high" } });
    expect(rowSummary(ai, "topic")).toBe("메인 따름");
    expect(rowSummary(ai, "draft")).toBe("Gemini · 자동 · 높게");
    expect(rowSummary(ai, "main")).toBe("Claude Code · 모델 자동 · 추론 강도 자동");
    expect(rowSummary(block("claude", {}, { model: "opus", effort: "max" }), "main")).toBe("Claude Code · 모델 opus · 추론 강도 최대");
  });

  it("marks a row 보조 only when it uses another AI than the main", () => {
    expect(isHelper(block("claude", { draft: { ai: "gemini" } }), "draft")).toBe(true);
    expect(isHelper(block("claude", { draft: { ai: "claude" } }), "draft")).toBe(false);
    expect(isHelper(block("claude"), "draft")).toBe(false);
    expect(isHelper(block("claude", { draft: { effort: "high" } }), "draft")).toBe(false);
  });

  it("warns on the game row when another AI than Claude Code makes the game", () => {
    const note = "유니티 게임은 아직 Claude Code만 고칠 수 있어요. 간단한 게임(파이썬)은 돼요.";
    expect(gameNote(block("claude", { game: { ai: "codex" } }))).toBe(note);
    expect(gameNote(block("gemini"))).toBe(note);
    expect(gameNote(block("claude"))).toBeNull();
    expect(gameNote(block("codex", { game: { ai: "claude" } }))).toBeNull();
    expect(gameNote(block(""))).toBeNull();
  });

  it("shows the chosen card's help instead of the summary when it is not connected (F13)", () => {
    expect(chosenNeedsHelp(block("gemini"), conn("install"))).toBe(true);
    expect(chosenNeedsHelp(block("gemini"), conn("login"))).toBe(true);
    expect(chosenNeedsHelp(block("gemini"), conn("ready"))).toBe(false);
    expect(chosenNeedsHelp(block("gemini"), conn("unchecked"))).toBe(false);
    expect(chosenNeedsHelp(block(""), conn("install"))).toBe(false);
  });

  it("picks a connected card and explains how to connect the others", () => {
    const ai = block("claude");
    expect(pickCard(ai, "gemini", conn("login"))).toEqual({ help: "Gemini를 설치하고 로그인한 뒤 눌러 주세요." });
    expect(pickCard(ai, "gemini", conn("install"))).toEqual({ help: "Gemini를 설치하고 로그인한 뒤 눌러 주세요." });
    expect(ai.main).toBe("claude");
    const picked = pickCard(ai, "codex", conn("ready"));
    expect("ai" in picked && picked.ai.main).toBe("codex");
    // Never checked yet: picking is allowed (the engine says so at the first call if it is not connected).
    expect("ai" in pickCard(ai, "codex", conn("unchecked"))).toBe(true);
  });

  it("drops the main model and an effort the new main AI does not take", () => {
    const ai = block("claude", {}, { model: "opus", effort: "max" });
    const picked = pickCard(ai, "codex", conn("ready", { efforts: ["low", "medium", "high", "xhigh"] }));
    expect("ai" in picked && [picked.ai.model, picked.ai.effort]).toEqual(["", ""]);
    const same = pickCard(ai, "claude", conn("ready"));
    expect("ai" in same && [same.ai.model, same.ai.effort]).toEqual(["opus", "max"]);
  });

  it("says one word for each connection", () => {
    expect(statusWord(conn("ready"))).toBe("연결됨");
    expect(statusWord(conn("login"))).toBe("로그인 필요");
    expect(statusWord(conn("error"))).toBe("로그인 필요");
    expect(statusWord(conn("install"))).toBe("설치 필요");
    expect(statusWord(conn("unchecked"))).toBe("");
    expect(statusWord(conn("ready", { apiMode: true }))).toBe("API 모드");
  });

  it("offers automatic and only the efforts the AI takes", () => {
    expect(effortChoices(conn("ready", { efforts: ["low", "medium", "high", "xhigh"] }))).toEqual(["", "low", "medium", "high", "xhigh"]);
  });

  it("sends the AI block only when it changed, and resets the jobs to the main", () => {
    const ai = block("codex", { game: { ai: "claude" } });
    expect(aiChanged(ai, block("codex", { game: { ai: "claude" } }))).toBe(false);
    expect(aiChanged(ai, block("codex", { game: { ai: "claude", effort: "high" } }))).toBe(true);
    expect(aiChanged(ai, { ...ai, effort: "low" })).toBe(true);
    expect(hasOverrides(ai)).toBe(true);
    expect(hasOverrides(resetParts(ai))).toBe(false);
    expect(resetParts(ai).main).toBe("codex");
  });

  it("changing a job's AI forgets its model and an effort that AI does not take", () => {
    const ai = block("claude", { draft: { ai: "claude", model: "opus", effort: "max" } });
    const next = withPart(ai, "draft", { ai: "codex" }, conn("ready", { efforts: ["low", "medium", "high", "xhigh"] }));
    expect(next.parts.draft).toEqual({ ai: "codex", model: "", effort: "" });
    expect(withPart(ai, "draft", { effort: "low" }).parts.draft).toEqual({ ai: "claude", model: "opus", effort: "low" });
    expect(ai.parts.draft.effort).toBe("max");
  });

  it("following the main again drops an effort the main AI does not take", () => {
    const ai = block("codex", { draft: { ai: "gemini", effort: "max" } });
    const codex = conn("ready", { efforts: ["low", "medium", "high", "xhigh"] });
    expect(withPart(ai, "draft", { ai: "" }, codex).parts.draft).toEqual({ ai: "", model: "", effort: "" });
    const high = block("codex", { draft: { ai: "gemini", effort: "high" } });
    expect(withPart(high, "draft", { ai: "" }, codex).parts.draft.effort).toBe("high");
  });

  it("lights the effort that will really be used", () => {
    const ai = block("claude", { draft: { ai: "gemini" }, game: { effort: "low" } }, { effort: "max" });
    expect(effortInUse(ai, "main")).toBe("max");
    expect(effortInUse(ai, "topic")).toBe("max");
    expect(effortInUse(ai, "draft")).toBe("");
    expect(effortInUse(ai, "game")).toBe("low");
  });

  it("names the AI writing the outline while it waits", () => {
    expect(draftWaitTitle("Gemini")).toBe("Gemini가 줄거리를 쓰는 중…");
  });

  it("offers the settings only for a missing or unconnected AI", () => {
    expect(needsSettings("ai_unset")).toBe(true);
    expect(needsSettings("ai_not_connected")).toBe(true);
    expect(needsSettings("ai_unity_only")).toBe(true);  // F10
    expect(needsSettings("too_long")).toBe(true);  // F3
    expect(needsSettings("failed")).toBe(false);
    expect(needsSettings("")).toBe(false);
    expect(needsSettings(undefined)).toBe(false);
    expect(needsSettings(null)).toBe(false);
  });

  it("uses the game AI's name as the script speaker", () => {
    expect(speakerOf(block("codex", { game: { ai: "claude" } }))).toBe("Claude");
    expect(speakerOf(block("gemini"))).toBe("Gemini");
    expect(speakerOf(undefined)).toBe("Claude");
  });
});
