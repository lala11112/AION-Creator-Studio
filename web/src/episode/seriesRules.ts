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
