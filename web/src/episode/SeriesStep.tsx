import { useEffect, useState } from "react";
import { api } from "../api";
import type { Summary } from "../types";
import type { EpisodeContext } from "./EpisodeApp";
import EpisodeShelf from "./EpisodeShelf";
import { episodeOf, firstOpenStep } from "./episodeSteps";
import type { SeriesOverview } from "./episodeTypes";
import Mascot, { type Mood } from "./Mascot";
import { activeSeries, episodeStage, episodesOf, materialsLine, seriesSummary } from "./seriesRules";
import Bubble from "./ui/Bubble";
import Disclosure from "./ui/Disclosure";
import { Arrow, MascotScene, Mini } from "./ui/StepHero";

/** How one episode gets made, shown until the first episode exists. */
const HOW: { mood: Mood; title: string; text: string }[] = [
  { mood: "idea", title: "주제와 대본", text: "AI가 써 주고, 내가 고쳐요" },
  { mood: "phone", title: "촬영과 녹음", text: "어디서 찍든 파일만 넣어요" },
  { mood: "popcorn", title: "MP4 완성", text: "자막까지 넣어 한 편으로" },
];

/** Home: the series in use, one way forward (continue, or a new episode), and its earlier episodes as cards.
 *  Switching series and their settings live in the header menu; a game's status waits in a fold. */
export default function SeriesStep({ context }: { context: EpisodeContext }) {
  const [overview, setOverview] = useState<SeriesOverview | null>(null);
  const [episodes, setEpisodes] = useState<Summary[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const state = context.series;
  const series = activeSeries(state);
  useEffect(() => {
    if (!series) return;
    api<SeriesOverview>("/api/series").then(setOverview).catch((e) => setError((e as Error).message));
  }, [context.seriesVersion, series?.id]);
  useEffect(() => {
    api<{ projects: Summary[] }>("/api/projects").then((r) => setEpisodes(r.projects)).catch(() => setEpisodes([]));
  }, [context.project?.id, series?.id]);
  if (!series) return null;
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

  const info = overview?.context?.series?.id === series.id ? overview.context : null;
  const gameMode = !!series.gameProjectPath;
  const lines = gameMode && info ? seriesSummary(info.game.status) : [];
  const own = episodesOf(episodes ?? [], state, series.id);
  const current = episodeOf(context.project).topic;
  const currentSummary = own.find((p) => p.id === context.project?.id);
  // An unfinished episode is the main way forward; a new one is a deliberate choice.
  const unfinished = !!currentSummary && !episodeStage(currentSummary).finished;
  const currentTitle = current?.title ?? currentSummary?.title ?? "";
  function next() {
    if (unfinished && !window.confirm(`새 편을 만들어요. 지금 편${current ? ` «${current.title}»` : ""}은 아래 '지난 편'에서 언제든 다시 열 수 있어요.`)) return;
    void run(context.createProject);
  }
  const say = context.flash ?? (unfinished ? `«${currentTitle}» 만들던 중이었어요. 이어서 할까요?`
    : own.length ? "오늘은 어떤 편을 만들까요?" : "첫 편을 만들어 볼까요? 주제만 정하면 제가 도울게요.");
  const materials = info?.materials;
  return (
    <main className="ep-page ep-home">
      <section className="ep-card ep-homehero">
        <button className="ep-icon-btn ep-homehero-gear" aria-label="시리즈 설정" title="시리즈 설정" onClick={() => context.editSeries(series)}>⚙</button>
        {/* Pointing is mirrored so the finger points at the buttons. */}
        <MascotScene mood={error ? "sorry" : context.flash ? "celebrate" : unfinished ? "pointing" : own.length ? "tada" : "hello"} size={180} flip={!error && !context.flash && unfinished} />
        <span className="ep-homehero-side" aria-hidden><Mascot mood={own.length ? "laptop" : "reel"} height={150} /></span>
        <div className="ep-homehero-body">
          <span className="ep-eyebrow">{gameMode ? "🎮 게임 시리즈" : "🎬 시리즈"}</span>
          <h1>{series.name}</h1>
          <Bubble text={say} />
          <div className="ep-row">
            {unfinished && (
              <button className="ep-btn big cta" disabled={busy} onClick={() => context.go(firstOpenStep(context.project))}>이어서 만들기 <Arrow /></button>
            )}
            <button className={`ep-btn${unfinished ? " ghost" : " big cta"}`} disabled={busy} onClick={next}>
              {own.length ? "새 편 만들기" : "첫 편 만들기"} {!unfinished && <Arrow />}
            </button>
            {currentSummary && !unfinished && (
              <button className="ep-btn ghost" disabled={busy} onClick={() => context.go(firstOpenStep(context.project))}>방금 편 다시 열기</button>
            )}
          </div>
          {materials?.available && <span className="ep-chip quiet" title={`${series.materialsPath}\n${materialsLine(materials)}`}>📁 자료 {materials.total}개</span>}
        </div>
      </section>
      {error && <div className="ep-error" role="alert">{error}</div>}
      {info?.warnings.map((w) => (
        <p key={w} className="ep-warning">
          <Mini mood="oops" height={44} /><span className="ep-spacer">{w}</span>
          <button className="ep-link" onClick={() => context.editSeries(series)}>시리즈 설정 열기</button>
        </p>
      ))}
      {!series.materialsPath && (
        <section className="ep-panel ep-tip">
          <Mini mood="megaphone" height={60} />
          <p>다른 컴퓨터나 휴대폰에서 찍은 파일을 쓰려면 자료 폴더를 연결해요.</p>
          <button className="ep-btn ghost" onClick={() => context.editSeries(series)}>자료 폴더 연결</button>
        </section>
      )}
      {episodes !== null && own.length === 0 && (
        <ol className="ep-how" aria-label="한 편이 만들어지는 순서">
          {HOW.map((h, i) => (
            <li key={h.title}>
              <Mini mood={h.mood} height={78} />
              <span><strong>{i + 1}. {h.title}</strong><small>{h.text}</small></span>
            </li>
          ))}
        </ol>
      )}
      <EpisodeShelf episodes={own} currentId={context.project?.id ?? null} busy={busy}
        onOpen={(p) => (p.id === context.project?.id ? context.go(firstOpenStep(context.project)) : void run(() => context.openProject(p.id)))} />
      {gameMode && info && (
        <Disclosure title="게임 상태" hint="지금까지 만든 것 · 최근 작업" open={context.expert}>
          {lines.length ? <ul className="ep-facts">{lines.map((l) => <li key={l}>{l}</li>)}</ul> : <p className="ep-muted">게임 상태를 아직 못 읽었어요.</p>}
          {info.game.recentCommits.length ? <p className="ep-muted">최근 작업: {info.game.recentCommits[0].replace(/^\w+\s/, "")}</p> : null}
        </Disclosure>
      )}
    </main>
  );
}
