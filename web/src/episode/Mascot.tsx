export const MOODS = {
  hello: "01-hello",
  thinking: "02-thinking",
  fixing: "03-fixing",
  filming: "04-filming",
  recording: "05-recording",
  waiting: "06-waiting",
  check: "07-check",
  oops: "08-oops",
  rewind: "09-rewind",
  thumbsup: "10-thumbsup",
  celebrate: "11-celebrate",
  sleepy: "12-sleepy",
} as const;
export type Mood = keyof typeof MOODS;

/** Haijak sticker mascot (NovelAI V5 v0 art in public/mascot). */
export default function Mascot({ mood, size = 160 }: { mood: Mood; size?: number }) {
  return <img className="ep-mascot" src={`/mascot/${MOODS[mood]}-1.png`} alt="" width={size} height={Math.round(size * 1.25)} />;
}
