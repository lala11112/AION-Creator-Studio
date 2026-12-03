import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { HomeHook, HomeState, SeriesOverview } from "./episodeTypes";
import { seriesWarnings } from "./homeRules";

/** The home screen's data (GET /api/home), read again whenever `key` changes, and connecting a game folder.
 *  `h` stays null until the first answer; `error` is why an answer did not come. */
export function useHome(key: string, onConnected: (next: HomeState) => void): { h: HomeHook | null; error: string } {
  const [home, setHome] = useState<HomeState | null>(null);
  const [overview, setOverview] = useState<SeriesOverview | null>(null);
  const [error, setError] = useState("");
  const [connectError, setConnectError] = useState("");
  const [askPath, setAskPath] = useState(false);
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
    void refresh();
  }, [key, refresh]);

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
    } catch (e) {
      setConnectError((e as Error).message);
    }
  }

  const warnings = seriesWarnings(overview, home?.series.activeId ?? null);
  return { h: home ? { home, refresh, connectError, askPath, connect, warnings } : null, error };
}
