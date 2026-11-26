import type { Summary } from "../types";

/** Where one episode stands, in the series screen's episode list. */
export function episodeStage(summary: Summary): { label: string; finished: boolean } {
  const episode = summary.episode;
  if (summary.exportCount) return { label: `완성 영상 ${summary.exportCount}개`, finished: true };
  if (!episode?.topic) return { label: "주제 고르는 중", finished: false };
  if (!episode.recipe) return { label: "레시피 정하는 중", finished: false };
  if (!episode.confirmed) return { label: "대본·화면 쓰는 중", finished: false };
  return { label: "제작·목소리 단계", finished: false };
}

/** First three readable lines of the game's status document for the series card. */
export function seriesSummary(status: string, count = 3, width = 90): string[] {
  return status
    .split(/\r?\n/)
    .map((line) =>
      line
        .replace(/^\s*[-*]\s+/, "")
        .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
        .replace(/`/g, "")
        .trim(),
    )
    .filter((line) => line && !line.startsWith("#"))
    .slice(0, count)
    .map((line) => (line.length > width ? line.slice(0, width - 1) + "…" : line));
}
