import { useEffect, useState } from "react";
import { expectedFor, formatElapsed, koreanMessage, shownFraction, timeHint } from "./progressRules";

export type JobView = { action: string; fraction: number; message: string; startedAt: number };

/** A moving bar for an AI wait: what is happening now, time so far and the usual time. */
export default function JobProgress({ job }: { job: JobView }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, []);
  const expected = expectedFor(job.action);
  const elapsed = (now - job.startedAt) / 1000;
  const fraction = shownFraction(job.fraction, elapsed, expected.seconds);
  return (
    <div className="ep-progress" role="progressbar" aria-label={expected.title} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(fraction * 100)}>
      <div className="ep-progress-head">
        <strong>{expected.title}</strong>
        <span className="ep-progress-time">{formatElapsed(elapsed)}</span>
      </div>
      <div className="ep-progress-track"><div className="ep-progress-fill" style={{ width: `${Math.round(fraction * 100)}%` }} /></div>
      <div className="ep-progress-foot">
        <span>{koreanMessage(job.message) || "시작하는 중이에요"}</span>
        <span className="ep-muted">{timeHint(elapsed, expected.seconds, expected.label)}</span>
      </div>
    </div>
  );
}
