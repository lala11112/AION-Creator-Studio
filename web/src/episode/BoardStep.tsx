import { useEffect, useRef, useState } from "react";
import { api, mediaUrl } from "../api";
import type { Job } from "../types";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeProject, Production } from "./episodeTypes";
import JobProgress, { type JobView } from "./JobProgress";
import Mascot from "./Mascot";
import { STATUS_LABEL, canStart, jobScene, needsBuild, pendingDecision, recordOf, statusOf } from "./productionRules";

const KIND: Record<string, string> = {
  implement: "🛠", dev_record: "⏺", capture: "🎮", screen: "🖥", manual: "🙋", record: "🎙", tts: "🤖",
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Production board: readiness, [제작 시작], live AI work, and the preview / needs-check decisions. */
export default function BoardStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const [production, setProduction] = useState<Production | null>(null);
  const [job, setJob] = useState<{ id: string; view: JobView } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const following = useRef("");
  // The poll stops when the board unmounts; coming back mounts a new board that picks the job up again.
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const path = (action: string) => `/api/projects/${encodeURIComponent(project.id)}/${action}`;

  const load = () => api<Production>(path("production")).then((p) => {
    setProduction(p);
    if (p.job) follow(p.job.id);
  }).catch((e) => setError((e as Error).message));

  async function follow(id: string) {
    if (following.current === id) return;
    following.current = id;
    let state: Job;
    let startedAt = Date.now();
    let scene: string | null = null;
    do {
      state = await api<Job>(`/api/jobs/${encodeURIComponent(id)}`).catch(() => ({ status: "running", message: "", progress: 0 }) as Job);
      if (state.createdAt) startedAt = Date.parse(state.createdAt);
      setJob({ id, view: { action: "production-start", fraction: state.progress, message: state.message, startedAt, status: state.status } });
      // A new scene means the previous one just finished: reload so the board chips show it live.
      const now = jobScene(state.message);
      if (now && now !== scene) {
        scene = now;
        await context.reload(project.id).catch(() => null);
      }
      if (state.status === "queued" || state.status === "running") await wait(1500);
    } while (mounted.current && (state.status === "queued" || state.status === "running"));
    following.current = "";
    if (!mounted.current) return;
    setJob(null);
    if (state.status === "failed") setError(state.error || "제작이 멈췄어요.");
    await context.reload(project.id);
  }

  useEffect(() => {
    load();
  }, [project.revision]);

  async function start() {
    setBusy(true);
    setError("");
    try {
      const { job: started } = await api<{ job: Job }>(path("production-start"), "POST", {});
      follow(started.id);
    } catch (e) {
      setError((e as Error).message);
      // A refused start can still have changed records (an interrupted commit comes back as a preview to decide on).
      await context.reload(project.id).catch(() => null);
    } finally {
      setBusy(false);
    }
  }
  async function decide(sceneId: string, decision: "accept" | "redo" | "revert", then?: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      const updated = await api<EpisodeProject>(path("production-decide"), "POST", { sceneId, decision, note });
      context.setProject(updated);
      setNote("");
      if (then) await then();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function stop() {
    if (job) await api(`/api/jobs/${encodeURIComponent(job.id)}/cancel`, "POST", {}).catch(() => undefined);
  }

  if (!production) return <main className="ep-card">{error ? <div className="ep-error" role="alert">{error}</div> : <p className="ep-muted">제작 보드를 준비하는 중이에요…</p>}</main>;
  const ready = production.readiness.every((r) => r.ok);
  const running = !!job;
  const decision = running ? null : pendingDecision(project);
  const buildScenes = project.scenes.filter(needsBuild);
  const allDone = buildScenes.length > 0 && buildScenes.every((s) => ["done", "reverted"].includes(statusOf(project, s.id)));
  const total = production.board.scenes.reduce((n, s) => n + s.tasks.length, 0);
  const index = (id: string) => project.scenes.findIndex((s) => s.id === id) + 1;

  return (
    <main className="ep-board">
      <section className="ep-card ep-hero ep-board-hero">
        <Mascot mood={running ? "fixing" : decision?.record.status === "needs_check" ? "oops" : allDone ? "celebrate" : ready ? "thumbsup" : "check"} size={150} />
        <div>
          {running ? (
            <>
              <h1>AI가 게임을 고치고 있어요</h1>
              <JobProgress job={job.view} />
              <div className="ep-row">
                <span className="ep-chip bad">제작 중에는 유니티를 만지지 마세요</span>
                <span className="ep-spacer" />
                <button className="ep-btn ghost" onClick={stop}>멈추기</button>
              </div>
            </>
          ) : (
            <>
              <h1>{allDone ? "게임 작업이 다 끝났어요" : decision ? "확인할 장면이 있어요" : ready ? "제작 준비가 됐어요" : "시작 전에 확인할 게 있어요"}</h1>
              <div className="ep-ready">
                {production.readiness.map((r) => (
                  <span key={r.id} className={`ep-chip${r.ok ? " on" : " bad"}`} title={r.message}>{r.ok ? "✓" : "!"} {r.message}</span>
                ))}
              </div>
              <div className="ep-row">
                <button className="ep-btn ghost" onClick={load}>다시 확인</button>
                <button className="ep-btn big" disabled={busy || !canStart(project)} onClick={start}>제작 시작</button>
                <span className="ep-muted">장면마다 체크포인트 → AI 구현 → 테스트 → 커밋 → 미리보기 순서로 진행해요.</span>
              </div>
            </>
          )}
          {error && <div className="ep-error" role="alert">{error}</div>}
        </div>
      </section>

      {decision && (
        <section className="ep-card ep-decision">
          <h2>{index(decision.scene.id)}. {decision.scene.title} <span className="ep-chip">{STATUS_LABEL[decision.record.status]}</span></h2>
          {decision.record.status === "preview" ? (
            <>
              {decision.record.previewAssetId
                ? <video className="ep-preview" src={mediaUrl(project.id, decision.record.previewAssetId)} controls autoPlay muted loop playsInline />
                : <div className="ep-error">{decision.record.previewError || "미리보기를 찍지 못했어요. 유니티에서 직접 확인해 주세요."}</div>}
              <p className="ep-summary">{decision.record.summary}</p>
              <p className="ep-muted">
                테스트 {decision.record.tests?.passed ?? 0}개 통과 · 자동 시연 화면이에요(직접 조작 아님)
                {decision.record.recording?.path ? ` · 개발 과정 녹화: ${decision.record.recording.path}` : ""}
              </p>
              <div className="ep-row">
                <button className="ep-btn" disabled={busy} onClick={() => decide(decision.scene.id, "accept")}>이대로 찍기</button>
                <input className="ep-note" aria-label="다시 만들 때 바꿀 점" placeholder="다시 만들 때 바꿀 점 한 줄 (선택)" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
                <button className="ep-btn ghost" disabled={busy} onClick={() => decide(decision.scene.id, "redo", start)}>다시 만들기</button>
                <button className="ep-btn ghost" disabled={busy} onClick={() => decide(decision.scene.id, "revert")}>되돌리기</button>
              </div>
            </>
          ) : (
            <>
              <div className="ep-error">{decision.record.error}</div>
              {decision.record.stash && <p className="ep-muted">실패한 시도는 git stash({decision.record.stash})에 보관했고, 게임은 체크포인트 상태예요.</p>}
              <div className="ep-row">
                <input className="ep-note" aria-label="다시 시도할 때 바꿀 점" placeholder="다시 시도할 때 AI에게 줄 한 줄 (선택)" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} />
                <button className="ep-btn" disabled={busy} onClick={() => (note.trim() ? decide(decision.scene.id, "redo", start) : start())}>다시 시도</button>
                <button className="ep-btn ghost" disabled={busy} onClick={() => decide(decision.scene.id, "revert")}>이 장면 건너뛰기</button>
              </div>
            </>
          )}
        </section>
      )}

      <section className="ep-board-body">
        <div className="ep-card ep-board-list">
          <h2>제작 보드 <small className="ep-muted">장면 {production.board.scenes.length}개 · 할 일 {total}개</small></h2>
          {production.board.scenes.map((s, i) => {
            const scene = project.scenes.find((x) => x.id === s.sceneId);
            const status = statusOf(project, s.sceneId);
            const record = recordOf(project, s.sceneId);
            return (
              <div key={s.sceneId} className="ep-board-row">
                <span className="ep-num">{i + 1}</span>
                <strong>{s.title}</strong>
                <div className="ep-row">{s.tasks.map((t) => <span key={t.id} className={`ep-chip${t.kind === "record" || t.kind === "manual" ? " mine" : ""}`}>{KIND[t.kind]} {t.label}</span>)}</div>
                {scene && needsBuild(scene)
                  ? <span className={`ep-chip status-${status}`} title={record?.summary || record?.error || ""}>{STATUS_LABEL[status]}</span>
                  : <span className="ep-chip">게임 작업 없음</span>}
              </div>
            );
          })}
        </div>
        <aside className="ep-card ep-mine">
          <h2>🙌 내 차례</h2>
          {production.board.mine.length ? production.board.mine.map((t) => (
            <div key={t.id} className="ep-todo"><span>{KIND[t.kind]}</span><span>{t.label}</span></div>
          )) : <p className="ep-muted">내가 할 일은 없어요. AI가 다 맡아요.</p>}
        </aside>
      </section>
    </main>
  );
}
