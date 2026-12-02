import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import type { CameraPreset, Cut, CutSource, EpisodeProject, EpisodeScene, FunId, RecipeLibrary } from "./episodeTypes";
import JobProgress from "./JobProgress";
import Mascot from "./Mascot";
import { FunBar } from "./RecipeStep";
import { actualMix, mixGap } from "./recipeRules";
import { redraftLoss, redraftQuestion, speakerLines } from "./scriptRules";
import { useEpisodeJob } from "./useEpisodeJob";

export const SOURCES: { id: CutSource; icon: string; label: string; game?: boolean }[] = [
  { id: "dev", icon: "🛠", label: "개발 과정", game: true },
  { id: "demo", icon: "🎮", label: "자동 시연", game: true },
  { id: "camera", icon: "🎥", label: "연출 카메라", game: true },
  { id: "screen", icon: "🖥", label: "화면 녹화" },
  { id: "manual", icon: "🙋", label: "직접 촬영" },
  { id: "image", icon: "📷", label: "사진·스크린샷" },
  { id: "concept", icon: "🖼", label: "AI 콘티" },
];
export const sourceLabel = (id: string) => SOURCES.find((s) => s.id === id)?.label ?? id;

/** A series without a game offers only files recorded anywhere (a cut already set to a game source still shows it). */
export const sourcesFor = (gameMode: boolean, current?: CutSource) =>
  SOURCES.filter((s) => gameMode || !s.game || s.id === current);

/** A new cut starts as what this series can actually produce. */
export const newCut = (id: string, gameMode: boolean): Cut =>
  gameMode ? { id, source: "demo", content: "", camera: "game", effects: [] } : { id, source: "screen", content: "", camera: null, effects: [] };
const CAMERAS: { id: CameraPreset; label: string }[] = [
  { id: "game", label: "게임 카메라" }, { id: "side", label: "측면" }, { id: "top", label: "위쪽" },
  { id: "diagonal", label: "사선" }, { id: "closeup", label: "클로즈업" }, { id: "orbit", label: "회전" },
];
const newId = () => Math.random().toString(16).slice(2) + Date.now().toString(16);

/** Script and screens: scene list, one full script per scene, cuts set by buttons; details folded. */
export default function ScriptStep({ context }: { context: EpisodeContext }) {
  const job = useEpisodeJob(context);
  const [edit, setEdit] = useState<EpisodeProject | null>(context.project);
  const [dirty, setDirtyState] = useState(false);
  // The leave guard reads the ref: right after a save, React state has not caught up yet.
  const dirtyRef = useRef(false);
  const setDirty = (value: boolean) => {
    dirtyRef.current = value;
    setDirtyState(value);
  };
  const [leaving, setLeaving] = useState<((ok: boolean) => void) | null>(null);
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState(0);
  const [library, setLibrary] = useState<RecipeLibrary | null>(null);
  useEffect(() => {
    api<RecipeLibrary>("/api/episode/library").then(setLibrary).catch(() => undefined);
  }, []);
  // Unsaved edits win over server updates; once clean (saved or replaced by a new draft) the server copy is shown.
  useEffect(() => {
    if (!dirty) setEdit(context.project);
  }, [context.project, dirty]);
  // The desktop close dialog warns about unsaved edits only when the shell knows about them.
  useEffect(() => {
    window.aionDesktop?.setDirty(dirty);
    return () => window.aionDesktop?.setDirty(false);
  }, [dirty]);
  // Leaving with unsaved edits (another step, the old screens) asks first instead of dropping them.
  useEffect(() => {
    context.setLeaveGuard(() => (dirtyRef.current ? new Promise<boolean>((resolve) => setLeaving(() => resolve)) : Promise.resolve(true)));
    return () => context.setLeaveGuard(null);
  }, []);
  if (!edit) return null;
  const gameMode = !!context.currentSeries?.gameProjectPath;
  const creator = context.currentSeries?.creatorName || "하이작";
  const episode = episodeOf(edit);
  const scenes = edit.scenes;
  const scene = scenes[Math.min(selected, scenes.length - 1)];
  const drafting = job.busy === "episode-draft";
  // Editing is locked while a job or save is in flight, so its result never overwrites newer typing.
  const locked = !!job.busy || saving;

  function change(next: EpisodeScene) {
    setEdit({ ...edit!, scenes: scenes.map((s) => (s.id === next.id ? next : s)) });
    setDirty(true);
  }
  function changeCut(cut: Cut) {
    change({ ...scene, cuts: (scene.cuts ?? []).map((c) => (c.id === cut.id ? cut : c)) });
  }
  async function save(): Promise<EpisodeProject | null> {
    if (!dirty) return edit;
    setSaving(true);
    try {
      const saved = await api<EpisodeProject>(`/api/projects/${encodeURIComponent(edit!.id)}`, "PUT", { project: edit, expectedRevision: edit!.revision });
      context.setProject(saved);
      setEdit(saved);
      setDirty(false);
      return saved;
    } catch (e) {
      job.setError((e as Error).message);
      return null;
    } finally {
      setSaving(false);
    }
  }
  async function confirm() {
    if (!(await save())) return;
    const updated = await job.act("episode-confirm");
    if (updated) context.go("board", updated);
  }
  function finishLeaving(ok: boolean) {
    leaving?.(ok);
    setLeaving(null);
  }
  async function redraft() {
    if (scenes.length && !window.confirm(redraftQuestion(redraftLoss(context.project ?? edit!), !!episode.confirmedAt))) return;
    // Only a new draft replaces the edits; if the job fails they stay unsaved, so confirm still saves them.
    if (await job.start("episode-draft", { replace: scenes.length > 0 })) setDirty(false);
  }

  if (!scenes.length) {
    return (
      <main className="ep-card ep-hero ep-empty">
        <Mascot mood={drafting ? "thinking" : "hello"} size={150} />
        <div>
          <h1>대본과 화면 초안을 받아요</h1>
          <p className="ep-muted">{drafting ? "레시피대로 장면을 나누고 대사와 화면을 쓰는 중이에요." : "주제와 레시피로 장면별 대본·화면 내용·화면 효과 초안을 만들어요."}</p>
          {job.view && <JobProgress job={job.view} />}
          {job.error && <div className="ep-error" role="alert">{job.error}</div>}
          <button className="ep-btn big" disabled={!!job.busy} onClick={redraft}>대본·화면 초안 받기</button>
        </div>
      </main>
    );
  }

  const actual = actualMix(scenes);
  const target = episode.recipe?.fun;
  const lines = speakerLines(scene.script);
  return (
    <main className="ep-script">
      <section className="ep-card ep-script-top">
        {library && target && (
          <div className="ep-check">
            <span className="ep-muted">레시피 목표</span><FunBar fun={target} library={library} slim />
            <span className="ep-muted">지금 대본</span><FunBar fun={actual} library={library} slim />
            <span className={`ep-chip${mixGap(target, actual) <= 15 ? " on" : ""}`}>차이 {mixGap(target, actual)}</span>
          </div>
        )}
        <span className="ep-spacer" />
        <button className="ep-btn ghost" disabled={locked} onClick={redraft}>{drafting ? "초안 쓰는 중…" : "초안 다시 받기"}</button>
        <button className="ep-btn ghost" disabled={!dirty || locked} onClick={save}>{saving ? "저장 중…" : dirty ? "저장" : "저장됨"}</button>
        <button className="ep-btn" disabled={locked} onClick={confirm}>대본·화면 확정 →</button>
      </section>
      {job.view && <JobProgress job={job.view} />}
      {job.error && <div className="ep-error" role="alert">{job.error}</div>}
      <fieldset className="ep-script-body" disabled={locked}>
        <nav className="ep-card ep-scenes" aria-label="장면 목록">
          {scenes.map((s, i) => (
            <button key={s.id} className={`ep-scene${s.id === scene.id ? " sel" : ""}`} onClick={() => setSelected(i)}>
              <span className="ep-num">{i + 1}</span>
              <span><strong>{s.title}</strong><small>{s.mainFun && library ? library.fun.find((f) => f.id === s.mainFun)?.emoji + " " : ""}{(s.cuts ?? []).length}컷</small></span>
            </button>
          ))}
          <button className="ep-btn ghost" onClick={() => {
            const added: EpisodeScene = { id: newId(), title: "새 장면", script: `[${creator}]\n`, duration: 6, mainFun: null, techniques: [], cuts: [newCut(newId(), gameMode)] };
            setEdit({ ...edit, scenes: [...scenes, added] });
            setSelected(scenes.length);
            setDirty(true);
          }}>+ 장면 추가</button>
        </nav>
        <div className="ep-card ep-editor">
          <input className="ep-scene-title" aria-label="장면 이름" value={scene.title} onChange={(e) => change({ ...scene, title: e.target.value })} />
          <label className="ep-field">
            장면 전체 대본 <small>[{creator}] 다음 줄부터 내 대사, {gameMode ? "[Claude] 같은 " : ""}다른 화자는 TTS로 만들어요 · 대사 {lines.length}줄</small>
            <textarea className="ep-script-text" value={scene.script} onChange={(e) => change({ ...scene, script: e.target.value })} />
          </label>
          <details>
            <summary>자세히 조정</summary>
            <div className="ep-row">
              <label className="ep-field">주된 재미
                <select value={scene.mainFun ?? ""} onChange={(e) => change({ ...scene, mainFun: (e.target.value || null) as FunId | null })}>
                  <option value="">정하지 않음</option>
                  {library?.fun.map((f) => <option key={f.id} value={f.id}>{f.emoji} {f.name}</option>)}
                </select>
              </label>
              <label className="ep-field">예상 길이(초)
                <input type="number" min={1} max={600} value={scene.duration} onChange={(e) => change({ ...scene, duration: Math.max(1, Number(e.target.value) || 1) })} />
              </label>
            </div>
            {scene.techniques?.length ? <p className="ep-muted">쓰인 기법: {scene.techniques.join(" · ")}</p> : null}
            {episode.flow.length ? <p className="ep-muted">영상 전체 흐름: {episode.flow.join(" → ")}</p> : null}
          </details>
        </div>
        <div className="ep-card ep-cuts">
          <h2>컷 {(scene.cuts ?? []).length}개</h2>
          {(scene.cuts ?? []).map((cut, i) => (
            <div key={cut.id} className="ep-cut">
              <div className="ep-row"><b title={`촬영 번호 S${scenes.indexOf(scene) + 1}-C${i + 1}`}>{i + 1}</b>
                {sourcesFor(gameMode, cut.source).map((s) => (
                  <button key={s.id} className={`ep-chip${cut.source === s.id ? " on" : ""}`} aria-pressed={cut.source === s.id}
                    onClick={() => changeCut({ ...cut, source: s.id, camera: s.id === "demo" || s.id === "camera" ? cut.camera ?? "game" : null })}>
                    {s.icon} {s.label}
                  </button>
                ))}
              </div>
              <textarea aria-label={`컷 ${i + 1} 화면 내용`} value={cut.content} onChange={(e) => changeCut({ ...cut, content: e.target.value })} />
              {(cut.source === "demo" || cut.source === "camera") && (
                <div className="ep-row">
                  {CAMERAS.map((c) => (
                    <button key={c.id} className={`ep-chip${cut.camera === c.id ? " on" : ""}`} aria-pressed={cut.camera === c.id}
                      onClick={() => changeCut({ ...cut, camera: c.id })}>{c.label}</button>
                  ))}
                </div>
              )}
              {cut.effects.length ? <small className="ep-muted">화면 효과: {cut.effects.join(" · ")}</small> : null}
            </div>
          ))}
          <button className="ep-btn ghost" onClick={() => change({ ...scene, cuts: [...(scene.cuts ?? []), newCut(newId(), gameMode)] })}>+ 컷 추가</button>
        </div>
      </fieldset>
      {leaving && (
        <div className="ep-dialog" role="alertdialog" aria-modal="true" aria-labelledby="ep-leave-title">
          <div className="ep-card">
            <h2 id="ep-leave-title" style={{ margin: 0 }}>저장하지 않은 대본이 있어요</h2>
            <p className="ep-muted" style={{ margin: 0 }}>그냥 옮기면 고친 대사와 컷이 사라져요.</p>
            <div className="ep-row">
              <span className="ep-spacer" />
              <button className="ep-btn ghost" onClick={() => finishLeaving(false)}>취소</button>
              <button className="ep-btn ghost" onClick={() => {
                setDirty(false);
                setEdit(context.project);
                finishLeaving(true);
              }}>버리고 이동</button>
              <button className="ep-btn" autoFocus disabled={saving} onClick={async () => finishLeaving(!!(await save()))}>저장하고 이동</button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
