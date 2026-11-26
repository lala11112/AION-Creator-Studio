import { useEffect, useState } from "react";
import { api } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf, firstOpenStep } from "./episodeSteps";
import type { SeriesContext } from "./episodeTypes";
import Mascot from "./Mascot";
import { seriesSummary } from "./seriesRules";

/** First screen: one series card and one main button. */
export default function SeriesStep({ context }: { context: EpisodeContext }) {
  const [series, setSeries] = useState<SeriesContext | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    api<SeriesContext>("/api/series").then(setSeries).catch((e) => setError((e as Error).message));
  }, [context.settings.gameProjectPath, context.settings.styleDocPath]);
  const current = episodeOf(context.project).topic;
  const lines = series ? seriesSummary(series.game.status) : [];
  async function next() {
    setBusy(true);
    try {
      await context.createProject();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="ep-series">
      <section className="ep-card ep-hero ep-series-card">
        <Mascot mood="hello" size={170} />
        <div className="ep-series-body">
          <h1>소울라이크 시리즈</h1>
          <p className="ep-muted">지금까지 만든 것</p>
          {lines.length ? <ul>{lines.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="ep-muted">게임 상태를 아직 못 읽었어요.</p>}
          {series?.game.recentCommits.length ? <p className="ep-muted">최근 작업: {series.game.recentCommits[0].replace(/^\w+\s/, "")}</p> : null}
          {series?.warnings.map((w) => (
            <p key={w} className="ep-warning">
              {w} <button className="ep-link" onClick={() => context.openSettings()}>고급 설정 열기</button>
            </p>
          ))}
          {error && <div className="ep-error" role="alert">{error}</div>}
          <div className="ep-row">
            <button className="ep-btn big" disabled={busy} onClick={next}>다음 편 만들기 →</button>
            {context.project && (
              <button className="ep-btn ghost" onClick={() => context.go(firstOpenStep(context.project))}>
                이어서 하기{current ? ` · ${current.title}` : ""}
              </button>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
