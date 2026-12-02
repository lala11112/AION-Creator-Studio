import { useState } from "react";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import JobProgress from "./JobProgress";
import Mascot from "./Mascot";
import { useEpisodeJob } from "./useEpisodeJob";

const WORKLOAD = { small: "작업량 작음", medium: "작업량 보통", large: "작업량 큼" } as const;

/** Topic cards: pick one, reroll, or write one line yourself. */
export default function TopicStep({ context }: { context: EpisodeContext }) {
  const episode = episodeOf(context.project);
  const job = useEpisodeJob(context);
  const [custom, setCustom] = useState("");
  const thinking = job.busy === "topic-suggest";
  async function choose(body: object) {
    const updated = await job.act("topic-apply", body);
    if (updated) context.go("recipe", updated);
  }
  return (
    <main className="ep-topic">
      <section className="ep-card ep-hero ep-topic-head">
        <Mascot mood={thinking ? "thinking" : "hello"} size={120} />
        <div>
          <h1>이번 편 주제를 골라요</h1>
          <p className="ep-muted">
            {thinking ? "시리즈 상황과 채널 스타일을 보고 주제를 고르는 중이에요…" : "카드를 고르거나, 다시 뽑거나, 한 줄로 직접 써요."}
          </p>
        </div>
        <span className="ep-spacer" />
        <button className="ep-btn" disabled={!!job.busy} onClick={() => job.start("topic-suggest")}>
          {episode.topicCandidates.length ? "🎲 다시 뽑기" : "주제 카드 받기"}
        </button>
      </section>
      {job.view && <JobProgress job={job.view} />}
      {job.error && <div className="ep-error" role="alert">{job.error}</div>}
      <section className="ep-topic-grid">
        {episode.topicCandidates.map((t) => (
          <button key={t.id} className={`ep-card ep-topic-card${episode.topic?.id === t.id ? " chosen" : ""}`}
            disabled={!!job.busy} onClick={() => choose({ candidateId: t.id })}>
            <strong>{t.title}</strong>
            <span>{t.logline}</span>
            {t.workload && <span className="ep-chip">{WORKLOAD[t.workload]}</span>}
          </button>
        ))}
      </section>
      <section className="ep-card ep-row">
        <label className="ep-field" style={{ flex: 1 }}>
          직접 쓰기
          <input value={custom} maxLength={120}
            placeholder={context.currentSeries?.gameProjectPath ? "예: 기둥 때문에 공격이 안 보여서 맞는 편" : "예: 노트북으로 녹화한 엑셀 수업을 5분으로 정리하는 편"}
            onChange={(e) => setCustom(e.target.value)} onKeyDown={(e) => e.key === "Enter" && custom.trim() && choose({ custom })} />
        </label>
        <button className="ep-btn ghost" disabled={!custom.trim() || !!job.busy} onClick={() => choose({ custom })}>이 주제로</button>
      </section>
    </main>
  );
}
