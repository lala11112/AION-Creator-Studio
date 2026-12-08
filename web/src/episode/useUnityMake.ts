import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Job } from "../types";
import { UNITY_STOPPED, type UnityAsk, type UnityOptions } from "./unityRules";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const FAILED = "유니티가 프로젝트를 만들지 못했어요.";

/** How far the making of a project is. */
export type UnityJob = { fraction: number; message: string };

/** "새 유니티 프로젝트": whether this PC can make one (the Unity CLI is there), what it offers, and the one job that
 *  makes a project (studio/unity_cli.py). The engine connects the new game as the series in use; `create` answers with
 *  its folder so the screen can read home again. */
export function useUnityMake() {
  const [available, setAvailable] = useState(false);
  const [job, setJob] = useState<UnityJob | null>(null);
  const running = useRef<string | null>(null);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    // From files alone: no process is started until the form is opened.
    api<{ available: boolean }>("/api/unity").then((s) => alive.current && setAvailable(!!s.available), () => undefined);
    return () => {
      alive.current = false;
    };
  }, []);

  const options = useCallback(() => api<UnityOptions>("/api/unity/options"), []);

  /** Make the project and wait for it. Resolves with the new game's folder; a refusal, a failure or a stop is thrown. */
  const create = useCallback(async (ask: UnityAsk): Promise<string> => {
    if (running.current) throw new Error("유니티 프로젝트를 만드는 중이에요. 끝난 뒤에 눌러 주세요.");
    running.current = "";
    setJob({ fraction: 0, message: "유니티 프로젝트를 준비하는 중…" });
    try {
      let made = (await api<{ job: Job }>("/api/unity/create", "POST", ask)).job;
      running.current = made.id;
      while (made.status === "queued" || made.status === "running") {
        await wait(700);
        made = await api<Job>(`/api/jobs/${encodeURIComponent(made.id)}`);
        if (alive.current) setJob({ fraction: made.progress, message: made.message });
      }
      if (made.status === "cancelled") throw new Error(UNITY_STOPPED);
      const path = (made.result as { path?: string } | undefined)?.path;
      if (made.status !== "succeeded" || !path) throw new Error(made.error || FAILED);
      return path;
    } finally {
      running.current = null;
      if (alive.current) setJob(null);
    }
  }, []);

  /** Ask the running job to stop; `create` then throws that it was stopped. */
  const stop = useCallback(() => {
    const id = running.current;
    if (id) void api(`/api/jobs/${encodeURIComponent(id)}/cancel`, "POST", {}).catch(() => undefined);
  }, []);

  return { available, job, options, create, stop };
}
