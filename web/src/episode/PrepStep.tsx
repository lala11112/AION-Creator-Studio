import { useEffect, useRef, useState } from "react";
import type { EpisodeContext } from "./EpisodeApp";
import { episodeOf } from "./episodeSteps";
import type { FreeSound, GameSound, Model3D, ModelPrices, NeedItem } from "./episodeTypes";
import { FETCH_NOTE, KEY_HINT, RELEASE, UNCERTAIN, usdText } from "./gameKitRules";
import JobProgress from "./JobProgress";
import { firstSentence } from "./outlineRules";
import {
  KIND_WORDS, STATE_CHIPS, asksPrep, basicHint, basicLabel, makeLabel, needState, needUsd, prepSay, prepSummary, sceneWords, startHint,
  type Linked, type NeedState,
} from "./prepRules";
import { needsSettings } from "./aiRules";
import StepHero, { Arrow, SORRY } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";
import { useModels, type ModelRun } from "./useModels";
import { useSounds } from "./useSounds";
import { payArmed } from "./voiceRules";
import "./prep.css";

type Pay = { usd: number; only?: "image"; at: number };

/** 재료 고르기: after the outline and before the build. The AI lists the 3D models, music and sound effects the scenes
 *  need, each with why; the creator chooses for each to have fal.ai make it or to go without (basic shapes, the app's
 *  own free sounds). Choosing is free. Money leaves only on a card's own paid button, for the amount it shows. */
export default function PrepStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const series = context.currentSeries;
  const episode = episodeOf(project);
  const needs = episode.needs ?? null;
  const job = useEpisodeJob(context);
  const models = useModels(series?.id ?? "");
  const sounds = useSounds(series?.id ?? "");
  const unity = asksPrep(series);
  const asked = useRef(false);

  // Opening the screen with no list yet asks the AI once: this is the step's own work, like the outline's draft.
  useEffect(() => {
    if (!unity || needs || asked.current || !project.scenes.length) return;
    asked.current = true;
    void job.start("needs-suggest");
  }, [unity, needs, project.scenes.length]);
  // A new list (and, for a series that goes without fal.ai, the free sounds it already picked) changes both lists.
  useEffect(() => {
    if (!needs?.askedAt) return;
    models.reload();
    sounds.reload();
  }, [needs?.askedAt]);

  if (!unity) {
    return (
      <main className="ep-page narrow">
        <StepHero compact mood="thumbsup" title="이 시리즈는 고를 재료가 없어요" say="재료 고르기는 유니티 게임 시리즈에서 해요.">
          <div className="ep-go"><button className="ep-btn big cta" onClick={() => context.go("outline")}>줄거리로 <Arrow /></button></div>
        </StepHero>
      </main>
    );
  }

  const items = needs?.items ?? [];
  const prices = models.listing?.prices ?? null;
  const linkedOf = (item: NeedItem): Linked | null =>
    (item.kind === "model" ? models.listing?.models.find((m) => m.id === item.refId) : sounds.listing?.sounds.find((s) => s.id === item.refId)) ?? null;
  const runOf = (item: NeedItem): ModelRun | null => (item.refId ? (item.kind === "model" ? models.runs : sounds.runs)[item.refId] ?? null : null);
  const freeOf = (item: NeedItem): FreeSound | null => {
    if (item.kind === "model") return null;
    const linked = linkedOf(item) as GameSound | null;
    const id = linked?.source === "free" ? linked.free : item.free;
    return sounds.listing?.free[item.kind].find((f) => f.id === id) ?? (item.kind === "music" && !item.free ? sounds.listing?.free.music[0] ?? null : null);
  };
  const rows = items.map((item) => {
    const linked = linkedOf(item);
    const state = needState(item, linked, !!runOf(item));
    return { item, linked, state, usd: linked && linked.source === "fal" ? linked.quoteUsd : needUsd(item, prices) };
  });
  const summary = prepSummary(rows);
  const say = prepSay(items.length, summary);
  const finding = job.busy === "needs-suggest";
  const connected = models.listing?.falConnected ?? sounds.listing?.falConnected ?? false;

  async function choose(item: NeedItem, choice: NeedItem["choice"]) {
    if (item.choice === choice) return;
    if (!(await job.act("needs-choose", { id: item.id, choice }))) return;
    (item.kind === "model" ? models : sounds).reload();
  }
  async function allBasic() {
    for (const row of rows) {
      if (row.state === "open" || row.state === "chosen") {
        if (!(await job.act("needs-choose", { id: row.item.id, choice: "basic" }))) break;
      }
    }
    models.reload();
    sounds.reload();
  }
  async function start() {
    if (episode.confirmedAt) return context.go("board");
    if (!(await job.act("needs-decide"))) return;
    const updated = await job.act("episode-confirm");
    if (!updated) return;
    context.autoBuild.arm();        // the same press as the outline's [이대로 만들기] in a series that chooses nothing
    context.go("board", updated);
  }

  const title = finding ? "필요한 재료를 찾고 있어요" : !needs ? "재료를 찾아볼까요?" : items.length ? "무엇을 새로 만들까요?" : "새로 만들 재료가 없어요";
  return (
    <main className="ep-page narrow">
      <button className="ep-link ep-back" onClick={() => context.go("outline")}>← 줄거리로</button>
      <StepHero compact mood={job.error ? "sorry" : finding ? "search" : say.mood} title={title}
        say={job.error ? SORRY : finding ? "장면마다 뭐가 필요한지 AI랑 살펴보고 있어요." : !needs ? "만들기 전에 재료부터 같이 골라요." : say.text}>
        {finding && job.view && <JobProgress job={job.view} heroTitle={title} />}
        {finding && <button className="ep-link" onClick={job.cancel}>그만두기</button>}
        {job.error && (
          <div className="ep-error" role="alert">
            {needsSettings(job.errorCode) ? job.error : firstSentence(job.error)}
            {needsSettings(job.errorCode) && <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>}
          </div>
        )}
        {!finding && needs && items.length > 0 && (
          <>
            <p className="ep-need-lead ep-wide">
              AI가 줄거리를 읽고 고른 재료예요. 하나씩 <b>돈을 내고 만들지</b>, 지금은 <b>무료로 갈지</b> 골라 주세요. 고르는 것만으로는 돈이 나가지 않아요.
            </p>
            {!connected && (
              <p className="ep-kit-note ep-wide">
                {models.listing?.needKey ?? "fal.ai 키를 연결하면 글로 3D 모델과 소리를 만들 수 있어요."} {KEY_HINT}{" "}
                <button className="ep-link" onClick={() => context.openSettings(() => { models.reload(); sounds.reload(); })}>설정 열기</button>
              </p>
            )}
            <ul className="ep-needs ep-wide">
              {rows.map(({ item, linked, state, usd }) => (
                <NeedCard key={item.id} item={item} linked={linked} state={state} usd={usd} run={runOf(item)} free={freeOf(item)} prices={prices}
                  seriesId={series!.id} connected={connected} busy={!!job.busy}
                  error={(item.kind === "model" ? models.error : sounds.error)?.at === item.refId ? (item.kind === "model" ? models.error : sounds.error)!.text : ""}
                  audioUrl={sounds.audioUrl} onChoose={(choice) => void choose(item, choice)}
                  onPay={(amount, only) => (item.kind === "model" ? void models.make(item.refId!, amount, only) : void sounds.make(item.refId!, amount))}
                  onRelease={() => (item.kind === "model" ? void models.release(item.refId!) : void sounds.release(item.refId!))} />
              ))}
            </ul>
          </>
        )}
        {!finding && needs && (
          <div className="ep-go">
            <button className="ep-btn big cta" disabled={!!job.busy || summary.making > 0} onClick={() => void start()}>
              {episode.confirmedAt ? "제작으로" : "이대로 만들기"} <Arrow />
            </button>
            {!episode.confirmedAt && <small className="ep-muted">{startHint(summary)}</small>}
            {summary.usd > 0 && <small className="ep-muted">만들기로 하고 아직 안 만든 것: 약 {usdText(summary.usd)}</small>}
          </div>
        )}
        {!finding && !needs && (
          <div className="ep-go"><button className="ep-btn big cta" disabled={!!job.busy} onClick={() => void job.start("needs-suggest")}>재료 찾기 <Arrow /></button></div>
        )}
        {!finding && needs && (
          <div className="ep-links">
            {rows.some((r) => r.state === "open" || r.state === "chosen") && <button className="ep-link" disabled={!!job.busy} onClick={() => void allBasic()}>전부 무료로 가기</button>}
            <button className="ep-link" disabled={!!job.busy || summary.making > 0} onClick={() => void job.start("needs-suggest")}>재료 다시 찾기</button>
          </div>
        )}
      </StepHero>
    </main>
  );
}

/** One thing the scenes need: its picture, why, and the choice. */
function NeedCard({ item, linked, state, usd, run, free, prices, seriesId, connected, busy, error, audioUrl, onChoose, onPay, onRelease }: {
  item: NeedItem; linked: Linked | null; state: NeedState; usd: number | null; run: ModelRun | null; free: FreeSound | null;
  prices: ModelPrices | null; seriesId: string; connected: boolean; busy: boolean; error: string;
  audioUrl: (id: string) => string; onChoose: (choice: NeedItem["choice"]) => void;
  onPay: (usd: number, only?: "image") => void; onRelease: () => void;
}) {
  const [pay, setPay] = useState<Pay | null>(null);
  const [noPicture, setNoPicture] = useState(false);
  const words = KIND_WORDS[item.kind];
  const chip = STATE_CHIPS[state];
  const model = item.kind === "model" ? (linked as Model3D | null) : null;
  const sound = item.kind !== "model" ? (linked as GameSound | null) : null;
  const picture = model?.files?.concept && !noPicture
    ? `/api/series/${encodeURIComponent(seriesId)}/models/${encodeURIComponent(model.id)}/image?v=${encodeURIComponent(model.updatedAt ?? "")}` : "";
  const scenes = sceneWords(item.scenes);
  const made = state === "ready";
  const making = state === "making";
  const wantsMake = item.choice === "make" || made || making;
  const fetching = !!linked && linked.source === "fal" && linked.quoteUsd === 0 && !made;   // sent before: its answer is fetched, nothing new is paid
  const sketchUsd = model && state === "chosen" && prices ? prices.image : null;
  const listen = sound?.status === "ready" ? audioUrl(sound.id) : !wantsMake && free && item.kind !== "model"
    ? `/api/sounds/free/${item.kind}/${encodeURIComponent(free.id)}` : "";

  function confirm() {
    if (!pay || !payArmed(pay.at, Date.now())) return;
    setPay(null);
    onPay(pay.usd, pay.only);
  }
  return (
    <li className={`ep-need ${state}`}>
      <div className={`ep-need-pic ${item.kind}${picture ? " drawn" : ""}`}>
        {picture ? <img src={picture} alt={`${item.label} 컨셉 그림`} onError={() => setNoPicture(true)} /> : item.choice === "basic" && item.kind === "model"
          ? <span className="ep-need-shapes" aria-hidden><i /><i /><i /></span>
          : <span aria-hidden>{item.kind === "model" && item.modelKind === "character" ? "🧍" : words.icon}</span>}
        <small>{picture ? "AI가 그린 그림" : item.choice === "basic" && item.kind === "model" ? "기본 도형" : words.label}</small>
      </div>
      <div className="ep-need-body">
        <div className="ep-row">
          <strong>{item.label}</strong>
          <span className="ep-chip quiet">{words.label}{item.kind === "model" ? ` · ${item.modelKind === "character" ? "캐릭터" : "소품"}` : ` · ${Number((item.seconds ?? 0).toFixed(1))}초`}</span>
          {scenes && <span className="ep-chip quiet">{scenes}</span>}
          {chip && <span className={`ep-chip ${chip.tone}`}>{chip.label}</span>}
        </div>
        <p className="ep-need-why"><b>왜 필요한가요?</b> {item.why}</p>
        <details className="ep-need-look"><summary>AI에게 보낼 설명</summary><p>{item.look}</p></details>
        {listen && <audio className="ep-need-audio" controls preload="none" src={listen} aria-label={`${item.label} 들어 보기`} />}

        {!made && !making && (
          <div className="ep-need-choice" role="radiogroup" aria-label={`${item.label} 어떻게 할까요`}>
            <button type="button" role="radio" aria-checked={item.choice === "make"} className={`ep-need-opt${item.choice === "make" ? " on" : ""}`}
              disabled={busy} onClick={() => onChoose("make")}>
              <b>✨ {makeLabel(usd)}</b>
              <small>{item.kind === "model" ? "AI가 그림을 그리고 3D 모델로 만들어요." : "AI가 설명대로 소리를 만들어요."}</small>
            </button>
            <button type="button" role="radio" aria-checked={item.choice === "basic"} className={`ep-need-opt${item.choice === "basic" ? " on" : ""}`}
              disabled={busy || fetching} onClick={() => onChoose("basic")}>
              <b>{item.kind === "model" ? "🧱" : free ? "🎁" : "🔇"} {basicLabel(item, free)}</b>
              <small>{basicHint(item, free)}</small>
            </button>
          </div>
        )}

        {making && (
          <div className="ep-model-run">
            <progress value={run?.queued ? undefined : Math.max(0.03, run?.fraction ?? 0)} max={1} />
            <small>{run?.queued ? "차례를 기다리는 중이에요" : run?.message || "만드는 중이에요. 다른 재료를 먼저 골라도 돼요."}</small>
          </div>
        )}
        {made && <small className="ep-need-done">✅ 만들었어요. 게임을 고칠 때 넣어 줄게요.</small>}
        {error && <div className="ep-error" role="alert">{error}</div>}
        {state === "failed" && linked?.error && <small className="ep-warn">{linked.error}</small>}
        {state === "unsure" && (
          <div className="ep-row">
            <small className="ep-warn">{UNCERTAIN}</small>
            <button className="ep-btn ghost" type="button" disabled={busy} onClick={onRelease}>{RELEASE}</button>
          </div>
        )}
        {(state === "chosen" || state === "sketched" || state === "failed") && linked && (pay ? (
          <div className="ep-row">
            <span className="ep-kit-quote">fal.ai에 <b>{usdText(pay.usd)}</b>를 내요{pay.only ? " (그림 한 장)" : ""}. 만들까요?</span>
            <button className="ep-btn" type="button" disabled={busy} onClick={confirm}>{usdText(pay.usd)} 결제하고 {pay.only ? "그리기" : "만들기"}</button>
            <button className="ep-link" type="button" onClick={() => setPay(null)}>취소</button>
          </div>
        ) : (
          <div className="ep-row">
            {fetching ? (
              <>
                <button className="ep-btn" type="button" disabled={busy || !connected} onClick={() => onPay(0)}>결과 받아 오기</button>
                <small>{FETCH_NOTE}</small>
              </>
            ) : (
              <>
                {sketchUsd != null && (
                  <button className="ep-btn ghost" type="button" disabled={busy || !connected} onClick={() => setPay({ usd: sketchUsd, only: "image", at: Date.now() })}>
                    그림 먼저 보기 · {usdText(sketchUsd)}
                  </button>
                )}
                <button className="ep-btn" type="button" disabled={busy || !connected || !linked.quoteUsd} onClick={() => setPay({ usd: linked.quoteUsd, at: Date.now() })}>
                  {state === "sketched" ? "이 그림으로 3D 만들기" : "지금 만들기"} · {usdText(linked.quoteUsd)}
                </button>
              </>
            )}
            {!connected && <small className="ep-warn">fal.ai 키를 연결하면 만들 수 있어요.</small>}
          </div>
        ))}
      </div>
    </li>
  );
}
