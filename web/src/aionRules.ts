import type { Scene, Style } from "./types";

// Mirrors the server limits in studio/channel_setup.py and studio/scene_split.py.
export const MAP_CHUNK_CHARS = 12000;
export const SEGMENT_OVERHEAD = 16;
export const SELECTION_LIMIT = 60000;
export const TOTAL_LIMIT = 150000;
export const MAX_MAP_CALLS = 12;

const POSITIONS: Record<string, string> = {
  top: "상단",
  center: "가운데",
  bottom: "하단",
};

/** "나의 새 영상 · 10월 26일", then " 2", " 3" when the same name exists. */
export function newProjectTitle(existing: string[], now: Date): string {
  const base = `나의 새 영상 · ${now.getMonth() + 1}월 ${now.getDate()}일`;
  const names = new Set(existing);
  if (!names.has(base)) return base;
  for (let n = 2; ; n++) {
    const candidate = `${base} ${n}`;
    if (!names.has(candidate)) return candidate;
  }
}

export function projectDateLabel(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return `${date.getMonth() + 1}월 ${date.getDate()}일`;
}

/** True only for the untouched default scene a new project starts with. */
export function isPristineScene(scene: Scene): boolean {
  return (
    scene.title === "새 장면" &&
    !scene.script.trim() &&
    !(scene.speaker || "").trim() &&
    !(scene.description || "").trim() &&
    !(scene.shotPrompt || "").trim() &&
    !scene.videoAssetId &&
    !scene.voiceAssetId &&
    !scene.imageAssetId &&
    !scene.storyboards.length &&
    !scene.captions.length
  );
}

/** Included scenes that have neither a filmed clip nor a storyboard image. Index is the position in the full list. */
export function renderBlockers(
  scenes: Scene[],
): { index: number; scene: Scene }[] {
  return scenes
    .map((scene, index) => ({ index, scene }))
    .filter(
      ({ scene }) => scene.included && !scene.videoAssetId && !scene.imageAssetId,
    );
}

/**
 * Number of map calls the server will make for these files: small files share a
 * chunk, long files are split. Mirrors pack_segments in studio/channel_setup.py
 * (first-fit-decreasing; name length counted by code points, as Python len() does).
 */
export function packedChunkCount(
  files: { relPath: string; chars: number }[],
): number {
  const costs: number[] = [];
  for (const file of files) {
    const nameLength = Array.from(file.relPath).length;
    const budget = Math.max(
      1,
      MAP_CHUNK_CHARS - nameLength - SEGMENT_OVERHEAD,
    );
    let start = 0;
    while (start < file.chars) {
      const body = Math.min(budget, file.chars - start);
      costs.push(nameLength + body + SEGMENT_OVERHEAD);
      start += body;
    }
  }
  const order = costs
    .map((_, index) => index)
    .sort((a, b) => costs[b] - costs[a] || a - b);
  const bins: number[] = [];
  for (const index of order) {
    const cost = costs[index];
    const bin = bins.findIndex((used) => used + cost <= MAP_CHUNK_CHARS);
    if (bin >= 0) bins[bin] += cost;
    else bins.push(cost);
  }
  return bins.length;
}

export function estimateAnalysis(files: { relPath: string; chars: number }[]): {
  chars: number;
  mapCalls: number;
  requests: number;
  problem: string | null;
} {
  const chars = files.reduce((sum, file) => sum + file.chars, 0);
  const mapCalls = packedChunkCount(files);
  const requests = mapCalls + 1;
  let problem: string | null = null;
  if (!files.length) problem = "분석할 파일을 선택해 주세요.";
  else if (chars > TOTAL_LIMIT)
    problem = `선택한 글자 수가 ${TOTAL_LIMIT.toLocaleString("ko-KR")}자를 넘습니다. 파일을 줄여 주세요.`;
  else if (mapCalls > MAX_MAP_CALLS)
    problem = `AI 분석 요청이 ${mapCalls}회로 최대 ${MAX_MAP_CALLS}회를 넘습니다. 파일을 줄여 주세요.`;
  return { chars, mapCalls, requests, problem };
}

/** Human-readable caption values from a style candidate's explicit settings. */
export function settingsSummary(settings: Partial<Style>): string[] {
  const parts: string[] = [];
  if (settings.captionColor) parts.push(`자막 색 ${settings.captionColor}`);
  if (settings.captionPosition && POSITIONS[settings.captionPosition])
    parts.push(`위치 ${POSITIONS[settings.captionPosition]}`);
  if (settings.fontSize !== undefined) parts.push(`글자 크기 ${settings.fontSize}`);
  if (settings.stroke !== undefined) parts.push(`외곽선 ${settings.stroke}`);
  return parts;
}

export function draftMismatch(
  draft: { documentId: string } | null | undefined,
  briefId: string | undefined,
): boolean {
  return !!draft && draft.documentId !== (briefId || "");
}
