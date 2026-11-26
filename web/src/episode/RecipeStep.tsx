import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import { FUN_IDS, type FunId, type FunMix, type PrincipleLevel, type Recipe, type RecipeLibrary } from "./episodeTypes";
import JobProgress from "./JobProgress";
import Mascot from "./Mascot";
import { applyPreset, funSum, setFun } from "./recipeRules";
import { useEpisodeJob } from "./useEpisodeJob";

const LEVELS: { id: PrincipleLevel; label: string }[] = [
  { id: "off", label: "끔" }, { id: "weak", label: "약" }, { id: "mid", label: "중" }, { id: "strong", label: "강" },
];

export function FunBar({ fun, library, slim = false }: { fun: FunMix; library: RecipeLibrary; slim?: boolean }) {
  return (
    <div className={`ep-funbar${slim ? " slim" : ""}`} aria-label="재미 비율">
      {FUN_IDS.filter((id) => fun[id] > 0).map((id) => {
        const item = library.fun.find((f) => f.id === id)!;
        return (
          <span key={id} style={{ width: `${fun[id]}%`, background: `var(--${id})` }}>
            {!slim && `${item.emoji} ${fun[id] >= 15 ? item.name + " " : ""}${fun[id]}`}
          </span>
        );
      })}
    </div>
  );
}

/** Story recipe: one recommendation card first; the mixer opens only on [바꾸기]. */
export default function RecipeStep({ context }: { context: EpisodeContext }) {
  const episode = episodeOf(context.project);
  const job = useEpisodeJob(context);
  const [library, setLibrary] = useState<RecipeLibrary | null>(null);
  const [draft, setDraft] = useState<Recipe | null>(episode.recipe ?? episode.recipeSuggestion);
  const [editing, setEditing] = useState(false);
  const asked = useRef(false);

  useEffect(() => {
    api<RecipeLibrary>("/api/episode/library").then(setLibrary).catch((e) => job.setError((e as Error).message));
  }, []);
  useEffect(() => {
    if (!asked.current && !episode.recipeSuggestion && !episode.recipe) {
      asked.current = true;
      job.start("recipe-suggest");
    }
  }, []);
  useEffect(() => {
    if (!draft && (episode.recipe || episode.recipeSuggestion)) setDraft(episode.recipe ?? episode.recipeSuggestion);
  }, [episode.recipe, episode.recipeSuggestion]);

  async function use(recipe: Recipe) {
    const updated = await job.act("recipe-apply", { recipe });
    if (updated) context.go("script", updated);
  }
  if (!library) return <main className="ep-card"><p className="ep-muted">레시피 재료를 불러오는 중이에요…</p></main>;
  const suggestion = episode.recipeSuggestion;
  const shown = draft ?? suggestion;
  const thinking = job.busy === "recipe-suggest";
  const name = (kind: "skeletons" | "techniques" | "principles", id: string) => library[kind].find((x) => x.id === id)?.name ?? id;
  const strongest = shown && Object.entries(shown.principles).find(([, level]) => level === "strong");

  return (
    <main className="ep-recipe">
      <section className="ep-card ep-hero ep-reco">
        <Mascot mood="thinking" size={150} />
        <div className="ep-reco-body">
          <h1>이번 편 추천 레시피 {suggestion && <span className="ep-badge">AI 추천</span>}</h1>
          <div className="ep-bubble">
            {thinking ? "주제를 보고 어떤 재미를 섞을지 고민 중이에요…" : shown?.reason || (suggestion ? suggestion.reason : "추천을 받으면 이유를 알려 드릴게요.")}
          </div>
          {job.view && <JobProgress job={job.view} />}
          {shown && <FunBar fun={shown.fun} library={library} />}
          <div className="ep-row">
            {shown && <span className="ep-chip">🦴 {name("skeletons", shown.skeleton)}</span>}
            {strongest && <span className="ep-chip">🔁 {name("principles", strongest[0])} 강하게</span>}
            {shown?.techniques.length ? <span className="ep-chip">🎬 {shown.techniques.map((t) => name("techniques", t)).join(" · ")}</span> : null}
            <span className="ep-spacer" />
            {!suggestion && !thinking && <button className="ep-btn ghost" onClick={() => job.start("recipe-suggest")}>추천 받기</button>}
            <button className="ep-btn" disabled={!shown || !!job.busy} onClick={() => shown && use(shown)}>이대로 쓰기</button>
            <button className={`ep-btn ghost${editing ? " pressed" : ""}`} aria-expanded={editing}
              onClick={() => { setEditing(!editing); if (!draft) setDraft(suggestion ?? applyPreset(library, "variety")); }}>
              바꾸기 {editing ? "▴" : "▾"}
            </button>
          </div>
        </div>
      </section>
      {job.error && <div className="ep-error" role="alert">{job.error}</div>}
      {editing && draft && (
        <section className="ep-recipe-editor">
          <div className="ep-card ep-mix">
            <div className="ep-row">
              <h2>재미 비율</h2>
              <span className="ep-muted">막대를 끌어서 조절해요 · 장면마다 주로 노릴 재미의 비중</span>
              <span className="ep-spacer" />
              <span className={`ep-chip ${funSum(draft.fun) === 100 ? "on" : ""}`}>합 {funSum(draft.fun)}</span>
            </div>
            {library.fun.map((f) => (
              <label key={f.id} className="ep-slider">
                <span className="ep-slider-name">{f.emoji} {f.name}<small>{f.examples}</small></span>
                <input type="range" min={0} max={100} value={draft.fun[f.id]} style={{ accentColor: `var(--${f.id})` }}
                  aria-label={`${f.name} 비율`}
                  onChange={(e) => setDraft({ ...draft, presetId: null, fun: setFun(draft.fun, f.id as FunId, Number(e.target.value)) })} />
                <b>{draft.fun[f.id]}</b>
              </label>
            ))}
            <div className="ep-row">
              <b>영상 기법</b>
              {library.techniques.map((t) => {
                const on = draft.techniques.includes(t.id);
                return (
                  <button key={t.id} className={`ep-chip${on ? " on" : ""}`} aria-pressed={on} title={t.summary}
                    onClick={() => setDraft({ ...draft, techniques: on ? draft.techniques.filter((x) => x !== t.id) : [...draft.techniques, t.id] })}>
                    {on ? "✓ " : ""}{t.name}
                  </button>
                );
              })}
            </div>
          </div>
          <div className="ep-recipe-side">
            <div className="ep-card">
              <h2>프리셋 <small className="ep-muted">한 번에 바꾸기</small></h2>
              <div className="ep-presets">
                {suggestion && (
                  <button className={`ep-preset${draft.presetId === null && draft.reason === suggestion.reason ? " sel" : ""}`} onClick={() => setDraft(suggestion)}>
                    <strong>✨ AI 추천</strong><FunBar fun={suggestion.fun} library={library} slim />
                  </button>
                )}
                {library.presets.map((p) => (
                  <button key={p.id} className={`ep-preset${draft.presetId === p.id ? " sel" : ""}`}
                    onClick={() => setDraft({ ...applyPreset(library, p.id), techniques: draft.techniques })}>
                    <strong>{p.name}</strong><FunBar fun={p.fun} library={library} slim />
                  </button>
                ))}
              </div>
            </div>
            <div className="ep-card">
              <h2>뼈대 <small className="ep-muted">하나만 골라요</small></h2>
              <div className="ep-presets">
                {library.skeletons.map((s) => (
                  <button key={s.id} className={`ep-bone${draft.skeleton === s.id ? " sel" : ""}`} aria-pressed={draft.skeleton === s.id}
                    onClick={() => setDraft({ ...draft, skeleton: s.id })}>
                    {s.name}<small>{s.summary.split(".")[0]}</small>
                  </button>
                ))}
              </div>
            </div>
            <div className="ep-card">
              <h2>장면 원칙 <small className="ep-muted">모든 장면에 적용</small></h2>
              {library.principles.map((p) => (
                <div key={p.id} className="ep-rule">
                  <div><strong>{p.name}</strong><small>{p.summary.split(".")[0]}</small></div>
                  <div className="ep-seg" role="radiogroup" aria-label={`${p.name} 세기`}>
                    {LEVELS.map((l) => (
                      <button key={l.id} role="radio" aria-checked={(draft.principles[p.id] ?? "mid") === l.id}
                        className={(draft.principles[p.id] ?? "mid") === l.id ? "on" : ""}
                        onClick={() => setDraft({ ...draft, principles: { ...draft.principles, [p.id]: l.id } })}>{l.label}</button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}
      {editing && draft && (
        <footer className="ep-row ep-footer">
          <span className="ep-muted">레시피는 목표치예요. 대본을 직접 고쳐도 강제로 바꾸지 않아요.</span>
          <span className="ep-spacer" />
          <button className="ep-btn ghost" onClick={() => context.go("topic")}>주제 다시 고르기</button>
          <button className="ep-btn big" disabled={funSum(draft.fun) !== 100 || !!job.busy} onClick={() => use(draft)}>이 레시피로 대본 받기 →</button>
        </footer>
      )}
    </main>
  );
}
