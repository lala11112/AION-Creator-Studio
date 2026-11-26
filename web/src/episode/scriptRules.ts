const SPEAKER = /^\[([^\]\n]{1,20})\]\s*$/;

/** Spoken lines in order; a line belongs to the last [speaker] above it (same rule as studio/production.py). */
export function speakerLines(script: string): { speaker: string; text: string }[] {
  const lines: { speaker: string; text: string }[] = [];
  let speaker = "";
  for (const raw of script.split(/\r?\n/)) {
    const line = raw.trim();
    const match = SPEAKER.exec(line);
    if (match) speaker = match[1].trim();
    else if (line && speaker) lines.push({ speaker, text: line });
  }
  return lines;
}

export const countLines = (script: string, speaker: string) => speakerLines(script).filter((l) => l.speaker === speaker).length;
