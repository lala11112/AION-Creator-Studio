import { useEffect, useState } from "react";
import type { SceneTime } from "./episodeTypes";
import { mascotUrl } from "./Mascot";
import { expectedFor, formatElapsed, koreanMessage, progressTitleShown, shownFraction, timeHint } from "./progressRules";
import type { GameKind } from "./seriesRules";
import WaitGame from "./WaitGame";

/** A wait this long or longer offers the little game; a ten-second one is over before a round starts. */
const GAME_FROM_SECONDS = 40;

export type JobView = { action: string; fraction: number; message: string; startedAt: number; status?: string };

/** A moving bar for an AI wait: what is happening now, time so far and the usual time. The mascot runs along the
 *  bar (and has a coffee while the job waits for its turn). */
export default function JobProgress({ job, kind, heroTitle, sceneTime }: { job: JobView; kind?: GameKind; heroTitle?: string; sceneTime?: SceneTime | null }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);
  const expected = expectedFor(job.action, kind, sceneTime);
  const elapsed = (now - job.startedAt) / 1000;
  // A job still waiting for its turn shows that, instead of a bar that pretends to move.
  const queued = job.status === "queued";
  const fraction = queued ? 0 : shownFraction(job.fraction, elapsed, expected.seconds);
  const percent = Math.round(fraction * 100);
  return (
    <div className="ep-progress" role="progressbar" aria-label={expected.title} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
      <div className="ep-progress-head">
        {progressTitleShown(expected.title, heroTitle) ? <strong>{expected.title}</strong> : <span />}
        <span className="ep-progress-time">{formatElapsed(elapsed)}</span>
      </div>
      <div className="ep-progress-lane">
        <img className={`ep-progress-runner${queued ? " resting" : ""}`} src={mascotUrl(queued ? "waiting" : "run")} alt="" style={{ left: `${percent}%` }} />
        <div className="ep-progress-track"><div className="ep-progress-fill" style={{ width: `${percent}%` }} /></div>
      </div>
      <div className="ep-progress-foot">
        {/* The engine's own line stays on hover (review 3). */}
        <span title={job.message}>{queued ? "앞선 작업이 끝나길 기다리는 중이에요" : koreanMessage(job.message) || "시작하는 중이에요"}</span>
        <span className="ep-muted">{queued ? "차례가 되면 바로 시작해요" : timeHint(elapsed, expected.seconds, expected.label, expected.measured)}</span>
      </div>
      {/* Something to do during a long wait; it stays one quiet line until the user asks for it. */}
      {expected.seconds >= GAME_FROM_SECONDS && <WaitGame />}
    </div>
  );
}
