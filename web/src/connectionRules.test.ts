import { describe, expect, it } from "vitest";
import {
  addReference,
  clientEstimate,
  connectionHealth,
  type FalModelRate,
  estimateLabel,
  isAllowedExternalUrl,
  isModelRejection,
  modelOptionLabel,
  referenceText,
} from "./connectionRules";

describe("external links", () => {
  it("opens only https links on the fixed host list", () => {
    expect(isAllowedExternalUrl("https://fal.ai/dashboard/keys")).toBe(true);
    expect(isAllowedExternalUrl("https://console.cloud.google.com/apis")).toBe(true);
    expect(isAllowedExternalUrl("https://developers.google.com/youtube/v3")).toBe(true);
    expect(isAllowedExternalUrl("http://fal.ai/dashboard/keys")).toBe(false);
    expect(isAllowedExternalUrl("https://fal.ai.evil.example/x")).toBe(false);
    expect(isAllowedExternalUrl("https://user:pw@fal.ai/x")).toBe(false);
    expect(isAllowedExternalUrl("javascript:alert(1)")).toBe(false);
    expect(isAllowedExternalUrl("not a url")).toBe(false);
  });
});

describe("header health", () => {
  it("is green only when everything is ready, orange when partly missing, red on error", () => {
    const ready = [
      { id: "planning" as const, label: "기획 AI", ready: true },
      { id: "storyboard" as const, label: "콘티 이미지", ready: true },
      { id: "video" as const, label: "영상 생성", ready: true },
      { id: "youtube" as const, label: "YouTube", ready: true },
    ];
    expect(connectionHealth(ready).level).toBe("ready");
    const partial = ready.map((item) => (item.id === "video" ? { ...item, ready: false } : item));
    const health = connectionHealth(partial);
    expect(health.level).toBe("partial");
    expect(health.missing).toEqual(["영상 생성"]);
    expect(health.title).toContain("영상 생성");
    expect(connectionHealth([...partial, { id: "youtube", label: "YouTube", ready: false, error: true }]).level).toBe("error");
  });
});

describe("youtube reference cards", () => {
  const video = {
    id: "v1",
    title: "게임 개발 기록 ".repeat(40),
    channelTitle: "채널",
    publishedAt: "2026-10-01T10:00:00Z",
    views: 12345,
    likes: 99,
    url: "https://www.youtube.com/watch?v=v1",
  };

  it("keeps every attached card under the 1,500 character limit", () => {
    const text = referenceText(video, "search");
    expect(text.length).toBeLessThanOrEqual(1500);
    expect(text).toContain("링크: https://www.youtube.com/watch?v=v1");
    expect(text).toContain("조회수: 12,345");
  });

  it("allows at most three attachments and ignores duplicates", () => {
    const card = (n: number) => ({ url: `https://www.youtube.com/watch?v=${n}`, title: `${n}`, text: "t", kind: "search" as const });
    let list = addReference([], card(1)).list;
    list = addReference(list, card(2)).list;
    list = addReference(list, card(3)).list;
    const full = addReference(list, card(4));
    expect(full.list).toHaveLength(3);
    expect(full.notice).toContain("최대 3개");
    expect(addReference(list, card(1)).list).toHaveLength(3);
  });
});

describe("price and model labels", () => {
  const models: FalModelRate[] = [
    { id: "fast", ratePerSecond: { "480P": 0.01625, "768P": 0.026, "1080P": 0.052 } },
    { id: "audio", ratePerSecond: { "*": 0.14 } },
  ];

  it("estimates per resolution and per duration, and labels rounded dollars", () => {
    expect(clientEstimate(models, "fast", "768P", 5)).toBe(0.13);
    expect(clientEstimate(models, "fast", "480P", 5)).toBe(0.0813);
    expect(clientEstimate(models, "audio", null, 10)).toBe(1.4);
    expect(clientEstimate(models, "missing", "768P", 5)).toBeNull();
    expect(estimateLabel(0.13)).toBe("약 $0.13");
  });

  it("names the account default with its current model and detects rejections", () => {
    const options = modelOptionLabel(
      [{ id: "gpt-6-luna", label: "GPT-6 Luna", isDefault: false }],
      "gpt-6.1-sol",
    );
    expect(options[0]).toEqual({ value: "", label: "계정 기본값 (현재: gpt-6.1-sol)" });
    expect(isModelRejection("model_rejected")).toBe(true);
    expect(isModelRejection("fal_auth")).toBe(false);
  });
});
