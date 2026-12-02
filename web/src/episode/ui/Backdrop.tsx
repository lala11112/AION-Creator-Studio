const INK = "#2b2540";
export const SPARKLE = "M12 1C13 8 16 11 23 12C16 13 13 16 12 23C11 16 8 13 1 12C8 11 11 8 12 1Z";

const DOODLE = {
  sparkle: <path d={SPARKLE} fill="currentColor" stroke={INK} strokeWidth="1.6" strokeLinejoin="round" />,
  ring: <circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" strokeWidth="4" />,
  play: <path d="M6 4L20 12L6 20Z" fill="currentColor" stroke={INK} strokeWidth="1.6" strokeLinejoin="round" />,
  plus: <path d="M12 3V21M3 12H21" fill="none" stroke="currentColor" strokeWidth="4.5" strokeLinecap="round" />,
  wave: <path d="M2 14C5 6 9 6 12 12S19 18 22 10" fill="none" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />,
} as const;

// Kept to the edges so nothing drifts behind the text in the middle column.
const SPOTS: { kind: keyof typeof DOODLE; x: number; y: number; size: number; delay: number; color: string }[] = [
  { kind: "sparkle", x: 4, y: 16, size: 30, delay: 0, color: "var(--sun)" },
  { kind: "ring", x: 93, y: 24, size: 26, delay: 1.2, color: "var(--pink)" },
  { kind: "play", x: 6, y: 72, size: 24, delay: 2.1, color: "var(--teal)" },
  { kind: "wave", x: 90, y: 78, size: 38, delay: 0.6, color: "var(--violet)" },
  { kind: "plus", x: 96, y: 52, size: 20, delay: 3, color: "var(--mint)" },
  { kind: "sparkle", x: 86, y: 8, size: 20, delay: 1.8, color: "var(--teal)" },
  { kind: "ring", x: 2, y: 44, size: 18, delay: 2.6, color: "var(--sky)" },
  { kind: "plus", x: 10, y: 92, size: 18, delay: 0.9, color: "var(--pink)" },
  { kind: "sparkle", x: 78, y: 94, size: 24, delay: 3.4, color: "var(--sun)" },
];

/** Paper dots, two slow colour blobs in the step's tone, and doodles floating at the edges (fewer and fainter
 *  when `calm`, so they never compete with a working screen). */
export default function Backdrop({ calm = false }: { calm?: boolean }) {
  return (
    <div className={`ep-backdrop${calm ? " calm" : ""}`} aria-hidden>
      <span className="ep-blob a" />
      <span className="ep-blob b" />
      {SPOTS.map((s, i) => (
        <svg key={i} className="ep-floaty" viewBox="0 0 24 24" width={s.size} height={s.size}
          style={{ left: `${s.x}%`, top: `${s.y}%`, color: s.color, animationDelay: `${s.delay}s`, animationDuration: `${8 + (i % 4) * 1.5}s` }}>
          {DOODLE[s.kind]}
        </svg>
      ))}
    </div>
  );
}
