import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Job } from "../types";
import { draftLabel, draftWaitTitle, needsSettings } from "./aiRules";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import JobProgress from "./JobProgress";
import { firstSentence, outlineRows, outlineState, primaryAction } from "./outlineRules";
import { asksPrep, prepPending } from "./prepRules";
import { redraftAsks, redraftLoss, redraftQuestion } from "./scriptRules";
import StepHero, { Arrow, SORRY } from "./ui/StepHero";
import { gameKindOf, isGameSeries } from "./seriesRules";
import { useEpisodeJob } from "./useEpisodeJob";

type DraftState = { job: Job | null; topic: { title: string } | null; error: string | null };

/** Outline: the episode as one line per scene, and one button. Everything else (asking again, the mood, the lines)
 *  is a quiet link under it. */
export default function OutlineStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const episode = episodeOf(project);
  const job = useEpisodeJob(context);
  const gameMode = isGameSeries(context.currentSeries);
  // The topic a running redraft will bring; until it arrives the stored topic is the old one.
  const [incoming, setIncoming] = useState<string | null>(null);
  const [again, setAgain] = useState(false);
  const [note, setNote] = useState("");

  // A draft started on the topic or mood screen, or before this screen was left, is picked up here. Reading
  // starts nothing.
  const asked = useRef(false);
  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    api<DraftState>(`/api/projects/${encodeURIComponent(project.id)}/draft`).then((draft) => {
      if (!draft.job) {
        // A draft that failed while this screen was not watching (started on the topic screen, or left behind).
        if (draft.error) job.setError(draft.error);
        return;
      }
      setIncoming(draft.topic?.title ?? null);
      void job.follow(draft.job);
    }).catch(() => undefined);
  }, []);

  const state = outlineState(project, job.busy === "episode-draft");
  const action = primaryAction(state, gameMode, gameKindOf(context.currentSeries), prepPending(context.currentSeries, episode));

  async function receive(body: object = {}) {
    setIncoming(null);
    setAgain(false);
    if (await job.start("episode-draft", body)) setNote("");
  }
  function receiveAgain() {
    if (redraftAsks(project) && !window.confirm(redraftQuestion(redraftLoss(project), !!episode.confirmedAt))) return;
    void receive({ replace: true, note: note.trim() });
  }
  async function press() {
    if (state === "empty") return receive();
    if (state === "confirmed") return context.go("board");
    // A Unity game first chooses what to make for these scenes (재료 고르기); its own button confirms and builds.
    if (prepPending(context.currentSeries, episode)) return context.go("prep");
    const updated = await job.act("episode-confirm");
    if (!updated) return;
    // Only this press starts the build by itself; reopening the production screen never does.
    if (gameMode) context.autoBuild.arm();
    context.go("board", updated);
  }

  const writer = draftLabel(context.settings.ai);
  const title = state === "receiving" ? (writer ? draftWaitTitle(writer) : incoming ?? episode.topic?.title ?? "줄거리")
    : state === "empty" ? "줄거리를 받아 볼까요?"
    : state === "confirmed" ? "이 줄거리로 정했어요" : gameMode ? "이 줄거리로 만들까요?" : "이 줄거리로 갈까요?";
  return (
    <main className="ep-page narrow">
      <StepHero compact mood={job.error ? "sorry" : state === "receiving" ? "laptop" : state === "confirmed" ? "thumbsup" : "writing"} title={title}
        say={job.error ? SORRY : state === "receiving" ? "AI랑 줄거리를 짜고 있어요. 금방 돼요!" : state === "empty" ? "줄거리부터 받아 볼까요?"
          : state === "confirmed" ? "줄거리가 정해졌어요. 이제 만들러 가요!" : "이렇게 짜 봤어요. 마음에 들면 바로 만들어요!"}>
        {state === "receiving" && job.view && <JobProgress job={job.view} heroTitle={title} />}
        {state === "receiving" && <button className="ep-link" onClick={job.cancel}>그만두기</button>}
        {(state === "ready" || state === "confirmed") && (
          <ol className="ep-outline ep-wide">
            {outlineRows(project).map((row) => <li key={row.id}><span className="ep-num">{row.n}</span><span>{row.title}</span></li>)}
          </ol>
        )}
        {job.error && (
          <div className="ep-error" role="alert">
            {needsSettings(job.errorCode) ? job.error : firstSentence(job.error)}
            {needsSettings(job.errorCode) && <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>}
          </div>
        )}
        {action && !again && (
          <div className="ep-go">
            <button className="ep-btn big cta" disabled={!!job.busy} onClick={press}>{action.label} <Arrow /></button>
            {action.hint && <small className="ep-muted">{action.hint}</small>}
          </div>
        )}
        {again && (
          <div className="ep-ask ep-wide">
            <input className="ep-note" aria-label="바라는 점" autoFocus value={note} maxLength={200} placeholder="바라는 점 한 줄 (비워도 돼요)"
              onChange={(e) => setNote(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.nativeEvent.isComposing) receiveAgain();
                if (e.key === "Escape") setAgain(false);
              }} />
            <button className="ep-btn" disabled={!!job.busy} onClick={receiveAgain}>다시 받기</button>
            <button className="ep-link" onClick={() => context.go("recipe")}>분위기 바꾸기</button>
            <button className="ep-link" onClick={() => setAgain(false)}>닫기</button>
          </div>
        )}
        {(state === "ready" || state === "confirmed") && !again && (
          <div className="ep-links">
            <button className="ep-link" disabled={!!job.busy} onClick={() => setAgain(true)}>다시 받기</button>
            <button className="ep-link" onClick={() => context.go("lines")}>대본 보기</button>
            {asksPrep(context.currentSeries) && episode.needs && <button className="ep-link" onClick={() => context.go("prep")}>재료 보기</button>}
          </div>
        )}
      </StepHero>
    </main>
  );
}
