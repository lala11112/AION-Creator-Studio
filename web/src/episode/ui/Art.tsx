import { SPARKLE } from "./Backdrop";

const INK = "#2b2540";

/** Three sparkles that twinkle around a mascot. */
export function Twinkles() {
  return (
    <>
      {[0, 1, 2].map((i) => (
        <svg key={i} className="ep-twinkle" viewBox="0 0 24 24" aria-hidden>
          <path d={SPARKLE} fill="currentColor" stroke={INK} strokeWidth="1.6" strokeLinejoin="round" />
        </svg>
      ))}
    </>
  );
}
