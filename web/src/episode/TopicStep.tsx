import { useState, type CSSProperties } from "react";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import JobProgress from "./JobProgress";
import StepHero, { Arrow } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";

const WORKLOAD = { small: "가볍게", medium: "보통", large: "넉넉히" } as const;

/** Topic: ask the AI for cards and pick one, or write one line yourself. */
export default function TopicStep({ context }: { context: EpisodeContext }) {
  const episode = episodeOf(context.project);
  const job = useEpisodeJob(context);
  const [custom, setCustom] = useState("");
  const thinking = job.busy === "topic-suggest";
  const cards = episode.topicCandidates;
  const gameMode = !!context.currentSeries?.gameProjectPath;
  async function choose(body: object) {
    const updated = await job.act("topic-apply", body);
    if (updated) context.go("recipe", updated);
  }
  const say = thinking ? "시리즈와 자료를 보고 주제를 떠올리는 중이에요…"
    : cards.length ? "마음에 드는 카드를 누르면 다음으로 넘어가요." : "제가 주제를 몇 개 골라 볼까요? 아래에 한 줄로 직접 써도 돼요.";
  return (
    <main className="ep-page">
      <StepHero mood={job.error ? "sorry" : thinking ? "thinking" : "idea"} title="이번 편은 무슨 이야기인가요?" say={say}>
        {job.view ? <JobProgress job={job.view} /> : (
          <button className={`ep-btn${cards.length ? " ghost" : " big cta"}`} disabled={!!job.busy} onClick={() => job.start("topic-suggest")}>
            {cards.length ? "🎲 다른 주제 보기" : <>✨ 주제 추천받기 <Arrow /></>}
          </button>
        )}
        {job.error && <div className="ep-error" role="alert">{job.error}</div>}
      </StepHero>
      {cards.length > 0 && (
        <section className="ep-topic-grid" aria-label="주제 카드">
          {cards.map((t, i) => (
            <button key={t.id} className={`ep-topic-card${episode.topic?.id === t.id ? " chosen" : ""}`} style={{ "--i": i } as CSSProperties}
              disabled={!!job.busy} onClick={() => choose({ candidateId: t.id })}>
              <strong>{t.title}</strong>
              <span>{t.logline}</span>
              {t.workload && <span className="ep-chip quiet">{gameMode ? "작업량" : "찍을 양"} · {WORKLOAD[t.workload]}</span>}
            </button>
          ))}
        </section>
      )}
      <section className="ep-panel ep-own">
        <label className="ep-field">
          ✏️ 직접 쓰기
          <input value={custom} maxLength={120}
            placeholder={gameMode ? "예: 기둥 때문에 공격이 안 보여서 맞는 편" : "예: 노트북으로 녹화한 엑셀 수업을 5분으로 정리하는 편"}
            onChange={(e) => setCustom(e.target.value)} onKeyDown={(e) => e.key === "Enter" && custom.trim() && !job.busy && choose({ custom })} />
        </label>
        <button className="ep-btn" disabled={!custom.trim() || !!job.busy} onClick={() => choose({ custom })}>이 주제로 <Arrow /></button>
      </section>
    </main>
  );
}
