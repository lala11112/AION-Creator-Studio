import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Job } from "../types";
import type { HomeHook, HomeState, SeriesOverview, TvPhase } from "./episodeTypes";
import { firstSentence, seriesWarnings, shotEnd } from "./homeRules";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const IDLE: TvPhase = { kind: "idle" };

/** The home screen's data (GET /api/home), read again whenever `key` changes, connecting a game folder, and
 *  filming the game for the TV. `h` stays null until the first answer; `error` is why an answer did not come. */
export function useHome(key: string, onConnected: (next: HomeState) => void): { h: HomeHook | null; error: string } {
  const [home, setHome] = useState<HomeState | null>(null);
  const [overview, setOverview] = useState<SeriesOverview | null>(null);
  const [error, setError] = useState("");
  const [connectError, setConnectError] = useState("");
  const [askPath, setAskPath] = useState(false);
  // The latest shoot, kept with its series: the TV of another series never shows it.
  const [shot, setShot] = useState<{ seriesId: string; phase: TvPhase; fresh: boolean } | null>(null);
  const asking = useRef(false); // between a press and the engine's answer, a second press starts nothing
  const watched = useRef<string | null>(null); // the job being followed
  // Only the newest answer counts: a slow earlier one must not undo it.
  const turn = useRef(0);
  // The series' warnings need the game's git state, so they are asked for apart: home never waits for them.
  const settle = useCallback((next: HomeState, mine: number) => {
    setHome(next);
    api<SeriesOverview>("/api/series").then((o) => mine === turn.current && setOverview(o), () => undefined);
  }, []);

  const refresh = useCallback(async () => {
    const mine = ++turn.current;
    try {
      const next = await api<HomeState>("/api/home");
      if (mine !== turn.current) return null;
      settle(next, mine);
      setError("");
      // Why an earlier connect failed is old news once home is read again (another series, or back from an episode).
      setConnectError("");
      return next;
    } catch (e) {
      if (mine === turn.current) setError((e as Error).message);
      return null;
    }
  }, [settle]);
  useEffect(() => {
    // What an earlier visit left on the TV (a refusal, a failure, the switch-on) is over; a running shoot stays.
    setShot((s) => (s?.phase.kind === "shooting" ? s : null));
    void refresh();
  }, [key, refresh]);

  /** Ask about a shoot once a second until it ends, then show its clip or why there is none. */
  const follow = useCallback(async (seriesId: string, jobId: string, hadClip: boolean) => {
    setShot({ seriesId, phase: { kind: "shooting" }, fresh: false });
    if (watched.current === jobId) return;
    watched.current = jobId;
    let end: { phase: TvPhase; fresh: boolean };
    try {
      const path = `/api/jobs/${encodeURIComponent(jobId)}`;
      let job = await api<Job>(path);
      while (job.status === "queued" || job.status === "running") {
        await wait(1000);
        job = await api<Job>(path);
      }
      if (job.status === "succeeded") await refresh();
      end = shotEnd(job, hadClip);
    } catch (e) {
      end = { phase: { kind: "failed", text: firstSentence((e as Error).message) }, fresh: false };
    }
    if (watched.current === jobId) watched.current = null;
    setShot((s) => (s?.seriesId === seriesId ? { seriesId, ...end } : s));
  }, [refresh]);
  // A shoot already running when home is read (after a reload, or back from another screen) is followed again.
  // Reading home never starts one.
  useEffect(() => {
    const game = home?.game;
    if (game?.job) void follow(game.seriesId, game.job.id, !!game.clip);
  }, [home, follow]);

  async function shoot(next = false, state: HomeState | null = home) {
    const game = state?.game;
    if (!game || asking.current) return;
    asking.current = true;
    setShot({ seriesId: game.seriesId, phase: { kind: "shooting" }, fresh: false });
    try {
      const { job } = await api<{ job: Job }>("/api/home/clip", "POST", { seriesId: game.seriesId, next });
      void follow(game.seriesId, job.id, !!game.clip);
    } catch (e) {
      setShot({ seriesId: game.seriesId, phase: { kind: "rejected", text: firstSentence((e as Error).message) }, fresh: false });
    } finally {
      asking.current = false;
    }
  }

  /** Open the Python game in its own window; a refusal (no game yet, a window already open) is thrown to the caller. */
  async function play() {
    const game = home?.game;
    if (game) await api(`/api/series/${encodeURIComponent(game.seriesId)}/play`, "POST", {});
  }

  async function connect(path?: string) {
    let folder = path;
    if (folder === undefined) {
      const choose = window.aionDesktop?.chooseFolder;
      if (!choose) return setAskPath(true);
      folder = (await choose("게임 폴더 선택")) ?? "";
      if (!folder) return;
    }
    setConnectError("");
    try {
      const next = await api<HomeState>("/api/home/connect", "POST", { path: folder });
      settle(next, ++turn.current);
      setAskPath(false);
      onConnected(next);
      // A game that has just been connected goes on the TV at once, when it can be filmed and has no clip yet.
      if (next.game?.packageOk && !next.game.clip) void shoot(false, next);
    } catch (e) {
      setConnectError((e as Error).message);
    }
  }

  const warnings = seriesWarnings(overview, home?.series.activeId ?? null);
  const mine = shot && shot.seriesId === home?.game?.seriesId ? shot : null;
  return {
    h: home ? { home, refresh, connectError, askPath, closePath: () => setAskPath(false), connect, warnings, phase: mine?.phase ?? IDLE, fresh: mine?.fresh ?? false, shoot, play } : null,
    error,
  };
}
