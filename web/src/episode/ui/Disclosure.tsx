import { useState, type ReactNode } from "react";

/** A fold for details most people never need. Closed by default; expert mode (advanced settings) opens them all. */
export default function Disclosure({ title, hint, open = false, children }: { title: string; hint?: string; open?: boolean; children: ReactNode }) {
  const [shown, setShown] = useState(open);
  return (
    <details className="ep-more" open={shown} onToggle={(e) => setShown(e.currentTarget.open)}>
      <summary>
        <span className="ep-more-icon" aria-hidden>▶</span>
        <span>{title}</span>
        {hint && <small>{hint}</small>}
      </summary>
      {shown && <div className="ep-more-body">{children}</div>}
    </details>
  );
}
