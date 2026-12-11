import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { api } from "../api";
import type { AssetPack, AssetPackList, Model3D, ModelListing } from "./episodeTypes";
import {
  DEFAULT_HEIGHT, FETCH_NOTE, HEIGHT_HINTS, KEY_HINT, KIND_NAMES, MAX_PACKS, PHASE_CHIPS, RELEASE, STUCK, UNCERTAIN, costLine, draftBody,
  draftProblem, emptyDraft, emptyFileDraft, fileBody, fileProblem, looksStuck, makeAction, modelFacts, modelPhase, movesLine, newQuoteUsd,
  owedLine, packRows, partsLine, removable, spentLine, stepsLine, stepsOf, toggleMove, togglePack, usdText,
  type ClipDraft, type FileDraft, type KitFields, type ModelDraft,
} from "./gameKitRules";
import Disclosure from "./ui/Disclosure";
import { useModels, type ModelRun, type Models, type ModelsError } from "./useModels";
import { payArmed } from "./voiceRules";

const PATH_HINT = "파일의 전체 경로를 붙여 넣어요. 탐색기에서 파일을 오른쪽 클릭하고 [경로로 복사]를 누르면 돼요.";
const PICK_HINT = "[고르기]로 파일을 고르거나, 파일의 전체 경로를 붙여 넣어요.";

/** The packages Unity already downloaded to this PC, as a checklist. Nothing is downloaded or unpacked here: the
 *  ticked ids are saved with the series and the engine unpacks them before a scene is built. */
function Packs({ chosen, onChange }: { chosen: string[]; onChange: (chosen: string[]) => void }) {
  const [packs, setPacks] = useState<AssetPack[] | null>(null);
  const [error, setError] = useState("");
  const load = () => {
    setError("");
    api<AssetPackList>("/api/asset-packs").then((r) => setPacks(r.packs), (e) => setError((e as Error).message));
  };
  useEffect(load, []);
  const rows = packRows(packs ?? [], chosen);
  const full = chosen.length >= MAX_PACKS;
  return (
    <div className="ep-kit-part">
      <div className="ep-row">
        <h3>내 유니티 에셋</h3>
        {chosen.length > 0 && <span className="ep-chip quiet">{chosen.length}개 골랐어요</span>}
        <span className="ep-spacer" />
        <button className="ep-link" type="button" onClick={load}>다시 보기</button>
      </div>
      <p className="ep-muted">고른 에셋은 AI가 게임을 고치기 전에 앱이 게임에 풀어 넣고, 어떤 프리팹이 들어 있는지 AI에게 알려 줘요.</p>
      {error ? (
        // The list could not be read: what was chosen before stays as it is.
        <div className="ep-error" role="alert">{error}{chosen.length > 0 && ` 골라 둔 에셋 ${chosen.length}개는 그대로 둘게요.`}</div>
      ) : packs === null ? <p className="ep-muted">이 PC에 있는 에셋을 살펴보는 중이에요…</p>
        : !rows.length ? <p className="ep-muted">유니티의 Package Manager(My Assets)에서 내려받은 에셋이 여기에 나타나요.</p>
        : (
          <div className="ep-kit-packs" role="group" aria-label="내 유니티 에셋">
            {rows.map((row) => (
              <label key={row.id} className="ep-toggle">
                <input type="checkbox" checked={row.checked} disabled={!row.checked && full} onChange={() => onChange(togglePack(chosen, row.id))} />
                <span>{row.name}<small className={row.missing ? "ep-warn" : undefined}>{row.note}</small></span>
              </label>
            ))}
          </div>
        )}
      {full && <small className="ep-muted">에셋은 {MAX_PACKS}개까지 고를 수 있어요.</small>}
    </div>
  );
}

type Basics = Pick<ModelDraft, "name" | "label" | "prompt" | "kind" | "height">;

/** What both ways of adding a model ask: its name in the game, the name people see, what it is, its kind and size. */
function BasicFields({ draft, set, words }: {
  draft: Basics; set: (patch: Partial<Basics>) => void; words: { label: string; placeholder: string; hint: string };
}) {
  return (
    <>
      <label className="ep-field">
        이름 (영문)
        <input value={draft.name} maxLength={31} spellCheck={false} placeholder="예: Hero" onChange={(e) => set({ name: e.target.value.trim() })} />
        <small>게임에서 프리팹 이름이 돼요. 영어 글자로 시작해요.</small>
      </label>
      <label className="ep-field">
        보이는 이름
        <input value={draft.label} maxLength={40} placeholder="예: 주인공" onChange={(e) => set({ label: e.target.value })} />
        <small>비워 두면 왼쪽 이름을 그대로 써요.</small>
      </label>
      <label className="ep-field wide">
        {words.label}
        <textarea value={draft.prompt} maxLength={800} rows={2} placeholder={words.placeholder} onChange={(e) => set({ prompt: e.target.value })} />
        <small>{words.hint}</small>
      </label>
      <div className="ep-field">
        종류
        <div className="ep-row" role="radiogroup" aria-label="종류">
          {(["prop", "character"] as const).map((k) => (
            <button key={k} type="button" role="radio" aria-checked={draft.kind === k} className={`ep-chip${draft.kind === k ? " on" : ""}`}
              onClick={() => set({ kind: k })}>{KIND_NAMES[k]}</button>
          ))}
        </div>
      </div>
      <label className="ep-field">
        크기 (m)
        <input value={draft.height} inputMode="decimal" placeholder={String(DEFAULT_HEIGHT[draft.kind])} onChange={(e) => set({ height: e.target.value })} />
        <small>{HEIGHT_HINTS[draft.kind]}</small>
      </label>
    </>
  );
}

/** A new model from words. Adding it costs nothing; the amount [만들기] will ask for is shown before it is added. */
function AddForm({ listing, busy, error, onAdd }: {
  listing: ModelListing; busy: string; error: ModelsError | null; onAdd: (spec: object) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState<ModelDraft>(() => emptyDraft(listing.defaultMoves));
  const problem = draftProblem(draft, listing.models.map((m) => m.name), listing.maxMoves);
  const typed = !!(draft.name || draft.label.trim() || draft.prompt.trim() || draft.height.trim());
  const quote = newQuoteUsd(listing.prices, draft.kind);
  const full = draft.moves.length >= listing.maxMoves;
  async function add() {
    if (!problem && (await onAdd(draftBody(draft)))) setDraft(emptyDraft(listing.defaultMoves));
  }
  return (
    <div className="ep-kit-form" role="group" aria-label="글로 모델 더하기">
      <h4 className="wide">글로 모델 더하기</h4>
      <BasicFields draft={draft} set={(patch) => setDraft({ ...draft, ...patch })}
        words={{ label: "생김새를 글로", placeholder: "예: 네온 불빛이 나는 사무라이 로봇", hint: "이 글로 컨셉 그림을 먼저 그리고, 그 그림으로 3D 모델을 만들어요." }} />
      {draft.kind === "character" && (
        <div className="ep-field wide">
          <span>움직임 <small>{draft.moves.length}/{listing.maxMoves}개 골랐어요 · 걷기와 달리기는 늘 같이 와요</small></span>
          <div className="ep-kit-moves" role="group" aria-label="움직임">
            {listing.moves.map((move) => {
              const on = draft.moves.includes(move.id);
              return (
                <button key={move.id} type="button" aria-pressed={on} className={`ep-chip${on ? " on" : full ? " dim" : ""}`}
                  onClick={() => setDraft({ ...draft, moves: toggleMove(draft.moves, move.id, listing.maxMoves) })}>{move.label}</button>
              );
            })}
          </div>
        </div>
      )}
      <div className="ep-row wide">
        <span className="ep-kit-quote">
          {quote !== null
            ? <>만들 때 <b>{usdText(quote)}</b>가 들어요 ({partsLine(listing.prices, draft.kind, stepsOf(draft.kind))}). 더하기만 해서는 돈이 들지 않아요.{listing.imageModel && <small> 컨셉 그림 모델: {listing.imageModel}</small>}</>
            : "더하기만 해서는 돈이 들지 않아요. 값은 [만들기]를 누르면 먼저 보여 줘요."}
          {quote !== null && listing.priceAsOf && <small> fal.ai 값, {listing.priceAsOf} 기준</small>}
        </span>
        <button className="ep-btn ghost" type="button" disabled={!!problem || !!busy} onClick={() => void add()}>{busy === "add" ? "더하는 중…" : "더하기"}</button>
      </div>
      {typed && problem && <small className="ep-warn wide">{problem}</small>}
      {error?.at === "add" && <div className="ep-error wide" role="alert">{error.text}</div>}
    </div>
  );
}

/** A model the creator already has, as files on this PC. The form lives in a fold, so its text is kept by the caller. */
function FileForm({ draft, setDraft, taken, busy, error, onBring }: {
  draft: FileDraft; setDraft: Dispatch<SetStateAction<FileDraft>>; taken: string[]; busy: string; error: ModelsError | null;
  onBring: (files: object) => Promise<boolean>;
}) {
  const desktop = window.aionDesktop;
  const problem = fileProblem(draft, taken);
  const typed = !!(draft.name || draft.model.trim());
  const set = (patch: Partial<FileDraft>) => setDraft((d) => ({ ...d, ...patch }));
  const setClip = (index: number, patch: Partial<ClipDraft>) =>
    setDraft((d) => ({ ...d, clips: d.clips.map((clip, i) => (i === index ? { ...clip, ...patch } : clip)) }));
  /** The desktop's own file window: the picture-and-video kind serves for the picture, the model kind for the rest. */
  async function pick(kind: "media" | "model", use: (path: string) => void) {
    const chosen = await desktop?.chooseFile?.(kind);
    if (chosen) use(chosen);
  }
  async function bring() {
    if (!problem && (await onBring(fileBody(draft)))) setDraft(emptyFileDraft());
  }
  return (
    <div className="ep-kit-form" role="group" aria-label="파일로 넣기">
      <BasicFields draft={draft} set={set}
        words={{ label: "어떤 모델인가요? (선택)", placeholder: "예: 붉은 도리이", hint: "AI가 게임을 고칠 때 읽어요." }} />
      <div className="ep-field wide">
        <label htmlFor="ep-model-file">모델 파일 (.glb · .fbx)</label>
        <div className="ep-row">
          <input id="ep-model-file" style={{ flex: 1 }} value={draft.model} spellCheck={false} placeholder="예: D:\모델\hero.fbx"
            onChange={(e) => set({ model: e.target.value })} />
          {desktop?.chooseFile && <button className="ep-btn ghost" type="button" onClick={() => void pick("model", (model) => set({ model }))}>고르기</button>}
        </div>
        <small>{desktop?.chooseFile ? PICK_HINT : PATH_HINT}</small>
      </div>
      <div className="ep-field wide">
        <label htmlFor="ep-model-concept">그림 파일 (선택 · PNG · JPG)</label>
        <div className="ep-row">
          <input id="ep-model-concept" style={{ flex: 1 }} value={draft.concept} spellCheck={false} placeholder="예: D:\모델\hero.png"
            onChange={(e) => set({ concept: e.target.value })} />
          {desktop?.chooseFile && <button className="ep-btn ghost" type="button" onClick={() => void pick("media", (concept) => set({ concept }))}>고르기</button>}
        </div>
      </div>
      {draft.kind === "character" && (
        <div className="ep-field wide">
          움직임 파일 (선택)
          {draft.clips.map((clip, i) => (
            <div className="ep-row" key={i}>
              <input style={{ width: 130 }} value={clip.name} maxLength={31} spellCheck={false} placeholder="이름 (예: Run)" aria-label={`움직임 ${i + 1} 이름`}
                onChange={(e) => setClip(i, { name: e.target.value })} />
              <input style={{ flex: 1 }} value={clip.path} spellCheck={false} placeholder="예: D:\모델\run.fbx" aria-label={`움직임 ${i + 1} 파일 경로`}
                onChange={(e) => setClip(i, { path: e.target.value })} />
              {desktop?.chooseFile && <button className="ep-btn ghost" type="button" aria-label={`움직임 ${i + 1} 파일 고르기`}
                onClick={() => void pick("model", (path) => setClip(i, { path }))}>고르기</button>}
              <button className="ep-x" type="button" aria-label={`움직임 ${i + 1} 빼기`}
                onClick={() => setDraft((d) => ({ ...d, clips: d.clips.filter((_, at) => at !== i) }))}>✕</button>
            </div>
          ))}
          <button className="ep-link ep-kit-start" type="button" onClick={() => setDraft((d) => ({ ...d, clips: [...d.clips, { name: "", path: "" }] }))}>+ 움직임 파일 더하기</button>
          <small>움직임 하나에 파일 하나예요. 이름은 게임에서 그 움직임을 부르는 이름이 돼요.</small>
        </div>
      )}
      <div className="ep-row wide">
        <span className="ep-kit-quote">파일은 앱 폴더로 복사해요. 원래 파일은 그대로 있어요.</span>
        <button className="ep-btn ghost" type="button" disabled={!!problem || !!busy} onClick={() => void bring()}>{busy === "import" ? "넣는 중…" : "넣기"}</button>
      </div>
      {typed && problem && <small className="ep-warn wide">{problem}</small>}
      {error?.at === "import" && <div className="ep-error wide" role="alert">{error.text}</div>}
    </div>
  );
}

/** How far the job that makes this model is. */
function RunLine({ run }: { run: ModelRun }) {
  const percent = Math.round(Math.max(0, Math.min(1, run.fraction)) * 100);
  return (
    <div className="ep-model-run" role="status">
      <span className="ep-setup-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
        <span style={{ width: `${Math.max(6, percent)}%` }} />
      </span>
      <span>{run.queued ? "앞선 작업이 끝나길 기다리는 중이에요" : run.message || "시작하는 중이에요"}</span>
      <small>시간이 꽤 걸려요. 이 창을 닫아도 계속 만들어요.</small>
    </div>
  );
}

/** One model: its picture, what it is, where it stands, and what can be done about it now. Paying takes two presses
 *  (the amount is shown and asked about first), and so does taking a model out. */
function ModelCard({ model, listing, seriesId, models }: { model: Model3D; listing: ModelListing; seriesId: string; models: Models }) {
  const [ask, setAsk] = useState<{ what: "pay"; usd: number; at: number } | { what: "remove" } | null>(null);
  const [noPicture, setNoPicture] = useState(false);
  const run = models.runs[model.id];
  const now = Date.now();
  const phase = modelPhase(model, now);
  const action = makeAction(model, phase);
  const chip = PHASE_CHIPS[phase];
  const locked = !!models.busy || !!run;
  const noKey = !listing.falConnected;
  // The amount asked about is the one that is paid: a list read in between with another amount starts over.
  const paying = ask?.what === "pay" && action?.kind === "pay" && action.usd === ask.usd ? ask : null;
  const parts = owedLine(listing.prices, model);
  const spent = spentLine(model, phase);
  const lines = [modelFacts(model), movesLine(model), stepsLine(model, phase), costLine(model, phase)].filter(Boolean);
  const picture = `/api/series/${encodeURIComponent(seriesId)}/models/${encodeURIComponent(model.id)}/image?v=${encodeURIComponent(model.updatedAt ?? "")}`;
  function pay() {
    if (!paying || !payArmed(paying.at, Date.now())) return;
    setAsk(null);
    void models.make(model.id, paying.usd);
  }
  return (
    <li className={`ep-model ${run ? "working" : phase}`}>
      {model.files?.concept && !noPicture
        ? <img className="ep-model-pic" src={picture} alt={`${model.label} 컨셉 그림`} onError={() => setNoPicture(true)} />
        : <span className="ep-model-pic" aria-hidden>{model.kind === "character" ? "🧍" : "📦"}</span>}
      <div className="ep-model-body">
        <div className="ep-row">
          <strong>{model.label}</strong>
          <span className={`ep-chip ${run ? PHASE_CHIPS.working.tone : chip.tone}`}>{run ? PHASE_CHIPS.working.label : chip.label}</span>
        </div>
        {lines.map((line) => <small key={line}>{line}</small>)}
        {run ? <RunLine run={run} /> : phase === "working" ? <small>다 만들면 여기에 나타나요. 이 창을 닫아도 계속 만들어요.</small> : (
          <>
            {looksStuck(model, now) && <small className="ep-warn">{STUCK}</small>}
            {phase !== "ready" && model.error && <small className="ep-warn">{model.error}</small>}
            {phase === "uncertain" && <small className="ep-warn">{UNCERTAIN}</small>}
            {action?.kind === "blocked" && <small className="ep-warn">{action.why}</small>}
            {action?.kind === "fetch" && <small>{FETCH_NOTE}</small>}
            {models.error?.at === model.id && <div className="ep-error" role="alert">{models.error.text}</div>}
            {paying ? (
              <div className="ep-row">
                <span className="ep-kit-quote">fal.ai에 <b>{usdText(paying.usd)}</b>를 내요{parts && ` (${parts})`}. 만들까요?</span>
                <button className="ep-btn" type="button" disabled={locked} onClick={pay}>{usdText(paying.usd)} 결제하고 만들기</button>
                <button className="ep-link" type="button" onClick={() => setAsk(null)}>취소</button>
              </div>
            ) : ask?.what === "remove" ? (
              <div className="ep-row">
                <span className="ep-kit-quote">
                  앱에 둔 이 모델의 파일이 지워져요{spent && ` (${spent})`}. 게임에 이미 넣은 파일은 그대로 있어요.
                </span>
                <button className="ep-btn rec" type="button" disabled={locked} onClick={() => { setAsk(null); void models.remove(model.id); }}>빼기</button>
                <button className="ep-link" type="button" onClick={() => setAsk(null)}>취소</button>
              </div>
            ) : (
              <div className="ep-row">
                {phase === "uncertain" && <button className="ep-btn ghost" type="button" disabled={locked} onClick={() => void models.release(model.id)}>{RELEASE}</button>}
                {action?.kind === "pay" && (
                  <button className="ep-btn" type="button" disabled={locked || noKey} onClick={() => setAsk({ what: "pay", usd: action.usd, at: Date.now() })}>{action.label}</button>
                )}
                {action?.kind === "fetch" && (
                  <button className="ep-btn" type="button" disabled={locked || noKey} onClick={() => void models.make(model.id, model.quoteUsd)}>{action.label}</button>
                )}
                {removable(model) && <button className="ep-btn soft" type="button" disabled={locked} onClick={() => setAsk({ what: "remove" })}>빼기</button>}
              </div>
            )}
          </>
        )}
      </div>
    </li>
  );
}

/** The series' 3D models: the cards, a form that adds one from words, and a fold that brings one in as files. These
 *  are kept by the engine the moment they change (not by the dialog's [저장]). */
function Models3D({ seriesId }: { seriesId: string }) {
  const models = useModels(seriesId);
  const [files, setFiles] = useState<FileDraft>(emptyFileDraft);
  const { listing, error } = models;
  if (!listing)
    return (
      <div className="ep-kit-part">
        <h3>3D 모델</h3>
        {error
          ? <div className="ep-error" role="alert">{error.text}<button className="ep-link" type="button" onClick={models.reload}>다시 불러오기</button></div>
          : <p className="ep-muted">3D 모델을 살펴보는 중이에요…</p>}
      </div>
    );
  return (
    <div className="ep-kit-part">
      <h3>3D 모델</h3>
      <p className="ep-muted">
        글로 설명하면 fal.ai가 3D 모델을 만들어요. 다 만든 모델은 AI가 게임을 고치기 전에 게임의 {listing.gameFolder} 폴더에 들어가요.
        모델은 더하거나 빼는 대로 바로 저장돼요.
      </p>
      {!listing.falConnected && <p className="ep-kit-note">{listing.needKey} {KEY_HINT}</p>}
      {error?.at === "" && <div className="ep-error" role="alert">{error.text}</div>}
      {listing.models.length > 0 && (
        <ul className="ep-kit-models">
          {listing.models.map((model) => <ModelCard key={model.id} model={model} listing={listing} seriesId={seriesId} models={models} />)}
        </ul>
      )}
      <AddForm listing={listing} busy={models.busy} error={error} onAdd={models.add} />
      <Disclosure title="파일로 넣기" hint="이미 가진 .glb · .fbx 모델">
        <FileForm draft={files} setDraft={setFiles} taken={listing.models.map((m) => m.name)} busy={models.busy} error={error} onBring={models.bring} />
      </Disclosure>
    </div>
  );
}

/** 게임 재료: what a Unity series brings into its game before the AI builds, and how its clips are filmed
 *  (studio/gamekit.py). The switch and the packages are fields of the series: they go to `onChange` and are saved by
 *  the dialog's [저장]. The 3D models are the engine's own list and change at once. */
export default function GameKit({ seriesId, kit, onChange }: { seriesId: string; kit: KitFields; onChange: (kit: KitFields) => void }) {
  return (
    <section className="ep-dialog-sect ep-kit" aria-label="게임 재료">
      <label className="ep-toggle ep-switch">
        <input type="checkbox" role="switch" checked={kit.clipUi} onChange={(e) => onChange({ ...kit, clipUi: e.target.checked })} />
        <span>게임 화면 글자도 같이 찍기<small>체력 바나 콤보 숫자처럼 게임이 그리는 글자가 장면 영상에 그대로 보여요. 꺼 두면 지금처럼 글자 없이 찍어요.</small></span>
      </label>
      <Packs chosen={kit.assetPacks} onChange={(assetPacks) => onChange({ ...kit, assetPacks })} />
      <Models3D seriesId={seriesId} />
    </section>
  );
}
