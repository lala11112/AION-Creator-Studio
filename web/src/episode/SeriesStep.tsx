import { useEffect, useState } from "react";
import { api } from "../api";
import type { Summary } from "../types";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf, firstOpenStep } from "./episodeSteps";
import type { SeriesContext } from "./episodeTypes";
import Mascot from "./Mascot";
import { episodeStage, seriesSummary } from "./seriesRules";

const day = (iso: string) => new Date(iso).toLocaleDateString("ko-KR", { month: "long", day: "numeric" });

/** First screen: the series card, the main button, and earlier episodes to reopen. */
export default function SeriesStep({ context }: { context: EpisodeContext }) {
  const [series, setSeries] = useState<SeriesContext | null>(null);
  const [episodes, setEpisodes] = useState<Summary[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    api<SeriesContext>("/api/series").then(setSeries).catch((e) => setError((e as Error).message));
  }, [context.settings.gameProjectPath, context.settings.styleDocPath]);
  useEffect(() => {
    api<{ projects: Summary[] }>("/api/projects").then((r) => setEpisodes(r.projects)).catch(() => undefined);
  }, [context.project?.id]);
  const current = episodeOf(context.project).topic;
  const lines = series ? seriesSummary(series.game.status) : [];
  const currentSummary = episodes.find((p) => p.id === context.project?.id);
  // An unfinished episode is the main way forward; a new one is a deliberate choice.
  const unfinished = !!context.project && !(currentSummary && episodeStage(currentSummary).finished);
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function next() {
    if (unfinished && !window.confirm(`새 편을 만들어요. 지금 편${current ? ` «${current.title}»` : ""}은 아래 '지난 편'에서 언제든 다시 열 수 있어요.`)) return;
    void run(context.createProject);
  }
  const resume = context.project && (
    <button className={`ep-btn${unfinished ? " big" : " ghost"}`} disabled={busy} onClick={() => context.go(firstOpenStep(context.project))}>
      이어서 하기{current ? ` · ${current.title}` : ""}
    </button>
  );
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
            {unfinished && resume}
            <button className={`ep-btn${unfinished ? " ghost" : " big"}`} disabled={busy} onClick={next}>다음 편 만들기 →</button>
            {!unfinished && resume}
          </div>
        </div>
      </section>
      {episodes.length > 0 && (
        <section className="ep-card ep-episodes" aria-label="지난 편">
          <h2>지난 편</h2>
          <ul className="ep-episode-list">
            {episodes.slice(0, 12).map((p) => {
              const stage = episodeStage(p);
              return (
                <li key={p.id} className="ep-episode">
                  <span className="ep-episode-title">
                    <strong>{p.episode?.topic ?? p.title}</strong>
                    <small className="ep-muted">{stage.label} · {day(p.updatedAt)}</small>
                  </span>
                  {p.id === context.project?.id
                    ? <span className="ep-chip on">지금 편</span>
                    : <button className="ep-btn ghost" disabled={busy} onClick={() => void run(() => context.openProject(p.id))}>열기</button>}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </main>
  );
}
