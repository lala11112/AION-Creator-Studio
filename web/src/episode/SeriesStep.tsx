import { useEffect, useState } from "react";
import { api } from "../api";
import type { Summary } from "../types";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf, firstOpenStep } from "./episodeSteps";
import type { SeriesOverview } from "./episodeTypes";
import Mascot from "./Mascot";
import { activeSeries, episodeStage, episodesOf, materialsLine, seriesSummary } from "./seriesRules";

const day = (iso: string) => new Date(iso).toLocaleDateString("ko-KR", { month: "long", day: "numeric" });
const SHOWN = 12;

/** First screen: the series in use (and the others), the main button, and its earlier episodes to reopen. */
export default function SeriesStep({ context }: { context: EpisodeContext }) {
  const [overview, setOverview] = useState<SeriesOverview | null>(null);
  const [episodes, setEpisodes] = useState<Summary[]>([]);
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState("");
  const state = context.series;
  const series = activeSeries(state);
  useEffect(() => {
    if (!series) return;
    api<SeriesOverview>("/api/series").then(setOverview).catch((e) => setError((e as Error).message));
  }, [context.seriesVersion, series?.id]);
  useEffect(() => {
    api<{ projects: Summary[] }>("/api/projects").then((r) => setEpisodes(r.projects)).catch(() => undefined);
  }, [context.project?.id, series?.id]);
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

  if (!series) {
    return (
      <main className="ep-series">
        <section className="ep-card ep-hero ep-series-card">
          <Mascot mood="hello" size={170} />
          <div className="ep-series-body">
            <h1>어떤 영상을 만들까요?</h1>
            <p className="ep-series-desc">
              먼저 시리즈를 하나 만들어요. 게임 프로젝트가 없어도 돼요. 다른 컴퓨터나 휴대폰에서 찍은 영상·사진·녹음을
              자료 폴더로 가져오면, AI가 주제와 대본을 쓰고 목소리·자막을 넣어 MP4로 만들어요.
            </p>
            {error && <div className="ep-error" role="alert">{error}</div>}
            <div className="ep-row">
              <button className="ep-btn big" onClick={() => context.editSeries(null)}>시리즈 만들기 →</button>
            </div>
          </div>
        </section>
      </main>
    );
  }

  const info = overview?.context?.series?.id === series.id ? overview.context : null;
  const gameMode = !!series.gameProjectPath;
  const lines = gameMode && info ? seriesSummary(info.game.status) : [];
  const own = episodesOf(episodes, state, series.id);
  const current = episodeOf(context.project).topic;
  const currentSummary = own.find((p) => p.id === context.project?.id);
  // An unfinished episode is the main way forward; a new one is a deliberate choice.
  const unfinished = !!currentSummary && !episodeStage(currentSummary).finished;
  function next() {
    if (unfinished && !window.confirm(`새 편을 만들어요. 지금 편${current ? ` «${current.title}»` : ""}은 아래 '지난 편'에서 언제든 다시 열 수 있어요.`)) return;
    void run(context.createProject);
  }
  const resume = currentSummary && (
    <button className={`ep-btn${unfinished ? " big" : " ghost"}`} disabled={busy} onClick={() => context.go(firstOpenStep(context.project))}>
      이어서 하기{current ? ` · ${current.title}` : ""}
    </button>
  );
  const materials = materialsLine(info?.materials);
  return (
    <main className="ep-series">
      <nav className="ep-series-tabs" aria-label="시리즈">
        {state.items.map((s) => (
          <button key={s.id} className={`ep-chip${s.id === series.id ? " on" : ""}`} aria-pressed={s.id === series.id} disabled={busy}
            onClick={() => s.id !== series.id && void run(() => context.switchSeries(s.id))}>
            {s.gameProjectPath ? "🎮" : "🎬"} {s.name}
          </button>
        ))}
        <button className="ep-chip" disabled={busy} onClick={() => context.editSeries(null)}>＋ 새 시리즈</button>
      </nav>
      <section className="ep-card ep-hero ep-series-card">
        <Mascot mood="hello" size={170} />
        <div className="ep-series-body">
          <h1>{series.name}</h1>
          {series.description && <p className="ep-series-desc">{series.description}</p>}
          {gameMode && (
            <>
              <p className="ep-muted">지금까지 만든 것</p>
              {lines.length ? <ul>{lines.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="ep-muted">게임 상태를 아직 못 읽었어요.</p>}
              {info?.game.recentCommits.length ? <p className="ep-muted">최근 작업: {info.game.recentCommits[0].replace(/^\w+\s/, "")}</p> : null}
            </>
          )}
          {series.materialsPath
            // A folder that cannot be read shows up among the warnings below, with the way to fix it.
            ? info?.materials?.available && <p className="ep-muted">📁 {materials}</p>
            : (
              <p className="ep-warning">
                자료 폴더를 연결하면 다른 컴퓨터·휴대폰에서 찍은 파일을 바로 쓸 수 있어요.{" "}
                <button className="ep-link" onClick={() => context.editSeries(series)}>자료 폴더 정하기</button>
              </p>
            )}
          {info?.warnings.map((w) => (
            <p key={w} className="ep-warning">
              {w} <button className="ep-link" onClick={() => context.editSeries(series)}>시리즈 설정 열기</button>
            </p>
          ))}
          {error && <div className="ep-error" role="alert">{error}</div>}
          <div className="ep-row">
            {unfinished && resume}
            <button className={`ep-btn${unfinished ? " ghost" : " big"}`} disabled={busy} onClick={next}>다음 편 만들기 →</button>
            {!unfinished && resume}
            <span className="ep-spacer" />
            <button className="ep-btn ghost" disabled={busy} onClick={() => context.editSeries(series)}>시리즈 설정</button>
          </div>
        </div>
      </section>
      {own.length > 0 && (
        <section className="ep-card ep-episodes" aria-label="지난 편">
          <h2>지난 편 <small className="ep-muted">{own.length}편</small></h2>
          <ul className="ep-episode-list">
            {(showAll ? own : own.slice(0, SHOWN)).map((p) => {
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
          {own.length > SHOWN && !showAll && (
            <button className="ep-btn ghost" style={{ marginTop: 10 }} onClick={() => setShowAll(true)}>지난 편 {own.length}편 모두 보기</button>
          )}
        </section>
      )}
    </main>
  );
}
