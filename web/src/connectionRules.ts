// Pure rules for the AI connection surface: link allowlist, header health, reference cards, price labels.

export const EXTERNAL_HOSTS = [
  "fal.ai",
  "console.cloud.google.com",
  "developers.google.com",
  "studio.youtube.com",
  "www.youtube.com",
  // 준비물 챙기기 › 직접 설치하기: each maker's own page (studio/setup_tools.py SPEC `page`).
  "code.claude.com",
  "github.com",
  "antigravity.google",
  "www.gyan.dev",
  "gitforwindows.org",
  "docs.astral.sh",
  "obsproject.com",
];

export const REFERENCE_LIMIT = 1500;
export const REFERENCE_MAX_ITEMS = 3;

export function isAllowedExternalUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return (
      url.protocol === "https:" &&
      !url.username &&
      !url.password &&
      EXTERNAL_HOSTS.includes(url.hostname)
    );
  } catch {
    return false;
  }
}

export async function openExternal(value: string): Promise<void> {
  if (!isAllowedExternalUrl(value))
    throw new Error("이 링크는 앱에서 열 수 없어요.");
  const desktop = window.aionDesktop;
  if (desktop?.openExternal) {
    await desktop.openExternal(value);
    return;
  }
  window.open(value, "_blank", "noopener,noreferrer");
}

export type ConnectionItem = {
  id: "planning" | "storyboard" | "video" | "youtube";
  label: string;
  ready: boolean;
  error?: boolean;
};

export function connectionHealth(items: ConnectionItem[]): {
  level: "ready" | "partial" | "error";
  missing: string[];
  title: string;
} {
  const missing = items.filter((item) => !item.ready).map((item) => item.label);
  const level = items.some((item) => item.error)
    ? "error"
    : missing.length
      ? "partial"
      : "ready";
  const title =
    level === "ready"
      ? "AI 연결 · 모두 준비됨"
      : `AI 연결 · 미연결: ${missing.join(", ")}`;
  return { level, missing, title };
}

export type ConnectionState = {
  bootstrapped: boolean;
  planning: boolean;
  planningError: boolean;
  storyboard: boolean;
  video: boolean;
  youtube: boolean;
};
export type ConnectionSummary = {
  phase: "checking" | "ready" | "partial" | "error";
  missing: string[];
  headerText: string;
  title: string;
  sidebarText: string;
  checklist: Record<"planning" | "storyboard" | "video" | "youtube", "checking" | "ready" | "missing">;
};

// The single judgement behind the header button, the sidebar, the welcome checklist and the cards.
// Before the first bootstrap nothing is "missing": the surface says it is checking.
export function summarizeConnections(state: ConnectionState): ConnectionSummary {
  if (!state.bootstrapped)
    return {
      phase: "checking",
      missing: [],
      headerText: "AI 연결 확인 중",
      title: "AI 연결 상태를 확인하고 있어요",
      sidebarText: "AI 연결 상태 확인 중",
      checklist: { planning: "checking", storyboard: "checking", video: "checking", youtube: "checking" },
    };
  const items: ConnectionItem[] = [
    { id: "planning", label: "기획 AI", ready: state.planning, error: state.planningError },
    { id: "storyboard", label: "콘티 이미지", ready: state.storyboard },
    { id: "video", label: "영상 생성", ready: state.video },
    { id: "youtube", label: "YouTube", ready: state.youtube },
  ];
  const health = connectionHealth(items);
  const others = health.missing.filter((label) => label !== "기획 AI").length;
  const countText = others ? ` · ${others}개 미연결` : "";
  const planningText = state.planningError
    ? "기획 AI 확인 실패"
    : state.planning
      ? "기획 AI 연결됨"
      : "기획 AI 미연결";
  return {
    phase: health.level === "ready" ? "ready" : health.level === "error" ? "error" : "partial",
    missing: health.missing,
    headerText: health.level === "ready" ? "AI 연결 · 준비됨" : `AI 연결 · 미연결 ${health.missing.length}`,
    title: health.title,
    sidebarText: health.level === "ready" ? "기획 AI 연결됨 · 모두 준비됨" : `${planningText}${countText}`,
    checklist: {
      planning: state.planning ? "ready" : "missing",
      storyboard: state.storyboard ? "ready" : "missing",
      video: state.video ? "ready" : "missing",
      youtube: state.youtube ? "ready" : "missing",
    },
  };
}

// Badge for the Codex card. The bootstrap's planning capability counts even before an explicit check (review U-05).
export function codexBadge(
  status: string | undefined,
  planningReady: boolean,
  apiMode: boolean,
): { text: string; tone: "ok" | "warn" | "error" } {
  if (apiMode) return { text: "API 모드", tone: "warn" };
  if (status === "ready") return { text: "연결됨", tone: "ok" };
  if (status === "error") return { text: "확인 실패", tone: "error" };
  if (status === "login_required") return { text: "로그인 필요", tone: "warn" };
  if (status === "unavailable") return { text: "연결 도구 필요", tone: "warn" };
  if (planningReady) return { text: "연결됨", tone: "ok" };
  return { text: "확인 전", tone: "warn" };
}

export type ReferenceKind = "mine" | "search" | "popular";
export type ReferenceVideo = {
  id: string;
  title: string;
  channelTitle?: string;
  publishedAt?: string | null;
  views?: number | null;
  likes?: number | null;
  url: string;
  averageViewPercent?: number;
};
export type ReferenceCard = {
  url: string;
  title: string;
  text: string;
  kind: ReferenceKind;
};

export function countText(value: number | null | undefined): string {
  return typeof value === "number" ? value.toLocaleString("ko-KR") : "-";
}

// Builds the attachment for the planning chat. Every field is bounded before composing,
// so the card never needs to cut itself silently.
export function referenceText(
  video: ReferenceVideo,
  kind: ReferenceKind,
): string {
  const title = video.title.slice(0, 200);
  const channel = (video.channelTitle || "-").slice(0, 100);
  const lines = [
    `제목: ${title}`,
    `채널: ${channel}`,
    `게시: ${video.publishedAt ? video.publishedAt.slice(0, 10) : "-"}`,
    `조회수: ${countText(video.views)}`,
  ];
  if (typeof video.averageViewPercent === "number")
    lines.push(`평균 시청 비율: ${video.averageViewPercent.toFixed(1)}%`);
  if (kind !== "mine") lines.push(`좋아요: ${countText(video.likes)}`);
  lines.push(`링크: ${video.url}`);
  return lines.join("\n").slice(0, REFERENCE_LIMIT);
}

export function addReference(
  list: ReferenceCard[],
  card: ReferenceCard,
): { list: ReferenceCard[]; notice: string } {
  if (list.some((item) => item.url === card.url))
    return { list, notice: "이미 첨부한 영상이에요." };
  if (list.length >= REFERENCE_MAX_ITEMS)
    return {
      list,
      notice: `유튜브 참고는 최대 ${REFERENCE_MAX_ITEMS}개까지 첨부할 수 있어요. 하나를 빼고 다시 넣어 주세요.`,
    };
  return { list: [...list, card], notice: "기획 채팅에 넣었어요. 다음 메시지에 함께 보냅니다." };
}

export function estimateLabel(usd: number): string {
  return `약 $${usd.toFixed(2)}`;
}

export type FalModelRate = { id: string; ratePerSecond: Record<string, number> };

export function clientEstimate(
  models: FalModelRate[],
  model: string,
  resolution: string | null,
  seconds: number,
): number | null {
  const found = models.find((item) => item.id === model);
  if (!found) return null;
  const rate = found.ratePerSecond[resolution ?? "*"];
  if (typeof rate !== "number") return null;
  return Math.round(rate * seconds * 10000) / 10000;
}

export function isModelRejection(code?: string | null): boolean {
  return code === "model_rejected";
}

export function modelOptionLabel(
  models: { id: string; label: string; isDefault: boolean }[],
  defaultId: string | null,
  saved = "",
): { value: string; label: string }[] {
  const defaultLabel = models.find((item) => item.id === defaultId)?.label || defaultId || "확인 중";
  const options = [
    { value: "", label: `계정 기본값 (현재: ${defaultLabel})` },
    ...models.map((item) => ({ value: item.id, label: item.label })),
  ];
  // A saved model missing from the live list stays visible, so the select never shows a different model (review U-02).
  if (saved && !models.some((item) => item.id === saved))
    options.push({ value: saved, label: `저장된 모델(목록에 없음): ${saved}` });
  return options;
}
