import { useEffect, useRef, type ReactNode } from "react";
import Mascot, { type Mood } from "../Mascot";

/** A dialog card with the mascot peeking over its top edge. Escape closes it. */
export default function Dialog({ label, mood, wide = false, alert = false, onClose, children }: {
  label: string; mood?: Mood; wide?: boolean; alert?: boolean; onClose?: () => void; children: ReactNode;
}) {
  // The caller passes a new onClose on every render; keyed on it, a background reload would re-run the effect.
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  }, [onClose]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => e.key === "Escape" && close.current?.();
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  return (
    <div className="ep-dialog" role={alert ? "alertdialog" : "dialog"} aria-modal="true" aria-label={label}>
      <div className={`ep-dialog-box${wide ? " wide" : ""}`}>
        {mood && <span className="ep-dialog-peek" aria-hidden><Mascot mood={mood} height={130} /></span>}
        <div className="ep-card">{children}</div>
      </div>
    </div>
  );
}
