import { useEffect, useRef, useState } from "react";
import type { EpisodeContext } from "./EpisodeApp";
import type { Series } from "./episodeTypes";

export const seriesIcon = (series: Pick<Series, "gameProjectPath">) => (series.gameProjectPath ? "🎮" : "🎬");

/** The series in use, in the header of the home screen. Its menu switches series, makes a new one, or opens the
 *  settings of this one, so the home screen itself stays about the next episode. */
export default function SeriesMenu({ context }: { context: EpisodeContext }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    const escape = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("mousedown", away);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("mousedown", away);
      window.removeEventListener("keydown", escape);
    };
  }, [open]);
  const series = context.currentSeries;
  if (!series) return null;
  const choose = (action: () => void) => {
    setOpen(false);
    action();
  };
  return (
    <div className="ep-menu" ref={root}>
      <button className="ep-pill" aria-haspopup="menu" aria-expanded={open} aria-label={`시리즈: ${series.name}`} onClick={() => setOpen(!open)}>
        <b aria-hidden>{seriesIcon(series)}</b>
        <span>{series.name}</span>
        <b aria-hidden>▾</b>
      </button>
      {open && (
        <div className="ep-pop" role="menu" aria-label="시리즈">
          <small>시리즈 바꾸기</small>
          {context.series.items.map((s) => (
            <button key={s.id} role="menuitemradio" aria-checked={s.id === series.id}
              onClick={() => choose(() => s.id !== series.id && void context.switchSeries(s.id))}>
              <b aria-hidden>{seriesIcon(s)}</b>
              <span>{s.name}</span>
              {s.id === series.id && <b aria-hidden>✓</b>}
            </button>
          ))}
          <hr />
          <button role="menuitem" onClick={() => choose(() => context.editSeries(null))}><b aria-hidden>＋</b><span>새 시리즈 만들기</span></button>
          <button role="menuitem" onClick={() => choose(() => context.editSeries(series))}><b aria-hidden>⚙</b><span>이 시리즈 설정</span></button>
        </div>
      )}
    </div>
  );
}
