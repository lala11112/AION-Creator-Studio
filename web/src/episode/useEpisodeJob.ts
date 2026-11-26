import { useState } from "react";
import { api } from "../api";
import type { Job } from "../types";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeProject } from "./episodeTypes";
import type { JobView } from "./JobProgress";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Episode jobs (topic/recipe/draft) and instant actions, with one busy flag and one error line per screen.
 *  While a job runs, `view` carries its progress for <JobProgress>. */
export function useEpisodeJob(context: EpisodeContext) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [view, setView] = useState<JobView | null>(null);
  const path = (action: string) => `/api/projects/${encodeURIComponent(context.project!.id)}/${action}`;

  async function start(action: string, body: object = {}) {
    const projectId = context.project!.id;
    setBusy(action);
    setError("");
    setView({ action, fraction: 0, message: "", startedAt: Date.now() });
    try {
      const { job } = await api<{ job: Job }>(path(action), "POST", body);
      let state = job;
      while (state.status === "queued" || state.status === "running") {
        await wait(1000);
        state = await api<Job>(`/api/jobs/${encodeURIComponent(job.id)}`);
        const current = state;
        // The usual-time clock starts when the job really starts, not while it waits for its turn.
        setView((v) => (v ? { ...v, fraction: current.progress, message: current.message, status: current.status,
          startedAt: v.status === "queued" && current.status === "running" ? Date.now() : v.startedAt } : v));
      }
      if (state.status !== "succeeded") throw new Error(state.error || "작업을 마치지 못했어요. 다시 시도해 주세요.");
      await context.reload(projectId);
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy("");
      setView(null);
    }
  }

  /** Instant action; returns the updated project (or null on error) so callers can move on with fresh state. */
  async function act(action: string, body: object = {}): Promise<EpisodeProject | null> {
    setBusy(action);
    setError("");
    try {
      const updated = await api<EpisodeProject>(path(action), "POST", body);
      context.setProject(updated);
      return updated;
    } catch (e) {
      setError((e as Error).message);
      return null;
    } finally {
      setBusy("");
    }
  }

  return { busy, error, setError, start, act, view };
}
