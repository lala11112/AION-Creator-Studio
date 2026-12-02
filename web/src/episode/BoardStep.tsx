import { useEffect, useRef, useState, type CSSProperties } from "react";
import { api, mediaUrl } from "../api";
import type { Job } from "../types";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeProject, FootageCut, Production, VoiceLine } from "./episodeTypes";
import JobProgress, { type JobView } from "./JobProgress";
import { STATUS_LABEL, canStart, jobScene, needsBuild, pendingDecision, recordOf, statusOf } from "./productionRules";
import { sourceLabel } from "./ScriptStep";
import { materialsLine, shotListText } from "./seriesRules";
import StepHero, { Arrow } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";
import { isVoiced } from "./voiceRules";

const KIND: Record<string, string> = {
  implement: "🛠", dev_record: "⏺", capture: "🎮", screen: "🖥", manual: "🙋", image: "📷", record: "🎙", tts: "🤖",
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const fileName = (path: string) => path.split(/[\\/]/).pop();

/** Production board. A game series: readiness, [제작 시작], live AI work and the preview decisions. Every series:
 *  the shot list of what to record on other computers or phones, with the codes their files are named after. */
export default function BoardStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const [production, setProduction] = useState<Production | null>(null);
  const [cuts, setCuts] = useState<FootageCut[]>([]);
  const [lines, setLines] = useState<VoiceLine[]>([]);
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

  const load = () => Promise.all([api<Production>(path("production")), api<{ cuts: FootageCut[] }>(path("footage")), api<{ lines: VoiceLine[] }>(path("voice"))])
    .then(([p, f, v]) => {
      setProduction(p);
      setCuts(f.cuts);
      setLines(v.lines);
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

  if (!production) {
    return (
      <main className="ep-page">
        <section className="ep-panel">{error ? <div className="ep-error" role="alert">{error}</div> : <p className="ep-muted">촬영 목록을 준비하는 중이에요…</p>}</section>
      </main>
    );
  }
  const buildScenes = project.scenes.filter(needsBuild);
  const gameWork = !!production.gameMode || buildScenes.length > 0;
  const shots = <ShotList context={context} cuts={cuts} lines={lines} production={production} primary={!gameWork} />;
  if (!gameWork) return <main className="ep-page">{shots}</main>;

  const ready = production.readiness.every((r) => r.ok);
  const running = !!job;
  const decision = running ? null : pendingDecision(project);
  const allDone = buildScenes.length > 0 && buildScenes.every((s) => ["done", "reverted"].includes(statusOf(project, s.id)));
  const total = production.board.scenes.reduce((n, s) => n + s.tasks.length, 0);
  const index = (id: string) => project.scenes.findIndex((s) => s.id === id) + 1;
  const title = running ? "AI가 게임을 고치고 있어요" : allDone ? "게임 작업이 다 끝났어요" : decision ? "확인할 장면이 있어요"
    : !buildScenes.length ? "게임 작업이 없는 편이에요" : ready ? "제작 준비가 됐어요" : "시작 전에 확인할 게 있어요";

  return (
    <main className="ep-page">
      <StepHero mood={error ? "sorry" : running ? "fixing" : decision?.record.status === "needs_check" ? "oops" : allDone ? "celebrate" : ready ? "thumbsup" : "check"} title={title}
        say={running ? "제작 중에는 유니티를 만지지 말아 주세요." : "장면마다 체크포인트 → AI 구현 → 테스트 → 커밋 → 미리보기 순서로 진행해요."}>
        {running ? (
          <>
            <JobProgress job={job.view} />
            <button className="ep-btn ghost" onClick={stop}>■ 멈추기</button>
          </>
        ) : (
          <>
            <div className="ep-ready">
              {production.readiness.map((r) => (
                <span key={r.id} className={`ep-chip${r.ok ? " on" : " bad"}`} title={r.message}>{r.ok ? "✓" : "!"} {r.message}</span>
              ))}
            </div>
            <div className="ep-row">
              <button className="ep-btn big cta" disabled={busy || !canStart(project)} onClick={start}>제작 시작 <Arrow /></button>
              <button className="ep-btn ghost" onClick={load}>↻ 다시 확인</button>
            </div>
          </>
        )}
        {error && <div className="ep-error" role="alert">{error}</div>}
      </StepHero>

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
        <div className="ep-panel ep-board-list">
          <h2>제작 보드 <small className="ep-muted">장면 {production.board.scenes.length}개 · 할 일 {total}개</small></h2>
          {production.board.scenes.map((s, i) => {
            const scene = project.scenes.find((x) => x.id === s.sceneId);
            const status = statusOf(project, s.sceneId);
            const record = recordOf(project, s.sceneId);
            return (
              <div key={s.sceneId} className="ep-board-row">
                <span className="ep-num">{i + 1}</span>
                <strong>{s.title}</strong>
                <div className="ep-row">{s.tasks.map((t) => <span key={t.id} className={`ep-chip${["record", "manual", "screen", "image"].includes(t.kind) ? " mine" : ""}`}>{KIND[t.kind]} {t.code ? `${t.code} ` : ""}{t.label}</span>)}</div>
                {scene && needsBuild(scene)
                  ? <span className={`ep-chip status-${status}`} title={record?.summary || record?.error || ""}>{STATUS_LABEL[status]}</span>
                  : <span className="ep-chip quiet">게임 작업 없음</span>}
              </div>
            );
          })}
        </div>
        <aside className="ep-card ep-mine">
          <h2>🙌 내 차례</h2>
          {production.board.mine.length ? production.board.mine.map((t) => (
            <div key={t.id} className="ep-todo"><span>{KIND[t.kind]}</span><span>{t.code ? `${t.code} · ` : ""}{t.label}</span></div>
          )) : <p className="ep-muted">내가 할 일은 없어요. AI가 다 맡아요.</p>}
        </aside>
      </section>
      {shots}
    </main>
  );
}

/** What to record elsewhere: every file cut and my lines, with their codes, what is already attached, and the
 *  materials-folder search that attaches files named after the codes. */
function ShotList({ context, cuts, lines, production, primary }: {
  context: EpisodeContext; cuts: FootageCut[]; lines: VoiceLine[]; production: Production; primary: boolean;
}) {
  const project = context.project!;
  const series = context.currentSeries;
  const job = useEpisodeJob(context);
  const [copied, setCopied] = useState("");
  const [fallback, setFallback] = useState("");
  const files = cuts.filter((c) => c.kind === "file");
  const mine = lines.filter((l) => l.mine);
  if (!primary && !files.length) return null;
  const sceneTitle = (id: string) => project.scenes.find((s) => s.id === id)?.title ?? "";
  const emptyCuts = files.filter((c) => !c.footage).length;
  const silent = mine.filter((l) => !isVoiced(l)).length;
  const total = files.length + mine.length;
  const left = emptyCuts + silent;
  const materials = production.materials;
  const searching = job.busy === "materials-match";
  async function copy() {
    const text = shotListText(series?.name ?? "", project.title,
      files.map((c) => ({ code: c.code, label: sourceLabel(c.source), scene: `${c.sceneNo ?? ""}. ${sceneTitle(c.sceneId)}`, content: c.content })),
      mine.map((l) => ({ code: l.code, text: l.text })));
    try {
      await navigator.clipboard.writeText(text);
      setFallback("");
      setCopied("복사했어요. 메신저나 메모에 붙여 넣어 찍을 컴퓨터·휴대폰으로 보내세요.");
    } catch {
      setCopied("");
      setFallback(text);  // the text box below: select all and copy by hand
    }
  }
  const actions = (
    <>
      {job.view && <JobProgress job={job.view} />}
      {job.error && <div className="ep-error" role="alert">{job.error}</div>}
      <div className="ep-row">
        {left > 0 || !primary ? (
          <button className={`ep-btn${primary ? " big cta" : ""}`} disabled={!!job.busy || !series?.materialsPath || !left} onClick={() => job.start("materials-match")}>
            {searching ? "찾는 중…" : "📁 자료 폴더에서 찾기"}
          </button>
        ) : <button className="ep-btn big cta" onClick={() => context.go("voice")}>목소리 넣으러 가기 <Arrow /></button>}
        <button className="ep-btn ghost" disabled={!total} onClick={copy}>📋 목록 복사</button>
        {primary && left > 0 && <button className="ep-btn soft" onClick={() => context.go("voice")}>목소리 단계로 →</button>}
        {!series?.materialsPath && <button className="ep-link" onClick={() => series && context.editSeries(series)}>자료 폴더 정하기</button>}
        {materials?.available && <span className="ep-chip quiet" title={`${series?.materialsPath}\n${materialsLine(materials)}`}>📁 자료 {materials.total}개</span>}
        {series?.materialsPath && materials && !materials.available && <span className="ep-chip bad">{materials.error ?? "자료 폴더를 찾지 못했어요"}</span>}
      </div>
      {copied && <p className="ep-muted" role="status">{copied}</p>}
      {fallback && (
        <label className="ep-field ep-wide">
          자동 복사가 막혔어요. 아래를 모두 선택해서 복사해 주세요.
          <textarea className="ep-copy" readOnly value={fallback} onFocus={(e) => e.currentTarget.select()} autoFocus />
        </label>
      )}
    </>
  );
  const rows = (
    <div className="ep-shot-list">
      {files.map((c, i) => (
        <div key={c.cutId} className={`ep-shot${c.footage ? " ok" : ""}`} style={{ "--i": i } as CSSProperties}>
          <span className="ep-code">{c.code}</span>
          <span className="ep-chip quiet">{sourceLabel(c.source)}</span>
          <span className="ep-shot-text"><strong>{c.sceneNo}. {sceneTitle(c.sceneId)}</strong> {c.content}</span>
          {c.footage
            ? <span className="ep-chip on" title={c.footage.path}>✓ {fileName(c.footage.path)}</span>
            : <span className="ep-chip bad">아직 없음</span>}
        </div>
      ))}
      {mine.map((l, i) => (
        <div key={l.key} className={`ep-shot${isVoiced(l) ? " ok" : ""}`} style={{ "--i": files.length + i } as CSSProperties}>
          <span className="ep-code">{l.code}</span>
          <span className="ep-chip quiet">내 대사</span>
          <span className="ep-shot-text">{l.text}</span>
          {isVoiced(l)
            ? <span className="ep-chip on">✓ {l.voice?.source === "file" ? l.voice.file ?? "파일" : "녹음됨"}</span>
            : <span className="ep-chip bad">녹음 전</span>}
        </div>
      ))}
      {!total && <p className="ep-muted">이 편에는 따로 찍을 화면이나 녹음할 대사가 없어요.</p>}
    </div>
  );
  if (!primary) {
    return (
      <section className="ep-panel ep-shots" aria-label="촬영 목록">
        <h2>📋 촬영 목록 <small className="ep-muted">직접 찍어 올 것 · {total - left}/{total} 준비됨</small></h2>
        {actions}
        {rows}
      </section>
    );
  }
  return (
    <>
      <StepHero mood={job.error ? "sorry" : searching ? "search" : left ? "clapper" : "celebrate"} title={left ? "찍어 온 파일을 모아요" : "자료가 다 모였어요!"}
        say={left ? "파일 이름을 아래 번호로 시작해서(예: S1-C1 화면.mp4) 자료 폴더에 넣어 주세요. 제가 찾아서 붙일게요."
          : "화면과 대사가 모두 준비됐어요. 이제 목소리를 확인하러 가요."}>
        <div className="ep-count" role="status">
          <span className="ep-meter"><span style={{ width: `${total ? Math.round(((total - left) / total) * 100) : 100}%` }} /></span>
          <span>{total - left}/{total} 준비됨</span>
        </div>
        {actions}
      </StepHero>
      <section className="ep-panel ep-shots" aria-label="촬영 목록">
        <h2>📋 촬영 목록 <small className="ep-muted">화면 {files.length}개 · 내 대사 {mine.length}줄</small></h2>
        {rows}
      </section>
    </>
  );
}
