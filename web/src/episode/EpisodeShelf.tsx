import { useState, type CSSProperties, type ReactNode } from "react";
import type { Summary } from "../types";
import { episodeStage } from "./seriesRules";
import { Mini } from "./ui/StepHero";

const day = (iso: string) => new Date(iso).toLocaleDateString("ko-KR", { month: "long", day: "numeric" });
const SHOWN = 6;

/** "지난 편": one series' episodes as cards, the first six until "모두 보기". `lead` is an extra card placed first.
 *  `currentId` marks the episode that is open ("지금 편"). Nothing is drawn while the series has no episode. */
export default function EpisodeShelf({ episodes, currentId, busy, onOpen, lead }: {
  episodes: Summary[]; currentId: string | null; busy: boolean; onOpen: (p: Summary) => void; lead?: ReactNode;
}) {
  const [showAll, setShowAll] = useState(false);
  if (!episodes.length) return null;
  return (
    <section className="ep-shelf" aria-label="지난 편">
      <div className="ep-shelf-head">
        <Mini mood="reel" height={52} />
        <h2>지난 편</h2>
        <small className="ep-muted">{episodes.length}편</small>
        <span className="ep-spacer" />
        {episodes.length > SHOWN && !showAll && <button className="ep-link" onClick={() => setShowAll(true)}>모두 보기</button>}
      </div>
      <div className="ep-shelf-grid">
        {lead}
        {(showAll ? episodes : episodes.slice(0, SHOWN)).map((p, i) => {
          const stage = episodeStage(p);
          const here = p.id === currentId;
          return (
            <button key={p.id} className={`ep-epcard${here ? " current" : ""}`} style={{ "--i": i } as CSSProperties} disabled={busy}
              aria-label={`${p.episode?.topic ?? p.title} 열기`} onClick={() => onOpen(p)}>
              <Mini mood={stage.mood} height={72} />
              <span className="ep-epcard-body">
                <span className="ep-row">
                  <small>{stage.label}{here ? "" : ` · ${day(p.updatedAt)}`}</small>
                  {here && <span className="ep-chip on">지금 편</span>}
                </span>
                <strong>{p.episode?.topic ?? p.title}</strong>
                <span className="ep-meter" aria-hidden><span style={{ width: `${Math.round(stage.progress * 100)}%` }} /></span>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
