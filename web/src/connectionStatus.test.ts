import { describe, expect, it } from "vitest";
import { codexBadge, modelOptionLabel, summarizeConnections } from "./connectionRules";

// One judgement for header, sidebar, welcome checklist and cards (review U3 · U-03 · U-04 · U-11).
describe("connection summary", () => {
  const all = { bootstrapped: true, planning: true, planningError: false, storyboard: true, video: true, youtube: true };

  it("says it is checking until the first bootstrap, never 'missing'", () => {
    const before = summarizeConnections({ ...all, bootstrapped: false, planning: false, video: false, youtube: false, storyboard: false });
    expect(before.phase).toBe("checking");
    expect(before.headerText).toBe("AI 연결 확인 중");
    expect(before.sidebarText).toBe("AI 연결 상태 확인 중");
    expect(before.missing).toEqual([]);
    expect(Object.values(before.checklist)).toEqual(["checking", "checking", "checking", "checking"]);
  });

  it("reads ready when everything is connected", () => {
    const ready = summarizeConnections(all);
    expect(ready.phase).toBe("ready");
    expect(ready.headerText).toBe("AI 연결 · 준비됨");
    expect(ready.sidebarText).toBe("기획 AI 연결됨 · 모두 준비됨");
  });

  it("names the missing pieces with the same count in header and sidebar", () => {
    const partial = summarizeConnections({ ...all, video: false, youtube: false });
    expect(partial.phase).toBe("partial");
    expect(partial.headerText).toBe("AI 연결 · 미연결 2");
    expect(partial.sidebarText).toBe("기획 AI 연결됨 · 2개 미연결");
    expect(partial.title).toBe("AI 연결 · 미연결: 영상 생성, YouTube");
    expect(partial.checklist.video).toBe("missing");
    expect(partial.checklist.planning).toBe("ready");
  });

  it("does not show planning as connected when its check failed", () => {
    const failed = summarizeConnections({ ...all, planning: false, planningError: true });
    expect(failed.phase).toBe("error");
    expect(failed.sidebarText).toBe("기획 AI 확인 실패");
    const failedAndMore = summarizeConnections({ ...all, planning: false, planningError: true, video: false });
    expect(failedAndMore.sidebarText).toBe("기획 AI 확인 실패 · 1개 미연결");
  });
});

describe("codex badge", () => {
  it("shows the bootstrap result instead of 'unchecked' once planning works", () => {
    expect(codexBadge(undefined, true, false)).toEqual({ text: "연결됨", tone: "ok" });
    expect(codexBadge("unchecked", true, false)).toEqual({ text: "연결됨", tone: "ok" });
  });

  it("keeps an explicit check result and reports API mode apart", () => {
    expect(codexBadge(undefined, false, false)).toEqual({ text: "확인 전", tone: "warn" });
    expect(codexBadge("login_required", true, false)).toEqual({ text: "로그인 필요", tone: "warn" });
    expect(codexBadge("error", false, false)).toEqual({ text: "확인 실패", tone: "error" });
    expect(codexBadge("ready", false, true)).toEqual({ text: "API 모드", tone: "warn" });
  });
});

describe("saved codex model", () => {
  const models = [{ id: "gpt-6-sol", label: "GPT-6 Sol", isDefault: true }];

  it("keeps the saved model visible when the live list does not contain it", () => {
    const options = modelOptionLabel(models, "gpt-6-sol", "gpt-6-luna");
    expect(options.map((o) => o.value)).toEqual(["", "gpt-6-sol", "gpt-6-luna"]);
    expect(options.at(-1)).toEqual({ value: "gpt-6-luna", label: "저장된 모델(목록에 없음): gpt-6-luna" });
  });

  it("adds nothing extra when the saved model is in the list or unset", () => {
    expect(modelOptionLabel(models, "gpt-6-sol", "gpt-6-sol")).toHaveLength(2);
    expect(modelOptionLabel(models, "gpt-6-sol", "")).toHaveLength(2);
  });
});
