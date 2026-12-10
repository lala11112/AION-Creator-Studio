import { useEffect, useState } from "react";
import { api } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import type { VoiceLine } from "./episodeTypes";
import LineCard, { type CardMode } from "./LineCard";
import LineScreen from "./LineScreen";
import { allLines, endAction, keyAction, previousInScene, type ScriptLine } from "./lineRules";
import { StageSay } from "../stage/WorkStage";
import StepHero, { Arrow, SORRY } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";
import { prepPending } from "./prepRules";
import { isGameSeries } from "./seriesRules";
import { useLineEdits } from "./useLineEdits";

/** The lines view: opened from the outline only when the user wants to read the script. One line at a time; the
 *  dark button is always [다음 줄], so a line nobody touches stays as it is. Opening it starts nothing. */
export default function LinesStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const job = useEpisodeJob(context);
  const gameMode = isGameSeries(context.currentSeries);
  const [lines, setLines] = useState<ScriptLine[] | null>(null);
  const [index, setIndex] = useState(0);      // lines.length is the end card
  const [mode, setMode] = useState<CardMode>("view");
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    api<{ lines: VoiceLine[] }>(`/api/projects/${encodeURIComponent(project.id)}/voice`)
      .then((voice) => setLines(allLines(project, voice.lines)))
      .catch((e) => setLoadError((e as Error).message));
  }, [project.id]);

  const edits = useLineEdits(context, lines ?? [], ({ lines: next, key, op, undone }) => {
    setLines(next);
    const at = key ? next.findIndex((l) => l.key === key) : -1;
    // A line taken out leaves the next one in its place (the one before, at the very end); undoing an insert
    // goes back to the line it was put under.
    setIndex(at >= 0 ? at : Math.max(0, Math.min(index - (undone && op.op === "remove" ? 1 : 0), next.length - 1)));
  });

  const total = lines?.length ?? 0;
  const atEnd = total > 0 && index >= total;
  const line = lines && !atEnd ? lines[index] : null;
  const end = endAction(!!episodeOf(project).confirmedAt, gameMode, prepPending(context.currentSeries, episodeOf(project)));

  function move(to: number) {
    edits.settle();
    setMode("view");
    setIndex(Math.max(0, Math.min(to, total)));
  }
  async function finish() {
    if (end.go === "outline") return context.go("outline");
    if (prepPending(context.currentSeries, episodeOf(project))) return context.go("prep");   // as the outline does
    const updated = await job.act("episode-confirm");
    if (!updated) return;
    if (gameMode) context.autoBuild.arm();      // the same press as the outline's [이대로 만들기]
    context.go("board", updated);
  }

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (mode !== "view" || !total || e.altKey || e.ctrlKey || e.metaKey) return;
      const tag = (e.target as HTMLElement | null)?.tagName ?? "";
      if (["INPUT", "TEXTAREA", "SELECT", "VIDEO", "AUDIO"].includes(tag)) return;
      if (e.key === "Enter" && ["BUTTON", "A", "SUMMARY"].includes(tag)) return;   // a focused button presses itself
      const action = keyAction(atEnd ? "end" : "view", { key: e.key, isComposing: e.isComposing, repeat: e.repeat });
      if (action !== "next" && action !== "prev") return;
      e.preventDefault();
      move(index + (action === "next" ? 1 : -1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const back = <button className="ep-link ep-back" onClick={() => context.go("outline")}>← 줄거리로</button>;
  if (loadError || (lines && !total)) {
    return (
      <main className="ep-page narrow">
        {back}
        <StepHero compact mood={loadError ? "sorry" : "writing"} title={loadError ? "대본을 열지 못했어요" : "아직 대사가 없어요"}
          say={loadError ? SORRY : "대본이 생기면 여기서 한 줄씩 볼 수 있어요."}>
          {loadError && <div className="ep-error" role="alert">{loadError}</div>}
          <div className="ep-links"><button className="ep-link" onClick={() => context.go("script")}>자세히 고치기</button></div>
        </StepHero>
      </main>
    );
  }
  if (!lines) return <main className="ep-page narrow">{back}</main>;

  return (
    <main className="ep-page narrow">
      {back}
      {line && <StageSay mood="writing" text="대사와 그때 화면을 같이 봐요. 누르면 바로 고칠 수 있어요." />}
      {line ? (
        <LineCard project={project} lines={lines} line={line} dim={previousInScene(lines, index)} me={context.currentSeries?.creatorName || "하이작"}
          position={`${index + 1} / ${total}`} mode={mode} setMode={setMode} edits={edits} allowInsert
          screen={<LineScreen context={context} project={project} lines={lines} line={line} me={context.currentSeries?.creatorName || "하이작"} locked={edits.busy || mode !== "view"} />}
          primary={<button className="ep-btn big cta" disabled={edits.busy} onClick={() => move(index + 1)}>{index === total - 1 ? "다 봤어요" : "다음 줄"} <Arrow /></button>}
          links={(
            <>
              <button className="ep-link" disabled={index === 0} onClick={() => move(index - 1)}>← 앞 줄</button>
              <button className="ep-link" onClick={() => context.go("script")}>자세히 고치기</button>
            </>
          )} />
      ) : (
        <StepHero compact mood={job.error ? "sorry" : "thumbsup"} title="끝까지 봤어요" say={job.error ? SORRY : "끝까지 봤어요! 이대로 만들러 가요."}>
          {job.error && <div className="ep-error" role="alert">{job.error}</div>}
          <div className="ep-go">
            {/* Its own element, so the focus of [다음 줄] never lands on it, and Enter does not press it. */}
            <button key="end" className="ep-btn big cta" disabled={!!job.busy} onClick={() => void finish()}
              onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }}>{end.label} <Arrow /></button>
            {end.hint && <small className="ep-muted">{end.hint}</small>}
          </div>
          <div className="ep-links"><button className="ep-link" onClick={() => move(0)}>처음부터 다시 보기</button></div>
        </StepHero>
      )}
    </main>
  );
}
