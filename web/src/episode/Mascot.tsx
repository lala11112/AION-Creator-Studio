import { useState } from "react";

/** Haijak sticker poses in public/mascot: [file, width ÷ height]. 01–12 are the first set (NovelAI V5); 13–34 were
 *  redrawn from those with NovelAI image-to-image and cut out with tools/mascot_sticker.py (docs/mascot-stickers.md). */
const POSES = {
  hello: ["01-hello", 0.576],
  thinking: ["02-thinking", 0.797],
  fixing: ["03-fixing", 0.62],
  filming: ["04-filming", 0.605],
  recording: ["05-recording", 0.582],
  waiting: ["06-waiting", 0.778],
  check: ["07-check", 0.711],
  oops: ["08-oops", 0.873],
  rewind: ["09-rewind", 0.55],
  thumbsup: ["10-thumbsup", 0.563],
  celebrate: ["11-celebrate", 0.962],
  sleepy: ["12-sleepy", 0.808],
  idea: ["13-idea", 0.572],
  mix: ["14-mix", 0.541],
  writing: ["15-writing", 0.717],
  clapper: ["16-clapper", 0.584],
  folder: ["17-folder", 0.622],
  search: ["18-search", 0.713],
  trophy: ["19-trophy", 0.884],
  pointing: ["20-pointing", 0.584],
  laptop: ["21-laptop", 0.744],
  walk: ["22-walk", 0.539],
  run: ["23-run", 0.655],
  sorry: ["24-sorry", 0.547],
  heart: ["25-heart", 0.611],
  phone: ["26-phone", 0.575],
  megaphone: ["27-megaphone", 0.636],
  listening: ["28-listening", 0.525],
  tada: ["29-tada", 0.608],
  question: ["30-question", 0.561],
  popcorn: ["31-popcorn", 0.767],
  artist: ["32-artist", 0.622],
  reel: ["33-reel", 0.6],
  play: ["34-play", 0.644],
} as const;
export type Mood = keyof typeof POSES;
export const MOODS = Object.fromEntries(Object.entries(POSES).map(([mood, [file]]) => [mood, file])) as Record<Mood, string>;
export const mascotUrl = (mood: Mood) => `/mascot/${POSES[mood][0]}-1.png`;
export const FACE_URL = "/mascot/00-face-1.png";

/** One sticker, `height` pixels tall (its width follows the pose). It bobs gently, pops in when it appears, and
 *  hops when clicked. `flip` mirrors it, so a pointing hand can point at what sits on its right. */
export default function Mascot({ mood, size = 160, height, flip = false, still = false, className = "" }: {
  mood: Mood; size?: number; height?: number; flip?: boolean; still?: boolean; className?: string;
}) {
  const [hop, setHop] = useState(false);
  const tall = height ?? Math.round(size * 1.25);
  return (
    <img className={`ep-mascot${flip ? " flip" : ""}${still ? " still" : ""}${hop ? " hop" : ""}${className ? ` ${className}` : ""}`}
      src={mascotUrl(mood)} alt="" draggable={false} width={Math.round(tall * POSES[mood][1])} height={tall}
      onClick={() => {
        setHop(true);
        window.setTimeout(() => setHop(false), 650);
      }} />
  );
}

/** The mascot's face in a round badge, for small spots. */
export function Face({ size = 30 }: { size?: number }) {
  return <img className="ep-face" src={FACE_URL} alt="" width={size} height={size} draggable={false} />;
}
