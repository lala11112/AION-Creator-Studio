import { useState } from "react";
import type { EpisodeContext } from "./EpisodeApp";
import EpisodeShelf from "./EpisodeShelf";
import type { HomeHook } from "./episodeTypes";
import { BUTTON, HOME_COPY, PY_COPY, extraLine, homeAction, tvView } from "./homeRules";
import HomeTv from "./HomeTv";
import Mascot from "./Mascot";
import { activeSeries, episodesOf } from "./seriesRules";
import { Arrow, Mini } from "./ui/StepHero";

/** Without the desktop's folder picker (a browser) the game folder is typed in. */
export function GamePathForm({ h }: { h: HomeHook }) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form className="ep-tvhome-path" onSubmit={(e) => {
      e.preventDefault();
      if (busy || !path.trim()) return;
      setBusy(true);
      void h.connect(path.trim()).finally(() => setBusy(false));
    }}>
      <input className="ep-wizard-input" autoFocus aria-label="게임 폴더 경로" value={path}
        placeholder="게임 폴더 경로를 붙여 넣어요 (예: D:\게임\내게임)" onChange={(e) => setPath(e.target.value)} />
      <button className="ep-btn ghost" disabled={busy || !path.trim()}>연결</button>
    </form>
  );
}

/** Home for a game series, and for the first run: one line, the TV with the user's game, one strong button and at
 *  most one more line. Earlier episodes wait below. Everything about series lives behind the gear. */
export default function HomeStep({ context, h, onPython }: { context: EpisodeContext; h: HomeHook; onPython: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { series: state, projects, game } = h.home;
  const action = homeAction(state, projects);
  if (action.kind === "plain") return null;
  const series = activeSeries(state);

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const press = () => run(() => (action.kind === "connect" ? h.connect() : action.kind === "new" ? context.createProject() : context.openProject(action.id)));
  function another(title: string) {
    if (window.confirm(`새 편을 만들어요. 지금 편 «${title}»은 아래 '지난 편'에서 언제든 다시 열 수 있어요.`)) void run(context.createProject);
  }

  const tv = tvView(action, game, h.phase);
  const line = extraLine({ error: error || h.connectError, folderOk: game ? game.folderOk : null, tvText: tv.text,
    resumeTitle: action.kind === "resume" ? action.title : null });
  return (
    <main className="ep-page ep-tvhome">
      <h1>{HOME_COPY.line}</h1>
      <div className="ep-tv-wrap">
        <HomeTv clip={game?.clip ?? null} text={line?.where === "tv" ? line.text : null} button={tv.button} fresh={h.fresh}
          onShoot={h.phase.kind === "shooting" ? undefined : (next) => void h.shoot(next)}
          python={game?.kind === "python"} onPlay={tv.play ? () => void run(h.play) : undefined} />
        <span className="ep-tv-pal" aria-hidden><Mascot mood={game?.clip ? "popcorn" : "hello"} height={120} /></span>
      </div>
      <button className="ep-btn big cta" autoFocus disabled={busy} onClick={() => void press()}>{BUTTON[action.kind]} <Arrow /></button>
      {action.kind === "connect" && <button className="ep-link" onClick={onPython}>{PY_COPY.link}</button>}
      {line?.where === "under" && (line.kind === "error" ? <div className="ep-error" role="alert">{line.text}</div>
        : line.kind === "folder" ? <p className="ep-tvhome-line">{line.text} <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button></p>
        : <p className="ep-tvhome-line one" title={line.text}>{line.text}</p>)}
      {h.askPath && <GamePathForm h={h} />}
      <EpisodeShelf episodes={series ? episodesOf(projects, state, series.id) : []} currentId={null} busy={busy}
        onOpen={(p) => void run(() => context.openProject(p.id))}
        lead={action.kind === "resume" && (
          <button className="ep-epcard new" disabled={busy} onClick={() => another(action.title)}>
            <Mini mood="idea" height={72} />
            <span className="ep-epcard-body"><strong>새 편 만들기</strong></span>
          </button>
        )} />
    </main>
  );
}
