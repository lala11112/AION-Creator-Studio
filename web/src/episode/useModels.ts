import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Job } from "../types";
import type { ModelListing } from "./episodeTypes";
import { looksStuck } from "./gameKitRules";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const FAILED = "3D 모델을 만들지 못했어요. 다시 눌러 주세요.";

/** How far the making of one model is (the job's own numbers). */
export type ModelRun = { fraction: number; message: string; queued: boolean };
/** The last thing that went wrong and where it is shown: "" the list, "add", "import", or a model's id. */
export type ModelsError = { at: string; text: string };

/** The 3D models of one series (studio/models3d.py): the list, the changes that answer at once (add, bring in files,
 *  release, remove) and the paid job that makes one model, followed to its end as useUnityMake follows its job.
 *  Closing the screen leaves a running job alone; opened again, the list is read every few seconds until it is done. */
export function useModels(seriesId: string) {
  const [listing, setListing] = useState<ModelListing | null>(null);
  const [error, setError] = useState<ModelsError | null>(null);
  /** The instant change in flight: "add", "import" or a model's id. */
  const [busy, setBusy] = useState("");
  const [runs, setRuns] = useState<Record<string, ModelRun>>({});
  const following = useRef(new Set<string>());
  const alive = useRef(true);
  const base = `/api/series/${encodeURIComponent(seriesId)}/models`;

  const read = useCallback(async () => {
    const next = await api<ModelListing>(base);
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

  // A model being made with no job to follow from here (the screen was closed and opened again): look again until it ends.
  const watching = !!listing?.models.some((m) => m.status === "working" && !runs[m.id] && !looksStuck(m, Date.now()));
  useEffect(() => {
    if (!watching) return;
    const timer = window.setInterval(() => void read().catch(() => undefined), 3000);
    return () => window.clearInterval(timer);
  }, [watching, read]);

  /** A change the engine answers with the new list. True when it was taken. */
  async function change(at: string, call: () => Promise<ModelListing>): Promise<boolean> {
    setBusy(at);
    setError(null);
    try {
      const next = await call();
      if (alive.current) setListing(next);
      return true;
    } catch (e) {
      if (alive.current) setError({ at, text: (e as Error).message });
      return false;
    } finally {
      if (alive.current) setBusy("");
    }
  }
  const one = (id: string, action: string) => `${base}/${encodeURIComponent(id)}/${action}`;
  const add = (spec: object) => change("add", () => api<ModelListing>(base, "POST", spec));
  const bring = (files: object) => change("import", () => api<ModelListing>(`${base}/import`, "POST", files));
  /** After a look at fal.ai: a request whose fate is unknown may be sent (and paid) again. */
  const release = (id: string) => change(id, () => api<ModelListing>(one(id, "release"), "POST", {}));
  const remove = (id: string) => change(id, () => api<ModelListing>(one(id, "remove"), "POST", {}));

  /** Make one model. `confirmUsd` is the amount its card showed, the model's own quoteUsd: the engine takes no other.
   *  This is the only call that spends money, and only a press reaches it. */
  async function make(id: string, confirmUsd: number, only?: "image") {
    if (following.current.has(id)) return;
    following.current.add(id);
    setError(null);
    setRuns((all) => ({ ...all, [id]: { fraction: 0, message: "", queued: true } }));
    let failed = "";
    try {
      // only: just the concept picture, to look at before the mesh is paid for (재료 고르기).
      let job = await api<Job>(one(id, "make"), "POST", { confirmUsd, ...(only ? { only } : {}) });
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
        // A run that failed leaves its reason on the model; the job's own is shown only when the list does not carry it.
        const next = await read().catch(() => null);
        if (failed && alive.current && !next?.models.find((m) => m.id === id)?.error) setError({ at: id, text: failed });
      }
    }
  }

  return { listing, error, busy, runs, reload, add, bring, release, remove, make };
}
export type Models = ReturnType<typeof useModels>;
