// Pure rules for AI video clips: defaults, confirmation text, record actions. No network, no React.
import { estimateLabel } from "./connectionRules";

export const DEFAULT_RESOLUTION = "480P";

// Per request, so a retried click reuses the key and the server never makes a second record (review C-03).
export function newRequestKey(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function videoButtonLabel(connected: boolean, usd: number | null): string {
  if (!connected) return "fal.ai 연결 후 금액을 볼 수 있어요";
  if (usd === null) return "금액 확인 중";
  return `${estimateLabel(usd)} 사용 · 영상 만들기`;
}

// Every line the user reads before money leaves the app (review U-06).
export function videoConfirmLines(input: {
  sceneNumber: number;
  sceneTitle: string;
  modelLabel: string;
  resolution: string | null;
  durationSec: number;
  usd: number;
  appSpentUsd: number;
}): string[] {
  const size = input.resolution ? `${input.resolution} · ${input.durationSec}초` : `${input.durationSec}초`;
  return [
    `${input.sceneNumber}번 장면 · ${input.sceneTitle || "제목 없음"}`,
    `모델: ${input.modelLabel}`,
    `화질·길이: ${size}`,
    `예상 금액: ${estimateLabel(input.usd)}`,
    "콘티 이미지와 영상 설명이 fal.ai로 전송돼요.",
    `이 앱에서 쓴 예상 금액 약 $${input.appSpentUsd.toFixed(2)} (fal.ai 접수 기준)`,
    "취소하더라도 이미 접수된 생성은 과금될 수 있어요.",
  ];
}

type RecordLike = { state: string; requestId?: string | null };

export function canResume(record: RecordLike): boolean {
  if (["submitted", "queued", "running"].includes(record.state)) return true;
  return record.state === "uncertain" && !!record.requestId;
}

// Only a request fal has accepted can be cancelled, and cancel itself may still bill (review U-12).
export function canCancelRecord(record: RecordLike): boolean {
  return ["submitted", "queued", "running"].includes(record.state);
}

// Mirrors fal.needs_dashboard_check on the server.
export function dismissNeedsCheck(record: RecordLike): boolean {
  if (record.state === "preparing" || record.state === "uncertain") return true;
  return (record.state === "failed" || record.state === "lost") && !!record.requestId;
}

export function pendingVideoCountForScene(
  records: { sceneId: string; state: string }[],
  sceneId: string,
): number {
  const open = ["preparing", "submitted", "queued", "running", "uncertain"];
  return records.filter((r) => r.sceneId === sceneId && open.includes(r.state)).length;
}

// The same MP4 again is a second public video on the channel (review C-10).
export function uploadNeedsDuplicateConfirm(exported: { youtube?: { url?: string } | null }): boolean {
  return !!exported.youtube?.url;
}
