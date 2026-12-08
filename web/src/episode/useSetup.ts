import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Job } from "../types";
import { SETUP_COPY, itemOf, type SetupRun, type SetupState, type ToolId } from "./setupRules";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
/** How long a sign-in is waited for before the screen stops asking by itself. */
const LOGIN_WAIT = 5 * 60 * 1000;
const STOPPED = Symbol("stopped");

/** 준비물: the state of the programs this app needs, and one press that installs a missing one and (for an AI) opens
 *  its sign-in and waits until it is in. Only one thing runs at a time; `stop` ends the waiting, and an install that
 *  is running is told to stop too. Closing the screen leaves a running install alone: `look` picks it up again. */
export function useSetup(onState?: (state: SetupState) => void) {
  const [state, setState] = useState<SetupState | null>(null);
  const [run, setRun] = useState<SetupRun | null>(null);
  const [error, setError] = useState<{ tool: ToolId | null; text: string } | null>(null);
  const [looking, setLooking] = useState(false);
  /** The AI the engine made the main one while this screen was open (an answer names it once). */
  const [adopted, setAdopted] = useState<ToolId | null>(null);
  // Each start gets a number; a stop (or closing the screen) moves on, and the loops of an older number end.
  const turn = useRef(0);
  const told = useRef(onState);
  useEffect(() => {
    told.current = onState;
  }, [onState]);
  useEffect(() => () => {
    turn.current += 1;
  }, []);

  const keep = useCallback((next: SetupState) => {
    setState(next);
    if (next.adopted) setAdopted(next.adopted);
    told.current?.(next);
    return next;
  }, []);
  const read = useCallback(() => api<SetupState>("/api/setup").then(keep), [keep]);
  const check = useCallback((body: { tool?: ToolId; scope?: "used" } = {}) => api<SetupState>("/api/setup/check", "POST", body).then(keep), [keep]);

  async function install(tool: ToolId, mine: number, jobId: string | null): Promise<SetupState> {
    setRun({ tool, phase: "install", fraction: 0, message: "" });
    let job = jobId ? await api<Job>(`/api/jobs/${encodeURIComponent(jobId)}`) : (await api<{ job: Job }>("/api/setup/install", "POST", { tool })).job;
    while (job.status === "queued" || job.status === "running") {
      await wait(700);
      if (turn.current !== mine) throw STOPPED;
      job = await api<Job>(`/api/jobs/${encodeURIComponent(job.id)}`);
      setRun({ tool, phase: "install", fraction: job.progress, message: job.message });
    }
    if (job.status === "cancelled") throw STOPPED;
    if (job.status !== "succeeded") throw new Error(job.error || SETUP_COPY.failed);
    return read();
  }

  async function login(tool: ToolId, mine: number): Promise<SetupState> {
    await api("/api/setup/login", "POST", { tool });
    setRun({ tool, phase: "login", fraction: 0, message: "" });
    const until = Date.now() + LOGIN_WAIT;
    while (Date.now() < until) {
      await wait(3000);
      if (turn.current !== mine) throw STOPPED;
      const next = await check({ tool });
      if (itemOf(next, tool)?.status === "ready") return next;
    }
    throw new Error(SETUP_COPY.loginLate);
  }

  /** Set up these tools one after another: install what is missing, then sign in an AI. True when all are ready. */
  async function start(tools: ToolId[], from?: SetupState | null): Promise<boolean> {
    const mine = ++turn.current;
    setError(null);
    let at: ToolId | null = null;
    try {
      let now = from ?? (await read());
      for (const tool of tools) {
        at = tool;
        let item = itemOf(now, tool);
        if (!item) continue;
        if (item.status === "install" || item.jobId) {
          now = await install(tool, mine, item.jobId);
          item = itemOf(now, tool);
        }
        if (item?.ai && item.status !== "ready") now = await login(tool, mine);
      }
      return tools.every((tool) => itemOf(now, tool)?.status === "ready");
    } catch (e) {
      if (e !== STOPPED && turn.current === mine) setError({ tool: at, text: (e as Error).message });
      return false;
    } finally {
      if (turn.current === mine) setRun(null);
    }
  }

  /** Stop waiting. An install that is running is asked to stop; a sign-in window stays open for the user to close. */
  function stop() {
    const was = run;
    turn.current += 1;
    setRun(null);
    const jobId = was?.phase === "install" ? itemOf(state, was.tool)?.jobId : null;
    if (was?.phase === "install")
      void api<SetupState>("/api/setup").then((now) => {
        const id = itemOf(now, was.tool)?.jobId ?? jobId;
        return id ? api(`/api/jobs/${encodeURIComponent(id)}/cancel`, "POST", {}) : undefined;
      }).catch(() => undefined).finally(() => void read().catch(() => undefined));
  }

  /** Look again at everything (this asks each AI's own login check) and follow an install that is already running. */
  async function look(): Promise<SetupState | null> {
    setLooking(true);
    setError(null);
    try {
      const quick = await read();
      const running = quick.items.find((item) => item.jobId);
      if (running) {
        void start([running.id], quick);
        return quick;
      }
      return await check();
    } catch (e) {
      setError({ tool: null, text: (e as Error).message });
      return null;
    } finally {
      setLooking(false);
    }
  }

  return { state, run, error, looking, adopted, read, check, look, start, stop };
}
export type Setup = ReturnType<typeof useSetup>;
