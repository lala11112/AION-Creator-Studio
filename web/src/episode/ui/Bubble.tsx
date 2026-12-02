import { useEffect, useState } from "react";

/** Text that types itself out, a few characters per tick; shown whole at once under reduced motion. */
export function useTyped(text: string, step = 2, interval = 22) {
  const [count, setCount] = useState(text.length);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return setCount(text.length);
    setCount(0);
    const timer = window.setInterval(() => setCount((n) => {
      if (n >= text.length) window.clearInterval(timer);
      return Math.min(text.length, n + step);
    }), interval);
    return () => window.clearInterval(timer);
  }, [text, step, interval]);
  return text.slice(0, count);
}

/** What the mascot says: one sentence that guides the screen. The whole sentence is always in the page (for screen
 *  readers and so the bubble keeps its size); the typed copy is drawn over it. */
export default function Bubble({ text, plain = false }: { text: string; plain?: boolean }) {
  const typed = useTyped(text);
  return (
    <p className={`ep-bubble${plain ? " plain" : ""}`}>
      <span className="ep-bubble-ghost">{text}</span>
      <span className="ep-bubble-typed" aria-hidden>{typed}</span>
    </p>
  );
}
