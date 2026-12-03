import { useRef, useState } from "react";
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
  const running = useRef<string | null>(null);
  const path = (action: string) => `/api/projects/${encodeURIComponent(context.project!.id)}/${action}`;

  /** Watch a job to its end. `begin` starts it, or hands over one that already runs. */
  async function watch(action: string, begin: () => Promise<Job>, startedAt = Date.now()) {
    const projectId = context.project!.id;
    setBusy(action);
    setError("");
    setView({ action, fraction: 0, message: "", startedAt });
    try {
      const job = await begin();
      running.current = job.id;
      let state = job;
      while (state.status === "queued" || state.status === "running") {
        await wait(1000);
        state = await api<Job>(`/api/jobs/${encodeURIComponent(job.id)}`);
        const current = state;
        // The usual-time clock starts when the job really starts, not while it waits for its turn.
        setView((v) => (v ? { ...v, fraction: current.progress, message: current.message, status: current.status,
          startedAt: v.status === "queued" && current.status === "running" ? Date.now() : v.startedAt } : v));
      }
      // Stopping is the user's own doing: nothing to apologise for.
      if (state.status === "cancelled") return false;
      if (state.status !== "succeeded") throw new Error(state.error || "작업을 마치지 못했어요. 다시 시도해 주세요.");
      await context.reload(projectId);
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      running.current = null;
      setBusy("");
      setView(null);
    }
  }

  const start = (action: string, body: object = {}) =>
    watch(action, async () => (await api<{ job: Job }>(path(action), "POST", body)).job);

  /** Take over a job that is already running (started from another screen, or before the app was reopened). */
  const follow = (job: Job) => watch(job.kind, async () => job, Date.parse(job.createdAt ?? "") || Date.now());

  /** Start a job and return at once, for a screen that hands the waiting to the next one. */
  async function begin(action: string, body: object = {}): Promise<Job | null> {
    setBusy(action);
    setError("");
    try {
      return (await api<{ job: Job }>(path(action), "POST", body)).job;
    } catch (e) {
      setError((e as Error).message);
      return null;
    } finally {
      setBusy("");
    }
  }

  /** Ask the job being watched to stop. */
  const cancel = () => {
    if (running.current) void api(`/api/jobs/${encodeURIComponent(running.current)}/cancel`, "POST", {}).catch(() => undefined);
  };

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

  return { busy, error, setError, start, follow, begin, cancel, act, view };
}
