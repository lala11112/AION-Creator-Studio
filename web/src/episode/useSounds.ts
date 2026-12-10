import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Job } from "../types";
import type { SoundListing } from "./episodeTypes";
import type { ModelRun, ModelsError } from "./useModels";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const FAILED = "소리를 만들지 못했어요. 다시 눌러 주세요.";

/** The music and sound effects of one series (studio/sounds.py): the list and the paid job that makes one sound,
 *  followed to its end the way useModels follows a model's. */
export function useSounds(seriesId: string) {
  const [listing, setListing] = useState<SoundListing | null>(null);
  const [error, setError] = useState<ModelsError | null>(null);
  const [runs, setRuns] = useState<Record<string, ModelRun>>({});
  const following = useRef(new Set<string>());
  const alive = useRef(true);
  const base = `/api/series/${encodeURIComponent(seriesId)}/sounds`;

  const read = useCallback(async () => {
    const next = await api<SoundListing>(base);
    if (alive.current) setListing(next);
    return next;
  }, [base]);

  const reload = useCallback(() => {
    setError(null);
    read().catch((e) => alive.current && setError({ at: "", text: (e as Error).message }));
  }, [read]);

  useEffect(() => {
    alive.current = true;
    reload();
    return () => {
      alive.current = false;
    };
  }, [reload]);

  // A sound being made with no job to follow from here (the screen was closed and opened again).
  const watching = !!listing?.sounds.some((s) => s.status === "working" && !runs[s.id]);
  useEffect(() => {
    if (!watching) return;
    const timer = window.setInterval(() => void read().catch(() => undefined), 3000);
    return () => window.clearInterval(timer);
  }, [watching, read]);

  const one = (id: string, action: string) => `${base}/${encodeURIComponent(id)}/${action}`;

  /** After a look at fal.ai: a request whose fate is unknown may be sent (and paid) again. */
  async function release(id: string) {
    setError(null);
    try {
      const next = await api<SoundListing>(one(id, "release"), "POST", {});
      if (alive.current) setListing(next);
    } catch (e) {
      if (alive.current) setError({ at: id, text: (e as Error).message });
    }
  }

  /** Make one sound. `confirmUsd` is the amount its card showed (the sound's own quoteUsd): the engine takes no
   *  other. This is the only call here that spends money, and only a press reaches it. */
  async function make(id: string, confirmUsd: number) {
    if (following.current.has(id)) return;
    following.current.add(id);
    setError(null);
    setRuns((all) => ({ ...all, [id]: { fraction: 0, message: "", queued: true } }));
    let failed = "";
    try {
      let job = await api<Job>(one(id, "make"), "POST", { confirmUsd });
      void read().catch(() => undefined);
      while (job.status === "queued" || job.status === "running") {
        await wait(1000);
        if (!alive.current) return;
        job = await api<Job>(`/api/jobs/${encodeURIComponent(job.id)}`);
        const now = job;
        if (alive.current) setRuns((all) => ({ ...all, [id]: { fraction: now.progress, message: now.message, queued: now.status === "queued" } }));
      }
      if (job.status === "failed") failed = job.error || FAILED;
    } catch (e) {
      if (alive.current) setError({ at: id, text: (e as Error).message });
    } finally {
      following.current.delete(id);
      if (alive.current) {
        setRuns((all) => Object.fromEntries(Object.entries(all).filter(([key]) => key !== id)));
        const next = await read().catch(() => null);
        if (failed && alive.current && !next?.sounds.find((s) => s.id === id)?.error) setError({ at: id, text: failed });
      }
    }
  }

  return { listing, error, runs, reload, release, make, audioUrl: (id: string) => one(id, "audio") };
}
export type Sounds = ReturnType<typeof useSounds>;
