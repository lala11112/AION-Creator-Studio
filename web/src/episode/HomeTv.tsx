import { useEffect, useRef } from "react";
import type { HomeClip } from "./episodeTypes";
import { PY_COPY } from "./homeRules";

/** The home TV: the user's own game, looping without sound or controls. Without a clip it holds one line of text.
 *  `button` shoots a clip (drawn only once `onShoot` is given); with a clip, "새로 찍기" waits in the corner until
 *  the TV is hovered or focused. `fresh` plays the switch-on once, for a clip that has just arrived. A Python game
 *  (`python`) has no "새로 찍기"; while its clip plays, [▶ 해보기] (`onPlay`) sits in the button's place. */
export default function HomeTv({ clip, text, button, fresh, onShoot, python, onPlay }: {
  clip: HomeClip | null; text: string | null; button: "내 게임 찍기" | "다시 찍기" | null; fresh: boolean;
  onShoot?: (next: boolean) => void; python?: boolean; onPlay?: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const url = clip?.url;
  useEffect(() => {
    const v = video.current;
    // With the system's "reduce motion" the clip rests on its first frame.
    if (!v || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const sync = () => {
      if (document.hidden) v.pause();
      else void v.play().catch(() => undefined);
    };
    sync();
    document.addEventListener("visibilitychange", sync);
    return () => document.removeEventListener("visibilitychange", sync);
  }, [url]);
  const shoot = button && onShoot ? <button className="ep-btn ghost" onClick={() => onShoot(false)}>{button}</button>
    : onPlay ? <button className="ep-btn ghost" onClick={onPlay}>{PY_COPY.play}</button> : null;
  return (
    <div className={`ep-tv${clip ? " on" : ""}${clip && fresh ? " fresh" : ""}`}>
      {clip && <video key={clip.url} ref={video} src={clip.url} muted loop playsInline preload="auto" aria-label="내 게임" />}
      {(text || shoot) && (
        <div className="ep-tv-note">
          {text && <p>{text}</p>}
          {shoot}
        </div>
      )}
      {clip && onShoot && !python && <button className="ep-chip ep-tv-again" onClick={() => onShoot(true)}>새로 찍기</button>}
    </div>
  );
}
