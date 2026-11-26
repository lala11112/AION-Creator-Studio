import type { VoiceLine } from "./episodeTypes";

/** A line counts once its audio exists; a paid TTS still waiting for its result does not. */
export const isVoiced = (line: VoiceLine) => !!line.voice?.assetId && line.voice.source !== "tts_pending";

export function voiceProgress(lines: VoiceLine[]) {
  const mine = lines.filter((l) => l.mine);
  const others = lines.filter((l) => !l.mine);
  return {
    mine: { done: mine.filter(isVoiced).length, total: mine.length },
    others: { done: others.filter(isVoiced).length, total: others.length, pending: others.filter((l) => l.voice?.source === "tts_pending").length },
  };
}

/** The next line of mine still needing a take, after `fromKey` and wrapping around. */
export function nextToRecord(lines: VoiceLine[], fromKey?: string) {
  const mine = lines.filter((l) => l.mine);
  const start = fromKey ? mine.findIndex((l) => l.key === fromKey) + 1 : 0;
  const order = [...mine.slice(start), ...mine.slice(0, start)];
  return order.find((l) => !isVoiced(l) && l.key !== fromKey) ?? null;
}

export const formatUsd = (usd: number) => `$${usd.toFixed(3)}`;
