import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { needsSettings, speakerOf } from "./aiRules";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import type { CameraPreset, Cut, CutSource, EpisodeProject, EpisodeScene, FunId, RecipeLibrary } from "./episodeTypes";
import JobProgress from "./JobProgress";
import { FunBar } from "./RecipeStep";
import { actualMix, mixGap } from "./recipeRules";
import { addsGameCut, gameCuts, redraftLoss, redraftQuestion, speakerLines } from "./scriptRules";
import Dialog from "./ui/Dialog";
import Disclosure from "./ui/Disclosure";
import { StageSay } from "../stage/WorkStage";
import { Arrow, SORRY } from "./ui/StepHero";
import { gameKindOf, isGameSeries } from "./seriesRules";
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

/** Files recorded anywhere, plus the game cut kinds this series can film (`gameCuts`); a cut already set to another
 *  game source still shows it. */
export const sourcesFor = (gameSources: CutSource[], current?: CutSource) =>
  SOURCES.filter((s) => !s.game || gameSources.includes(s.id) || s.id === current);

/** A new cut starts as what this series can actually produce. */
export const newCut = (id: string, gameMode: boolean): Cut =>
  gameMode ? { id, source: "demo", content: "", camera: "game", effects: [] } : { id, source: "screen", content: "", camera: null, effects: [] };

const CAMERAS: { id: CameraPreset; label: string }[] = [
  { id: "game", label: "게임 카메라" }, { id: "side", label: "측면" }, { id: "top", label: "위쪽" },
  { id: "diagonal", label: "사선" }, { id: "closeup", label: "클로즈업" }, { id: "orbit", label: "회전" },
];
const newId = () => Math.random().toString(16).slice(2) + Date.now().toString(16);

/** Script and screens: pick a scene, read and fix its lines, and say what each cut shows. The numbers behind the
 *  story (main fun, length, how the draft compares with the mood) wait in a fold. */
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
  const gameMode = isGameSeries(context.currentSeries);
  const filmable = gameCuts(gameKindOf(context.currentSeries));
  const creator = context.currentSeries?.creatorName || "하이작";
  const episode = episodeOf(edit);
  const scenes = edit.scenes;
  const at = Math.min(selected, scenes.length - 1);
  const scene = scenes[at];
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
  function removeScene() {
    if (scenes.length < 2 || !window.confirm(`«${scene.title}» 장면을 지울까요? 저장하기 전에는 되돌릴 수 있어요(버리고 이동).`)) return;
    setEdit({ ...edit!, scenes: scenes.filter((s) => s.id !== scene.id) });
    setSelected(Math.max(0, at - 1));
    setDirty(true);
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

  // This screen is opened from the line view, which needs scenes; the outline screen asks for the first draft.
  if (!scenes.length) return null;

  const actual = actualMix(scenes);
  const target = episode.recipe?.fun;
  const lines = speakerLines(scene.script);
  const cuts = scene.cuts ?? [];
  return (
    <main className="ep-page wide">
      <div className="ep-row">
        <button className="ep-btn soft" onClick={() => context.go("outline")}>← 줄거리로</button>
      </div>
      <section className="ep-card ep-scriptbar">
        <StageSay mood={job.error ? "sorry" : drafting ? "laptop" : "writing"}
          text={job.error ? SORRY : drafting ? "초안을 다시 쓰고 있어요. 금방 돼요!" : "대본을 읽고 내 말로 고쳐 봐요. 다 됐으면 확정!"} />
        <div>
          <h1>대본을 읽고, 내 말로 고쳐요</h1>
          <p className="ep-muted">장면을 하나씩 눌러 대사와 화면을 확인해요. 다 됐으면 확정!</p>
        </div>
        <span className="ep-spacer" />
        <button className="ep-btn soft" disabled={locked} onClick={redraft}>{drafting ? "초안 쓰는 중…" : "↻ 초안 다시 받기"}</button>
        <button className="ep-btn ghost" disabled={!dirty || locked} onClick={save}>{saving ? "저장 중…" : dirty ? "저장" : "저장됨 ✓"}</button>
        <button className="ep-btn cta" disabled={locked} onClick={confirm}>확정하고 다음 <Arrow /></button>
      </section>
      {job.view && <JobProgress job={job.view} />}
      {job.error && (
        <div className="ep-error" role="alert">
          {job.error}
          {needsSettings(job.errorCode) && <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>}
        </div>
      )}
      <fieldset className="ep-script-body" disabled={locked}>
        <nav className="ep-panel ep-scenes" aria-label="장면 목록">
          {scenes.map((s, i) => (
            <button key={s.id} className={`ep-scene${s.id === scene.id ? " sel" : ""}`} aria-current={s.id === scene.id ? "true" : undefined} onClick={() => setSelected(i)}>
              <span className="ep-num">{i + 1}</span>
              <span><strong>{s.title}</strong><small>{s.mainFun && library ? library.fun.find((f) => f.id === s.mainFun)?.emoji + " " : ""}화면 {(s.cuts ?? []).length}개</small></span>
            </button>
          ))}
          <button className="ep-btn soft" onClick={() => {
            const added: EpisodeScene = { id: newId(), title: "새 장면", script: `[${creator}]\n`, duration: 6, mainFun: null, techniques: [], cuts: [newCut(newId(), gameMode)] };
            setEdit({ ...edit, scenes: [...scenes, added] });
            setSelected(scenes.length);
            setDirty(true);
          }}>＋ 장면 추가</button>
        </nav>
        <div className="ep-card ep-editor" key={scene.id}>
          <div className="ep-editor-head">
            <span className="ep-num">{at + 1}</span>
            <input className="ep-scene-title" aria-label="장면 이름" value={scene.title} onChange={(e) => change({ ...scene, title: e.target.value })} />
            <button className="ep-x" type="button" aria-label="이 장면 지우기" title="이 장면 지우기" disabled={scenes.length < 2} onClick={removeScene}>🗑️</button>
          </div>
          <div className="ep-editor-grid">
            <label className="ep-field">
              🗣 대사 <small>[{creator}] 아래 줄은 내가 말해요. {gameMode ? `[${speakerOf(context.settings.ai)}] 같은 ` : ""}다른 이름은 AI 목소리가 읽어요 · {lines.length}줄</small>
              <textarea className="ep-script-text" value={scene.script} onChange={(e) => change({ ...scene, script: e.target.value })} />
            </label>
            <div className="ep-cuts">
              <h2>🎞 화면 <small>이 장면에서 보여 줄 것 · {cuts.length}개</small></h2>
              {cuts.map((cut, i) => (
                <div key={cut.id} className="ep-cut">
                  <div className="ep-cut-head">
                    <span className="ep-code" title="촬영 번호: 이 번호로 파일 이름을 시작하면 자동으로 붙어요">S{at + 1}-C{i + 1}</span>
                    <div className="ep-cut-kinds" role="group" aria-label={`화면 ${i + 1} 종류`}>
                      {sourcesFor(filmable.sources, cut.source).map((s) => (
                        <button key={s.id} className={`ep-chip${cut.source === s.id ? " on" : ""}`} aria-pressed={cut.source === s.id}
                          onClick={() => changeCut({ ...cut, source: s.id, camera: s.id === "demo" || s.id === "camera" ? cut.camera ?? "game" : null })}>
                          {s.icon} {s.label}
                        </button>
                      ))}
                    </div>
                    <button className="ep-x" type="button" aria-label={`화면 ${i + 1} 지우기`} title="이 화면 지우기" disabled={cuts.length < 2}
                      onClick={() => change({ ...scene, cuts: cuts.filter((c) => c.id !== cut.id) })}>✕</button>
                  </div>
                  <textarea aria-label={`컷 ${i + 1} 화면 내용`} placeholder="무엇이 보이는지 적어요. 예: 엑셀을 처음 여는 화면" value={cut.content} onChange={(e) => changeCut({ ...cut, content: e.target.value })} />
                  {filmable.cameras && (cut.source === "demo" || cut.source === "camera") && (
                    <div className="ep-cut-kinds">
                      {CAMERAS.map((c) => (
                        <button key={c.id} className={`ep-chip${cut.camera === c.id ? " on" : ""}`} aria-pressed={cut.camera === c.id}
                          onClick={() => changeCut({ ...cut, camera: c.id })}>{c.label}</button>
                      ))}
                    </div>
                  )}
                  {cut.effects.length ? <small className="ep-muted">화면 효과: {cut.effects.join(" · ")}</small> : null}
                </div>
              ))}
              <button className="ep-btn soft" onClick={() => change({ ...scene, cuts: [...cuts, newCut(newId(), addsGameCut(gameKindOf(context.currentSeries)))] })}>＋ 화면 추가</button>
            </div>
          </div>
          <Disclosure title="자세히 조정" hint="주된 재미 · 예상 길이 · 분위기와 비교" open={context.expert}>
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
            {library && target && (
              <div className="ep-check">
                <span className="ep-muted">고른 분위기</span><FunBar fun={target} library={library} slim /><span />
                <span className="ep-muted">지금 대본</span><FunBar fun={actual} library={library} slim />
                <span className={`ep-chip${mixGap(target, actual) <= 15 ? " on" : ""}`}>차이 {mixGap(target, actual)}</span>
              </div>
            )}
            {scene.techniques?.length ? <p className="ep-muted">쓰인 기법: {scene.techniques.join(" · ")}</p> : null}
            {episode.flow.length ? <p className="ep-muted">영상 전체 흐름: {episode.flow.join(" → ")}</p> : null}
          </Disclosure>
        </div>
      </fieldset>
      {leaving && (
        <Dialog label="저장하지 않은 대본이 있어요" mood="question" alert>
          <h2>저장하지 않은 대본이 있어요</h2>
          <p className="ep-muted">그냥 옮기면 고친 대사와 화면이 사라져요.</p>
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
        </Dialog>
      )}
    </main>
  );
}
