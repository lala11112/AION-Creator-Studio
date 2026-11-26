import { useEffect, useState } from "react";
import { expectedFor, formatElapsed, koreanMessage, shownFraction, timeHint } from "./progressRules";

export type JobView = { action: string; fraction: number; message: string; startedAt: number; status?: string };

/** A moving bar for an AI wait: what is happening now, time so far and the usual time. */
export default function JobProgress({ job }: { job: JobView }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);
  const expected = expectedFor(job.action);
  const elapsed = (now - job.startedAt) / 1000;
  // A job still waiting for its turn shows that, instead of a bar that pretends to move.
  const queued = job.status === "queued";
  const fraction = queued ? 0 : shownFraction(job.fraction, elapsed, expected.seconds);
  return (
    <div className="ep-progress" role="progressbar" aria-label={expected.title} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(fraction * 100)}>
      <div className="ep-progress-head">
        <strong>{expected.title}</strong>
        <span className="ep-progress-time">{formatElapsed(elapsed)}</span>
      </div>
      <div className="ep-progress-track"><div className="ep-progress-fill" style={{ width: `${Math.round(fraction * 100)}%` }} /></div>
      <div className="ep-progress-foot">
        <span>{queued ? "앞선 작업이 끝나길 기다리는 중이에요" : koreanMessage(job.message) || "시작하는 중이에요"}</span>
        <span className="ep-muted">{queued ? "차례가 되면 바로 시작해요" : timeHint(elapsed, expected.seconds, expected.label)}</span>
      </div>
    </div>
  );
}
