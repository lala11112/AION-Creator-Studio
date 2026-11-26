import { describe, expect, it } from "vitest";
import panelSource from "./VideoClipPanel.tsx?raw";
import {
  DEFAULT_RESOLUTION,
  canCancelRecord,
  canResume,
  dismissNeedsCheck,
  newRequestKey,
  pendingVideoCountForScene,
  uploadNeedsDuplicateConfirm,
  videoButtonLabel,
  videoConfirmLines,
} from "./videoRules";

describe("video generation defaults", () => {
  it("starts at 480P, matching the fast draft model", () => {
    expect(DEFAULT_RESOLUTION).toBe("480P");
  });

  it("gives every request its own key in an identifier-safe shape", () => {
    const first = newRequestKey();
    expect(first).not.toBe(newRequestKey());
    expect(first).toMatch(/^[A-Za-z0-9_-]{8,100}$/);
  });
});

describe("confirmation and button text", () => {
  it("states the scene, model, size, amount, the upload to fal.ai and the app's running total", () => {
    const lines = videoConfirmLines({
      sceneNumber: 2,
      sceneTitle: "문 열기",
      modelLabel: "빠른 초안 (기본)",
      resolution: "480P",
      durationSec: 5,
      usd: 0.08,
      appSpentUsd: 0.21,
    });
    const text = lines.join("\n");
    expect(text).toContain("2번 장면 · 문 열기");
    expect(text).toContain("빠른 초안 (기본)");
    expect(text).toContain("480P · 5초");
    expect(text).toContain("약 $0.08");
    expect(text).toContain("콘티 이미지와 영상 설명이 fal.ai로 전송돼요");
    expect(text).toContain("이 앱에서 쓴 예상 금액 약 $0.21");
    expect(text).toContain("이미 접수된 생성은 과금될 수 있어요");
  });

  it("drops the resolution for the audio model", () => {
    const text = videoConfirmLines({
      sceneNumber: 1,
      sceneTitle: "인사",
      modelLabel: "소리 포함 (Kling 3)",
      resolution: null,
      durationSec: 10,
      usd: 1.4,
      appSpentUsd: 0,
    }).join("\n");
    expect(text).toContain("10초");
    expect(text).not.toContain("null");
  });

  it("asks to connect fal.ai before showing any amount", () => {
    expect(videoButtonLabel(false, 0.08)).toBe("fal.ai 연결 후 금액을 볼 수 있어요");
    expect(videoButtonLabel(true, null)).toBe("금액 확인 중");
    expect(videoButtonLabel(true, 0.08)).toBe("약 $0.08 사용 · 영상 만들기");
  });
});

describe("record actions", () => {
  it("resumes only requests fal already holds, and cancels only submitted ones", () => {
    expect(canResume({ state: "submitted" })).toBe(true);
    expect(canResume({ state: "running" })).toBe(true);
    expect(canResume({ state: "uncertain", requestId: "r1" })).toBe(true);
    expect(canResume({ state: "uncertain" })).toBe(false);
    expect(canResume({ state: "preparing" })).toBe(false);
    expect(canCancelRecord({ state: "queued" })).toBe(true);
    expect(canCancelRecord({ state: "uncertain", requestId: "r1" })).toBe(false);
    expect(canCancelRecord({ state: "preparing" })).toBe(false);
  });

  it("requires the dashboard check before clearing anything fal may have accepted", () => {
    expect(dismissNeedsCheck({ state: "preparing" })).toBe(true);
    expect(dismissNeedsCheck({ state: "uncertain" })).toBe(true);
    expect(dismissNeedsCheck({ state: "failed", requestId: "r1" })).toBe(true);
    expect(dismissNeedsCheck({ state: "failed" })).toBe(false);
    expect(dismissNeedsCheck({ state: "cancelled", requestId: "r1" })).toBe(false);
  });

  it("counts pending or uncertain requests for one scene (scene delete warning)", () => {
    const records = [
      { id: "a", sceneId: "s1", state: "running" },
      { id: "b", sceneId: "s1", state: "uncertain" },
      { id: "c", sceneId: "s1", state: "completed" },
      { id: "d", sceneId: "s2", state: "queued" },
    ] as const;
    expect(pendingVideoCountForScene([...records], "s1")).toBe(2);
    expect(pendingVideoCountForScene([...records], "s9")).toBe(0);
  });
});

describe("youtube duplicate guard", () => {
  it("asks for an explicit confirmation when this MP4 already went up", () => {
    expect(uploadNeedsDuplicateConfirm({ youtube: { url: "https://youtu.be/x" } })).toBe(true);
    expect(uploadNeedsDuplicateConfirm({})).toBe(false);
  });
});

describe("video panel wiring", () => {
  // The draft (prompt, confirm step, model choice) must restart with each scene (review U-01).
  // The panel keeps that by mounting a fresh draft per scene id, so no caller can forget the key.
  it("mounts the draft with a key on the scene id", () => {
    expect(panelSource).toContain("key={props.scene.id}");
  });
});
