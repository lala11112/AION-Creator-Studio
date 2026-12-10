import { useState, type CSSProperties } from "react";
import { needsSettings } from "./aiRules";
import type { EpisodeContext } from "./EpisodeApp";
import { LONG_GAME_NOTE, VIDEO_LENGTHS, episodeOf } from "./episodeSteps";
import type { VideoLength } from "./episodeTypes";
import JobProgress from "./JobProgress";
import { redraftAsks, redraftLoss, redraftQuestion } from "./scriptRules";
import StepHero, { Arrow, SORRY } from "./ui/StepHero";
import { isGameSeries } from "./seriesRules";
import { useEpisodeJob } from "./useEpisodeJob";

const WORKLOAD = { small: "가볍게", medium: "보통", large: "넉넉히" } as const;

/** Topic: one line of what to make, then the outline is on its way. Cards are there for when nothing comes to mind. */
export default function TopicStep({ context }: { context: EpisodeContext }) {
  const episode = episodeOf(context.project);
  const job = useEpisodeJob(context);
  const [custom, setCustom] = useState(episode.topic?.custom ? episode.topic.title : "");
  const [length, setLength] = useState<VideoLength>(episode.length ?? "short");
  const thinking = job.busy === "topic-suggest";
  const cards = episode.topicCandidates;
  const gameMode = isGameSeries(context.currentSeries);

  /** Typing a topic and picking a card do the same: keep the topic and start the outline. */
  async function receive(topic: { custom: string } | { candidateId: string }) {
    const project = context.project!;
    if (project.scenes.length) {
      // The topic of an episode that has an outline changes only when the new outline arrives (a failed draft
      // must not leave a finished episode with another topic).
      if (redraftAsks(project) && !window.confirm(redraftQuestion(redraftLoss(project), !!episode.confirmedAt))) return;
      if (await job.begin("episode-draft", { replace: true, topic, length })) context.go("outline");
      return;
    }
    const updated = await job.act("topic-apply", topic);
    if (updated && (await job.begin("episode-draft", { length }))) context.go("outline", updated);
  }
  const typed = custom.trim();
  return (
    <main className="ep-page">
      <StepHero mood={job.error ? "sorry" : thinking ? "thinking" : "idea"} title="이번 편에 뭘 만들까요?"
        say={job.error ? SORRY : thinking ? "주제를 고르고 있어요. 금방 돼요!" : cards.length ? "마음에 드는 카드를 누르면 바로 시작해요!" : "이번 편엔 뭘 만들까요? 한 줄이면 충분해요!"}>
        <div className="ep-ask ep-wide">
          <input className="ep-note" aria-label="이번 편 주제" autoFocus value={custom} maxLength={120}
            placeholder={gameMode ? "예: 구르기로 적 공격 피하기" : "예: 노트북으로 녹화한 엑셀 수업을 5분으로 정리하기"}
            onChange={(e) => setCustom(e.target.value)}
            // Enter that only finishes a Hangul syllable is not a press of the button.
            onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && typed && !job.busy && receive({ custom })} />
          <button className="ep-btn big cta" disabled={!typed || !!job.busy} onClick={() => receive({ custom })}>줄거리 받기 <Arrow /></button>
        </div>
        <div className="ep-row ep-length" role="radiogroup" aria-label="영상 길이">
          <span className="ep-muted">영상 길이</span>
          {VIDEO_LENGTHS.map((choice) => (
            <button key={choice.id} type="button" role="radio" aria-checked={length === choice.id} disabled={!!job.busy}
              className={`ep-chip${length === choice.id ? " on" : ""}`} title={choice.hint} onClick={() => setLength(choice.id)}>
              {choice.label}
            </button>
          ))}
          {length === "long" && gameMode && <small className="ep-muted">{LONG_GAME_NOTE}</small>}
        </div>
        {job.view ? <JobProgress job={job.view} /> : (
          <button className="ep-link" disabled={!!job.busy} onClick={() => job.start("topic-suggest")}>
            {cards.length ? "다른 주제 보기" : "주제 추천받기"}
          </button>
        )}
        {job.error && (
          <div className="ep-error" role="alert">
            {job.error}
            {needsSettings(job.errorCode) && <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>}
          </div>
        )}
      </StepHero>
      {cards.length > 0 && (
        <section className="ep-topic-grid" aria-label="주제 카드">
          {cards.map((t, i) => (
            <button key={t.id} className={`ep-topic-card${episode.topic?.id === t.id ? " chosen" : ""}`} style={{ "--i": i } as CSSProperties}
              disabled={!!job.busy} onClick={() => receive({ candidateId: t.id })}>
              <strong>{t.title}</strong>
              <span>{t.logline}</span>
              {t.workload && <span className="ep-chip quiet">{gameMode ? "작업량" : "찍을 양"} · {WORKLOAD[t.workload]}</span>}
            </button>
          ))}
        </section>
      )}
    </main>
  );
}
