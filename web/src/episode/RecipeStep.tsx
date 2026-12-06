import { useEffect, useState, type CSSProperties } from "react";
import { api } from "../api";
import { needsSettings } from "./aiRules";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import { FUN_IDS, type FunId, type FunMix, type PrincipleLevel, type Recipe, type RecipeLibrary } from "./episodeTypes";
import JobProgress from "./JobProgress";
import { applyPreset, funSum, setFun } from "./recipeRules";
import { redraftAsks, redraftLoss, redraftQuestion } from "./scriptRules";
import Disclosure from "./ui/Disclosure";
import StepHero, { Arrow } from "./ui/StepHero";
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

/** The two biggest kinds of fun in a mix, as one short line ("웃음 · 긴장 중심"). */
function flavour(fun: FunMix, library: RecipeLibrary) {
  const top = [...library.fun].filter((f) => fun[f.id] > 0).sort((a, b) => fun[b.id] - fun[a.id]).slice(0, 2);
  return top.length ? `${top.map((f) => `${f.emoji} ${f.name}`).join(" · ")} 중심` : "";
}

/** Mood of the episode, opened from the outline: a few ready-made moods to switch to, the AI's suggestion when asked
 *  for, and the full mixer (ratios, skeleton, scene principles, techniques) in a fold. Opening it starts nothing. */
export default function RecipeStep({ context }: { context: EpisodeContext }) {
  const episode = episodeOf(context.project);
  const job = useEpisodeJob(context);
  const [library, setLibrary] = useState<RecipeLibrary | null>(null);
  const [draft, setDraft] = useState<Recipe | null>(episode.recipe ?? episode.recipeSuggestion);

  useEffect(() => {
    api<RecipeLibrary>("/api/episode/library").then(setLibrary).catch((e) => job.setError((e as Error).message));
  }, []);
  useEffect(() => {
    if (!draft && (episode.recipe || episode.recipeSuggestion)) setDraft(episode.recipe ?? episode.recipeSuggestion);
  }, [episode.recipe, episode.recipeSuggestion]);

  /** The mood takes effect with a new outline. On an episode that has one, it changes only when the new one arrives. */
  async function use(recipe: Recipe) {
    const project = context.project!;
    if (project.scenes.length) {
      if (redraftAsks(project) && !window.confirm(redraftQuestion(redraftLoss(project), !!episode.confirmedAt))) return;
      if (await job.begin("episode-draft", { replace: true, recipe })) context.go("outline");
      return;
    }
    const updated = await job.act("recipe-apply", { recipe });
    if (updated && (await job.begin("episode-draft"))) context.go("outline", updated);
  }
  if (!library) return <main className="ep-page"><section className="ep-panel"><p className="ep-muted">재료를 꺼내는 중이에요…</p></section></main>;
  const suggestion = episode.recipeSuggestion;
  const thinking = job.busy === "recipe-suggest";
  const name = (kind: "skeletons" | "techniques" | "principles", id: string) => library[kind].find((x) => x.id === id)?.name ?? id;
  const ready = !!draft && funSum(draft.fun) === 100;
  const fromAi = !!draft && !!suggestion && draft.presetId == null && draft.reason === suggestion.reason;
  const preset = draft?.presetId ? library.presets.find((p) => p.id === draft.presetId) : null;
  const say = thinking ? "주제를 보고 어떤 재미를 섞을지 고민 중이에요…"
    : draft?.reason ? draft.reason
    : preset ? `«${preset.name}» 느낌으로 줄거리를 쓸게요.`
    : draft ? "직접 고른 배합이에요. 이 느낌으로 줄거리를 쓸게요." : "분위기를 하나 고르면 그 느낌으로 줄거리를 써요.";

  return (
    <main className="ep-page">
      <div className="ep-row">
        <button className="ep-btn soft" onClick={() => context.go("outline")}>← 줄거리로</button>
      </div>
      <StepHero mood={job.error ? "sorry" : thinking ? "thinking" : "mix"} title={<>어떤 분위기로 만들까요? {fromAi && <span className="ep-badge">AI 추천</span>}</>} say={say}>
        {job.view && <JobProgress job={job.view} />}
        {draft && <div className="ep-mixcard"><FunBar fun={draft.fun} library={library} /></div>}
        {job.error && (
          <div className="ep-error" role="alert">
            {job.error}
            {needsSettings(job.errorCode) && <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>}
          </div>
        )}
        <div className="ep-row">
          <button className="ep-btn big cta" disabled={!ready || !!job.busy} onClick={() => draft && use(draft)}>이 분위기로 줄거리 받기 <Arrow /></button>
          {!suggestion && !thinking && <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => job.start("recipe-suggest")}>✨ AI 추천 받기</button>}
          {draft && !ready && <span className="ep-chip bad">재미 비율의 합을 100으로 맞춰 주세요 (지금 {funSum(draft.fun)})</span>}
        </div>
      </StepHero>

      <section className="ep-moods" aria-label="다른 분위기 고르기">
        {suggestion && (
          <button className={`ep-mood${fromAi ? " sel" : ""}`} aria-pressed={fromAi} style={{ "--i": 0 } as CSSProperties} onClick={() => setDraft(suggestion)}>
            <strong>✨ AI 추천</strong>
            <small>{flavour(suggestion.fun, library)}</small>
            <FunBar fun={suggestion.fun} library={library} slim />
          </button>
        )}
        {library.presets.map((p, i) => (
          <button key={p.id} className={`ep-mood${draft?.presetId === p.id ? " sel" : ""}`} aria-pressed={draft?.presetId === p.id} style={{ "--i": i + 1 } as CSSProperties}
            onClick={() => setDraft({ ...applyPreset(library, p.id), techniques: draft?.techniques ?? [] })}>
            <strong>{p.name}</strong>
            <small>{flavour(p.fun, library)}</small>
            <FunBar fun={p.fun} library={library} slim />
          </button>
        ))}
      </section>

      {draft && (
        <Disclosure title="세부 조정" open={context.expert}
          hint={`${name("skeletons", draft.skeleton)}${draft.techniques.length ? ` · 기법 ${draft.techniques.length}개` : ""} · 재미 비율과 장면 원칙을 직접 정해요`}>
          <div className="ep-recipe-editor">
            <div className="ep-mix">
              <div className="ep-row">
                <h2>재미 비율</h2>
                <span className="ep-muted">막대를 끌어서 조절해요</span>
                <span className="ep-spacer" />
                <span className={`ep-chip ${funSum(draft.fun) === 100 ? "on" : "bad"}`}>합 {funSum(draft.fun)}</span>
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
              <div className="ep-panel">
                <h2>이야기 뼈대 <small className="ep-muted">하나만 골라요</small></h2>
                <div className="ep-presets">
                  {library.skeletons.map((s) => (
                    <button key={s.id} className={`ep-bone${draft.skeleton === s.id ? " sel" : ""}`} aria-pressed={draft.skeleton === s.id}
                      onClick={() => setDraft({ ...draft, skeleton: s.id })}>
                      {s.name}<small>{s.summary.split(".")[0]}</small>
                    </button>
                  ))}
                </div>
              </div>
              <div className="ep-panel">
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
          </div>
          <p className="ep-muted">분위기는 목표예요. 대본을 직접 고쳐도 강제로 바꾸지 않아요.</p>
        </Disclosure>
      )}
    </main>
  );
}
