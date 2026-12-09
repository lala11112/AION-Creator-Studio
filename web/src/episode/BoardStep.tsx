import { useEffect, useRef, useState, type CSSProperties } from "react";
import { api, mediaUrl, type ApiError } from "../api";
import type { Job } from "../types";
import { needsSettings } from "./aiRules";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeProject, FootageCut, Production, VoiceLine } from "./episodeTypes";
import JobProgress, { type JobView } from "./JobProgress";
import {
  RESUME_HINT, RESUME_LABEL, TRY_LABEL, type ToolId, acceptLabel, boardState, canResume, checkPrimary, doneNotice, isLastScene, jobScene, needsBuild,
  noticeParts, objectParticle,
  readinessProblems, recordOf, reshootChoice, rowNeedsSettings, rowTool, sceneDetails, sceneLinks, sceneListHint, showsReshootLink,
  startLabel, statusLabel, statusOf, stoppedText, toolIsReady, toolOfCode, toolOpenLabel, toolOpeningText, toolReadyText, uiNotice,
  undoLabel,
} from "./productionRules";
import { expectedFor } from "./progressRules";
import { sourceLabel } from "./ScriptStep";
import { materialsLine, shotListText } from "./seriesRules";
import Disclosure from "./ui/Disclosure";
import { StageSay } from "../stage/WorkStage";
import StepHero, { Arrow, SORRY } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";
import { isVoiced, voiceChip } from "./voiceRules";

const KIND: Record<string, string> = {
  implement: "🛠", dev_record: "⏺", capture: "🎮", screen: "🖥", manual: "🙋", image: "📷", record: "🎙", tts: "🤖",
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
/** While Unity or OBS is awaited the readiness is read again every 4 s, for 5 minutes at most (review 1). */
const TOOL_POLL_MS = 4000;
const TOOL_POLL_TICKS = 75;
/** The job (and the request) that films a scene clip again; every other job on this screen is the AI at work. */
const FILMING = "production-reshoot";
const FILMING_NOTE = `${expectedFor(FILMING).title} · 보통 ${expectedFor(FILMING).label} 걸려요`;
/** The job that takes up a stopped scene's kept attempt: the tests and the clip, without the AI. */
const RESUMING = "production-resume";
const fileName = (path: string) => path.split(/[\\/]/).pop();

/** Production. A game series shows one state at a time with one dark button: waiting, the AI at work, a scene clip
 *  to check, a stopped scene, or all made. The scene list and (for episodes with cuts to film by hand) the shot list
 *  sit in folds. The list is one line a scene (number, title, state); a row opens to its details, one row at a
 *  time, and of the readiness checks only the failed ones are shown. A series without a game shows the shot list
 *  itself. */
export default function BoardStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const [production, setProduction] = useState<Production | null>(null);
  const [cuts, setCuts] = useState<FootageCut[]>([]);
  const [lines, setLines] = useState<VoiceLine[]>([]);
  const [job, setJob] = useState<{ id: string; view: JobView } | null>(null);
  const [error, setError] = useState("");
  /** The start refusal the settings fix (`ai_unset`, `ai_not_connected`); the link shows while it is the error. */
  const [aiRefusal, setAiRefusal] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [redoOpen, setRedoOpen] = useState(false);
  /** The one row of the scene list that is open. */
  const [openScene, setOpenScene] = useState("");
  /** The program a start was refused for (closed), or that the engine is opening; the readiness is read again while
   *  it is set. Nothing starts by itself when it comes on: only the notice changes. */
  const [tool, setTool] = useState<{ id: ToolId; phase: "closed" | "opening" } | null>(null);
  const [toolNote, setToolNote] = useState("");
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
      if (p.job) follow(p.job.id, p.job.kind);
    }).catch((e) => setError((e as Error).message));

  async function follow(id: string, action = "production-start") {
    if (following.current === id) return;
    following.current = id;
    let state: Job;
    let startedAt = Date.now();
    let scene: string | null = null;
    do {
      state = await api<Job>(`/api/jobs/${encodeURIComponent(id)}`).catch(() => ({ status: "running", message: "", progress: 0 }) as Job);
      if (state.createdAt) startedAt = Date.parse(state.createdAt);
      setJob({ id, view: { action, fraction: state.progress, message: state.message, startedAt, status: state.status } });
      // A new scene means the previous one just finished: reload so the screen names the scene being made.
      const now = jobScene(state.message);
      if (now && now !== scene) {
        scene = now;
        await context.reload(project.id).catch(() => null);
      }
      if (state.status === "queued" || state.status === "running") await wait(1500);
    } while (mounted.current && (state.status === "queued" || state.status === "running"));
    following.current = "";
    if (!mounted.current) return;
    if (state.status === "failed") setError(state.error || (action === FILMING ? "장면 영상을 찍지 못했어요." : "제작이 멈췄어요."));
    // The records first, the job last: the screen never falls back to "waiting" between the two.
    const updated = await context.reload(project.id).catch(() => null);
    if (!mounted.current) return;
    // When the window is behind, Windows says what is left to do (review 2); the desktop shell decides if it shows.
    const notice = updated && doneNotice(action, state.status, boardState(updated, false));
    if (notice) void window.aionDesktop?.notify?.(notice)?.catch(() => undefined);
    setJob(null);
  }

  useEffect(() => {
    load();
  }, [project.revision]);

  async function start() {
    setBusy(true);
    setError("");
    setTool(null);
    setToolNote("");
    try {
      const { job: started } = await api<{ job: Job }>(path("production-start"), "POST", {});
      // Shown as running at once, before the first poll answers.
      setJob({ id: started.id, view: { action: "production-start", fraction: 0, message: started.message ?? "", startedAt: Date.now(), status: started.status } });
      follow(started.id);
    } catch (e) {
      setError((e as Error).message);
      // No AI chosen, or the chosen one not connected: the settings fix it.
      if (needsSettings((e as ApiError).code)) setAiRefusal((e as Error).message);
      // Unity or OBS is closed: the refusal offers to open it.
      const closed = toolOfCode((e as ApiError).code);
      if (closed) setTool({ id: closed, phase: "closed" });
      // A refused start can still have changed records (an interrupted commit comes back as a scene to decide on).
      await context.reload(project.id).catch(() => null);
      // And the scene list must not go on saying "ready" under the reason the start was refused for.
      await api<Production>(path("production")).then(setProduction).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    // The one automatic start: right after [이대로 만들기] on the outline. Reopening the episode or coming here by
    // the header starts nothing.
    if (context.autoBuild.take()) void start();
  }, []);

  async function decide(sceneId: string, decision: "accept" | "redo" | "revert", then?: (updated: EpisodeProject) => unknown) {
    setBusy(true);
    setError("");
    try {
      const updated = await api<EpisodeProject>(path("production-decide"), "POST", { sceneId, decision, note });
      context.setProject(updated);
      setNote("");
      setRedoOpen(false);
      if (then) await then(updated);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  /** Film the scene clip again, with or without the game's text. No AI runs; the card stays while the camera does. */
  async function reshoot(sceneId: string, showUi: boolean) {
    setBusy(true);
    setError("");
    setTool(null);
    setToolNote("");
    try {
      const { job: started } = await api<{ job: Job }>(path(FILMING), "POST", { sceneId, showUi });
      setJob({ id: started.id, view: { action: FILMING, fraction: 0, message: started.message ?? "", startedAt: Date.now(), status: started.status } });
      follow(started.id, FILMING);
    } catch (e) {
      setError((e as Error).message);
      const closed = toolOfCode((e as ApiError).code);
      if (closed) setTool({ id: closed, phase: "closed" });
    } finally {
      setBusy(false);
    }
  }
  /** Take up a stopped scene whose attempt was kept: no AI runs, the app tests, commits and films what is there. */
  async function resume(sceneId: string) {
    setBusy(true);
    setError("");
    setTool(null);
    setToolNote("");
    try {
      const { job: started } = await api<{ job: Job }>(path(RESUMING), "POST", { sceneId });
      setJob({ id: started.id, view: { action: RESUMING, fraction: 0, message: started.message ?? "", startedAt: Date.now(), status: started.status } });
      follow(started.id, RESUMING);
    } catch (e) {
      setError((e as Error).message);
      const closed = toolOfCode((e as ApiError).code);
      if (closed) setTool({ id: closed, phase: "closed" });
    } finally {
      setBusy(false);
    }
  }
  /** Ask the engine to open Unity (this game's editor) or OBS. Only this press opens it; the engine picks what. */
  async function openTool(id: ToolId) {
    setError("");
    setToolNote("");
    try {
      await api(path("tool-open"), "POST", { tool: id });
      if (mounted.current) setTool({ id, phase: "opening" });
    } catch (e) {
      if (!mounted.current) return;
      setTool(null);
      setError((e as Error).message);
    }
  }
  // While a program is awaited (and no job runs), read the readiness again until its row turns ready. The budget
  // starts over when the awaited program or its phase changes, not when the production answer is refreshed. An
  // answer that comes after the screen was left or the wait was cleared changes nothing.
  const toolId = tool?.id;
  const toolPhase = tool?.phase;
  const running = !!job;
  useEffect(() => {
    if (!toolId || !toolPhase || running) return;
    let alive = true;
    let ticks = 0;
    const timer = window.setInterval(async () => {
      ticks += 1;
      const last = ticks >= TOOL_POLL_TICKS;
      if (last) window.clearInterval(timer);
      const p = await api<Production>(path("production")).catch(() => null);
      if (!alive) return;
      if (p) setProduction(p);
      if (p && toolIsReady(p.readiness, toolId)) {
        setTool(null);
        setError("");
        setToolNote(toolReadyText(toolId));
      } else if (last) {
        setTool(null);
        const row = p?.readiness.find((r) => r.id === toolId);
        if (toolPhase === "opening" && row) setError(row.message);
      }
    }, TOOL_POLL_MS);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [toolId, toolPhase, running]);
  /** Open a Python game in its own window, where this scene was filmed. Only this press opens it. */
  async function tryIt(sceneId: string) {
    const series = context.currentSeries;
    if (!series) return;
    setError("");
    try {
      await api(`/api/series/${encodeURIComponent(series.id)}/play`, "POST", { projectId: project.id, sceneId });
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function stop() {
    if (job) await api(`/api/jobs/${encodeURIComponent(job.id)}/cancel`, "POST", {}).catch(() => undefined);
  }

  if (!production) {
    return (
      <main className="ep-page narrow">
        <section className="ep-panel">{error ? <div className="ep-error" role="alert">{error}</div> : <p className="ep-muted">준비하는 중이에요…</p>}</section>
      </main>
    );
  }
  const buildScenes = project.scenes.filter(needsBuild);
  const gameWork = !!production.gameMode || buildScenes.length > 0;
  const shots = <ShotList context={context} cuts={cuts} lines={lines} production={production} primary={!gameWork} />;
  if (!gameWork) return <main className="ep-page">{shots}</main>;

  // Filming a clip again is not the AI at work: the scene's card stays, with the camera's progress on it.
  const filming = job?.view.action === FILMING;
  const board = boardState(project, !!job && !filming, job?.view.message);
  const { scene, record } = board;
  const held = busy || filming;
  const shown = noticeParts(error, tool?.phase ?? null, toolNote);
  const problem = (
    <>
      {shown.error && (
        <div className="ep-error" role="alert">
          {error}
          {error === aiRefusal && <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>}
          {shown.openButton && tool && <> <button className="ep-btn ghost" disabled={busy} onClick={() => openTool(tool.id)}>{toolOpenLabel(tool.id)}</button></>}
        </div>
      )}
      {shown.opening && tool && <p className="ep-muted" role="status">{toolOpeningText(tool.id)}</p>}
      {shown.note && <p className="ep-muted" role="status">{toolNote}</p>}
    </>
  );
  const noteInput = (
    <input className="ep-note" aria-label="바꿀 점 한 줄" placeholder="바꿀 점 한 줄 (비워도 돼요)" value={note} maxLength={300}
      onChange={(e) => setNote(e.target.value)} />
  );
  // Accepting runs straight on to the next scene, the way [다시 만들기] already does; the last one goes to the voices.
  const accept = (id: string) => decide(id, "accept", isLastScene(project, id) ? (updated) => context.go("voice", updated) : start);
  const hasFiles = cuts.some((c) => c.kind === "file");
  const problems = readinessProblems(production.readiness, project);
  const python = production.gameKind === "python";
  const links = record ? sceneLinks(python ? "python" : "unity", record) : null;
  const primary = record ? checkPrimary(record) : "accept";

  return (
    <main className="ep-page narrow">
      {board.state === "running" && job && (
        <StepHero compact mood="filming" say={job.view.action === RESUMING ? "AI가 만들어 둔 걸 테스트하고 찍을게요!" : "AI가 만드는 동안 저는 전부 찍고 있어요!"}
          title={<>{job.view.action === RESUMING ? `장면 ${board.number}${objectParticle(board.number ?? 1)} 이어서 확인하고 있어요` : `AI가 장면 ${board.number}${objectParticle(board.number ?? 1)} 만들고 있어요`} <span className="ep-chip quiet">{board.position} / {board.total}</span></>}>
          <JobProgress job={job.view} kind={python ? "python" : "unity"} sceneTime={production.sceneTime} />
          {!python && <p className="ep-muted">유니티는 잠시 만지지 말아 주세요</p>}
          <button className="ep-link" onClick={stop}>■ 멈추기</button>
          {problem}
        </StepHero>
      )}

      {board.state === "check" && scene && record && (
        <section className="ep-card ep-scene-check">
          <StageSay mood={filming ? "filming" : record.previewAssetId ? "thumbsup" : "sorry"}
            text={filming ? "장면을 찍고 있어요. 잠깐만요!" : record.previewAssetId ? `장면 ${board.number} 완성! 잘 나왔는지 봐 주세요.` : "앗, 장면을 못 찍었어요. 다시 찍어 볼까요?"} />
          <h1><span className="ep-num">{board.number}</span><span>{scene.title}</span></h1>
          {record.previewAssetId
            ? (
              <div className="ep-clip-box">
                <video key={record.previewAssetId} className="ep-preview" src={mediaUrl(project.id, record.previewAssetId)} controls autoPlay muted loop playsInline />
                {filming && <p className="ep-clip-busy" role="status">{FILMING_NOTE}</p>}
              </div>
            )
            : filming
              ? <p className="ep-muted" role="status">{FILMING_NOTE}</p>
              : (
                // No clip: [다시 찍기] is the dark button below (review 5), so no reshoot link here.
                <div className="ep-error">{record.previewError || "장면 영상을 찍지 못했어요."}</div>
              )}
          {uiNotice(record) && <p className="ep-muted">{uiNotice(record)}</p>}
          {record.summary && <p className="ep-summary">{record.summary}</p>}
          {problem}
          <div className="ep-go">
            {primary === "reshoot"
              ? <button className="ep-btn big cta" disabled={held} onClick={() => reshoot(scene.id, reshootChoice(record).showUi)}>{reshootChoice(record).label} <Arrow /></button>
              : <button className="ep-btn big cta" disabled={held} onClick={() => accept(scene.id)}>{acceptLabel(isLastScene(project, scene.id))} <Arrow /></button>}
          </div>
          {redoOpen && !filming && (
            <div className="ep-ask ep-wide">
              {noteInput}
              <button className="ep-btn ghost" disabled={busy} onClick={() => decide(scene.id, "redo", start)}>다시 만들기</button>
              <button className="ep-link" onClick={() => setRedoOpen(false)}>닫기</button>
            </div>
          )}
          {filming
            ? <div className="ep-links"><button className="ep-link" onClick={stop}>■ 멈추기</button></div>
            : (
              <div className="ep-links">
                {primary === "reshoot" && <button className="ep-link" disabled={busy} onClick={() => accept(scene.id)}>{acceptLabel(isLastScene(project, scene.id), false)}</button>}
                {links?.tryIt && <button className="ep-link" disabled={busy} onClick={() => void tryIt(scene.id)}>{TRY_LABEL}</button>}
                {primary !== "reshoot" && showsReshootLink(python ? "python" : "unity", record) && <button className="ep-link" disabled={busy} onClick={() => reshoot(scene.id, reshootChoice(record).showUi)}>{reshootChoice(record).label}</button>}
                {!redoOpen && <button className="ep-link" disabled={busy} onClick={() => setRedoOpen(true)}>다시 만들기</button>}
                <button className="ep-link" disabled={busy} onClick={() => decide(scene.id, "revert")}>{undoLabel(record)}</button>
              </div>
            )}
        </section>
      )}

      {board.state === "failed" && scene && record && (
        <StepHero compact mood="oops" title={`장면 ${board.number}에서 멈췄어요`} say="괜찮아요, 다시 하면 돼요. 왜 멈췄는지 같이 봐요.">
          <div className="ep-error">
            {stoppedText(python ? "python" : "unity", record)}
            {needsSettings(record.errorCode) && <> <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button></>}
          </div>
          {python && record.detail && <details className="ep-muted"><summary>자세히</summary>
            <pre style={{ whiteSpace: "pre-wrap", maxHeight: 240, overflow: "auto" }}>{record.detail}</pre></details>}
          <div className="ep-ask ep-wide">{noteInput}</div>
          {problem}
          <div className="ep-go">
            <button className="ep-btn big cta" disabled={busy} onClick={() => (note.trim() ? decide(scene.id, "redo", start) : start())}>
              {python ? "다시 만들기" : "다시 시도"} <Arrow />
            </button>
          </div>
          {canResume(python ? "python" : "unity", record) && <p className="ep-muted">{RESUME_HINT}</p>}
          <div className="ep-links">
            {canResume(python ? "python" : "unity", record) && <button className="ep-link" disabled={busy} onClick={() => resume(scene.id)}>{RESUME_LABEL}</button>}
            <button className="ep-link" disabled={busy} onClick={() => decide(scene.id, "revert")}>이 장면 건너뛰기</button>
          </div>
        </StepHero>
      )}

      {board.state === "waiting" && (
        <StepHero compact mood={error ? "sorry" : "thumbsup"} title={`만들 장면이 ${board.left}개 남았어요`}
          say={error ? SORRY : "준비됐어요! 버튼을 누르면 만들기 시작해요."}>
          {problem}
          <div className="ep-go">
            <button className="ep-btn big cta" disabled={busy} onClick={start}>{startLabel(project)} <Arrow /></button>
          </div>
        </StepHero>
      )}

      {board.state === "done" && (
        <StepHero compact mood="celebrate" title={board.total ? "다 만들었어요" : "이 편에는 AI가 만들 장면이 없어요"}
          say={board.total ? "장면을 다 만들었어요! 이제 목소리를 입혀요." : "이번 편은 바로 목소리로 넘어가면 돼요."}>
          {problem}
          <div className="ep-go">
            <button className="ep-btn big cta" onClick={() => context.go("voice")}>목소리 넣기 <Arrow /></button>
          </div>
        </StepHero>
      )}

      <Disclosure title="장면 목록" hint={sceneListHint(project)}>
        {problems.length > 0 && (
          <div className="ep-ready">
            {problems.map((r) => {
              const opens = rowTool(r);
              return (
                <span key={r.id}>
                  <span className="ep-chip bad" title={r.message}>! {r.message}</span>
                  {rowNeedsSettings(r) && <> <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button></>}
                  {opens && <> <button className="ep-link" disabled={busy || tool?.phase === "opening"} onClick={() => openTool(opens)}>{toolOpenLabel(opens)}</button></>}
                </span>
              );
            })}
            {/* Like every button here, it takes the last message with it: the reason a start was refused for must
                not stay on screen above a list that now says "ready". */}
            <button className="ep-link" onClick={() => { setError(""); load(); }}>↻ 다시 확인</button>
          </div>
        )}
        <div className="ep-board-list">
          {production.board.scenes.map((s, i) => {
            const listed = project.scenes.find((x) => x.id === s.sceneId);
            const status = statusOf(project, s.sceneId);
            const details = sceneDetails(recordOf(project, s.sceneId), s.tasks);
            const open = openScene === s.sceneId;
            return (
              <div key={s.sceneId} className={`ep-board-item${scene?.id === s.sceneId ? " now" : ""}`}>
                <button className="ep-board-row" aria-expanded={open} onClick={() => setOpenScene(open ? "" : s.sceneId)}>
                  <span className="ep-num">{i + 1}</span>
                  <strong>{s.title}</strong>
                  {listed && needsBuild(listed)
                    ? <span className={`ep-chip status-${status}`}>{statusLabel(python ? "python" : "unity", status)}</span>
                    : <span className="ep-chip quiet">게임 작업 없음</span>}
                  <span className="ep-board-caret" aria-hidden>›</span>
                </button>
                {open && (
                  <div className="ep-board-more">
                    {details.said && <p className="ep-board-said">{details.said}</p>}
                    {details.tasks && <p>{details.tasks}</p>}
                    {details.more && <p>{details.more}</p>}
                  </div>
                )}
              </div>
            );
          })}
        </div>
        {production.readiness.length > 0 && !problems.length && <p className="ep-muted">✓ 만들 준비가 됐어요</p>}
      </Disclosure>

      {hasFiles && (
        <Disclosure title="내 차례" hint={`직접 찍을 것 ${cuts.filter((c) => c.kind === "file").length}개`}>
          <div className="ep-mine-list">
            {production.board.mine.map((t) => (
              <div key={t.id} className="ep-todo"><span>{KIND[t.kind]}</span><span>{t.code ? `${t.code} · ` : ""}{t.label}</span></div>
            ))}
          </div>
          {shots}
        </Disclosure>
      )}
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
            ? <span className="ep-chip on">✓ {l.voice?.source === "file" ? l.voice.file ?? "파일" : voiceChip(l)}</span>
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
