import { useEffect, useRef, useState } from "react";
import { api, exportUrl } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeExport, FootageCut, Material, VoiceLine } from "./episodeTypes";
import { FX_AGAIN, fxPromise, fxPromiseFinished, fxResult } from "./fxRules";
import JobProgress from "./JobProgress";
import MaterialPicker, { seconds } from "./MaterialPicker";
import PublishCard from "./PublishCard";
import { finishErrors, finishLine, finishPromise, shortsTooLong } from "./publishRules";
import { SOURCES } from "./ScriptStep";
import { autoCaptureCount } from "./scriptRules";
import { gameKindOf } from "./seriesRules";
import { celebrate } from "./ui/Confetti";
import Disclosure from "./ui/Disclosure";
import StepHero, { Arrow, Mini } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";
import { isVoiced } from "./voiceRules";

const KIND: Record<FootageCut["kind"], string> = { capture: "🎮 자동 촬영", recording: "⏺ 개발 과정", file: "🙋 직접 고를 영상", skip: "🖼 AI 콘티" };
const VIA: Record<string, string> = { ai: "AI가 고름", code: "번호로 찾음" };
const fileName = (path: string) => path.split(/[\\/]/).pop();
const label = (c: FootageCut) => {
  const source = SOURCES.find((s) => s.id === c.source);
  return c.kind === "file" && source ? `${source.icon} ${source.label}` : KIND[c.kind];
};

/** Finish: one button makes the MP4 (a missing piece shows as a "준비 중" card rather than blocking), and with it the
 *  vertical video for Shorts and the thumbnail. The list of what each cut shows is open when something is missing,
 *  and folded away when every cut already has its footage. */
export default function FinalStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const series = context.currentSeries;
  const job = useEpisodeJob(context);
  const [cuts, setCuts] = useState<FootageCut[] | null>(null);
  const [lines, setLines] = useState<VoiceLine[]>([]);
  const [picking, setPicking] = useState<FootageCut | null>(null);
  // Decided once, when the screen opens: the list stays open while you fill it in, instead of folding under your hand.
  const [listOpen, setListOpen] = useState<boolean | null>(null);
  const [error, setError] = useState("");
  // Which of the two videos the player shows: the wide one, or the vertical one for Shorts.
  const [tall, setTall] = useState(false);
  const path = (part: string) => `/api/projects/${encodeURIComponent(project.id)}/${part}`;

  useEffect(() => {
    Promise.all([api<{ cuts: FootageCut[] }>(path("footage")), api<{ lines: VoiceLine[] }>(path("voice"))])
      .then(([f, v]) => {
        setCuts(f.cuts);
        setLines(v.lines);
        setListOpen((was) => was ?? f.cuts.some((c) => (c.kind === "file" || c.kind === "capture") && !c.footage));
      })
      .catch((e) => setError((e as Error).message));
  }, [project.revision]);

  const exports = (project.exports as EpisodeExport[] | undefined) ?? [];
  const latest = exports[exports.length - 1];
  // A new MP4 since this screen opened: the mascot cheers.
  const seen = useRef(exports.length);
  useEffect(() => {
    if (exports.length > seen.current) celebrate("trophy");
    seen.current = exports.length;
  }, [exports.length]);
  // A render pressed on the finished screen (maybe from far down the page): its progress is brought into view once,
  // below the sticky top bar, unless it is already on screen. Never when the screen opens.
  const progressBox = useRef<HTMLDivElement>(null);
  const showProgress = useRef(false);
  const makeAgain = (body: object = {}) => {
    showProgress.current = true;
    void job.start("episode-render", body);
  };
  useEffect(() => {
    const box = progressBox.current;
    if (!showProgress.current || !box) return;
    showProgress.current = false;
    const { top, bottom } = box.getBoundingClientRect();
    if (top < parseFloat(getComputedStyle(box).scrollMarginTop) || bottom > window.innerHeight) box.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [!!job.view]);

  async function chooseFile(cut: FootageCut) {
    const desktop = window.aionDesktop;
    const chosen = desktop?.chooseFile ? await desktop.chooseFile("media")
      : desktop?.chooseVideo ? await desktop.chooseVideo() : window.prompt("영상이나 사진 파일 경로를 붙여 넣어 주세요");
    if (chosen) await job.act("footage-attach", { cutId: cut.cutId, path: chosen, via: "pick" });
  }
  /** Show the finished file in Explorer. The engine picks the file from the export; the request carries no path. */
  async function openFolder() {
    if (!latest) return;
    setError("");
    try {
      await api(`/api/exports/${encodeURIComponent(project.id)}/${encodeURIComponent(latest.id)}/open-folder`, "POST", {});
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function pick(material: Material) {
    const cut = picking;
    setPicking(null);
    if (cut) await job.act("footage-attach", { cutId: cut.cutId, path: material.path, via: "pick" });
  }

  const all = cuts ?? [];
  const toCapture = autoCaptureCount(gameKindOf(series), all);
  const emptyCuts = all.filter((c) => c.kind !== "skip" && !c.footage).length;
  const emptyFiles = all.filter((c) => c.kind === "file" && !c.footage).length;
  const silent = lines.filter((l) => !isVoiced(l)).length;
  const silentMine = lines.filter((l) => l.mine && !isVoiced(l)).length;
  const rendering = job.busy === "episode-render";
  // Made and not being made again: saving is the next step, so it goes on top (review 4).
  const finished = !!latest && !rendering;
  const failed = error || job.error;
  const missing = emptyCuts || silent;
  // AI 꾸미기: the line before making (only when a switch is on) and what the latest video got (only when it has fx).
  const promise = fxPromise(context.settings);
  const fx = finished ? fxResult(latest?.fx, context.settings) : null;
  const promiseAfter = fxPromiseFinished(context.settings, fx);
  const again = <button className="ep-link" disabled={!!job.busy} onClick={() => makeAgain({ fxRefresh: true })}>{FX_AGAIN}</button>;
  // The YouTube finish: what will be added (before making), what the latest video got and what was left out.
  const finishSoon = finishPromise(context.settings);
  const finishGot = finished ? finishLine(latest?.finish) : "";
  const finishMissed = finished ? finishErrors(latest?.finish) : [];
  const showTall = tall && !!latest?.shorts;
  const say = rendering ? "화면과 목소리를 이어 붙이고 자막을 넣는 중이에요."
    : latest?.shorts ? "완성했어요! 가로 영상에 쇼츠와 썸네일까지 만들었어요. 아래에서 바로 볼 수 있어요."
    : latest ? "완성했어요! 아래에서 바로 볼 수 있어요. 고친 뒤에 다시 만들어도 돼요."
    : missing ? `아직 빈 화면 ${emptyCuts}개, 목소리 없는 줄 ${silent}개가 있어요. 그대로 만들면 '준비 중' 카드와 무음으로 들어가요.`
    : "모든 화면과 대사가 준비됐어요. 버튼 하나면 MP4가 나와요!";
  const list = (
    <div className="ep-cuts-list">
      {project.scenes.map((s, i) => (
        <div key={s.id} className="ep-line-group">
          <h3>{i + 1}. {s.title}</h3>
          {all.filter((c) => c.sceneId === s.id).map((c) => (
            <div key={c.cutId} className="ep-footage">
              <span className="ep-chip quiet">{c.kind === "file" && c.code ? `${c.code} · ` : ""}{label(c)}</span>
              <span className="ep-line-text" title={c.content}>{c.content}</span>
              {c.kind === "skip" ? <span className="ep-muted">최종 영상에 쓰지 않아요</span>
                : c.footage ? (
                  <span className="ep-row">
                    <span className="ep-chip on" title={c.footage.path}>
                      {c.kind === "recording" ? "AI 작업 녹화 연결됨" : `${c.footage.media === "image" ? "📷" : "🎬"} ${fileName(c.footage.path)}`}
                      {c.footage.duration ? ` · ${seconds(c.footage.duration)}` : ""}
                    </span>
                    {c.footage.via && VIA[c.footage.via] && <small className="ep-muted">{VIA[c.footage.via]}</small>}
                    {c.kind === "file" && c.footage.source === "file" && (
                      <button className="ep-btn soft" disabled={!!job.busy} onClick={() => job.act("footage-clear", { cutId: c.cutId })}>빼기</button>
                    )}
                  </span>
                )
                : c.kind === "file" ? (
                  <span className="ep-row">
                    {series?.materialsPath && <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => setPicking(c)}>자료에서 고르기</button>}
                    <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => chooseFile(c)}>파일 고르기</button>
                  </span>
                )
                : <span className="ep-chip bad">{c.kind === "capture" ? "아직 안 찍음" : "녹화 없음 · 카드로 들어가요"}</span>}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
  return (
    <main className="ep-page">
      <StepHero mood={failed ? "sorry" : rendering ? "laptop" : latest ? "trophy" : missing ? "play" : "thumbsup"}
        title={rendering ? "MP4를 만들고 있어요" : latest ? "한 편이 완성됐어요!" : "이제 MP4로 만들어요"} say={say}>
        {job.view && <div ref={progressBox} className="ep-wide ep-progress-spot"><JobProgress job={job.view} /></div>}
        {failed && <div className="ep-error" role="alert">{failed}</div>}
        {finished ? (
          <>
            <div className="ep-row">
              <a className="ep-btn big cta" href={exportUrl(project.id, latest.id, true)}>⬇ 파일로 저장</a>
              {latest.shorts && <a className="ep-btn big ghost" href={exportUrl(project.id, latest.id, true, "shorts")}>📱 쇼츠 저장</a>}
              <button className="ep-btn big ghost" disabled={!!job.busy} onClick={openFolder}>📁 폴더 열기</button>
            </div>
            <div className="ep-links">
              <button className="ep-link" disabled={!!job.busy} onClick={() => makeAgain()}>↻ 다시 만들기</button>
              {promiseAfter && <span className="ep-muted">{promiseAfter}</span>}
              {series?.materialsPath && (emptyFiles > 0 || silentMine > 0) && (
                <button className="ep-link" disabled={!!job.busy} onClick={() => job.start("materials-match")}>
                  {job.busy === "materials-match" ? "찾는 중…" : "📁 자료 폴더에서 찾기"}
                </button>
              )}
              {toCapture > 0 && (
                <button className="ep-link" disabled={!!job.busy} onClick={() => job.start("footage-capture")}>
                  {job.busy === "footage-capture" ? "촬영 중…" : `🎮 자동 촬영 ${toCapture}컷 찍기`}
                </button>
              )}
            </div>
            {finishGot && <p className="ep-muted">{finishGot}</p>}
            {finishMissed.map((line) => <div key={line} className="ep-warning">{line}</div>)}
            {fx?.line && (
              <div className={fx.failure ? "ep-warning" : "ep-row"}>
                {fx.failure ? (
                  <span className="ep-fx-why">
                    <span>{fx.line}</span>
                    {fx.reason && <span className="ep-muted">{fx.reason}</span>}
                  </span>
                ) : <span className="ep-muted">{fx.line}</span>}
                {fx.settings && <button className="ep-link" onClick={() => context.openSettings()}>설정 열기</button>}
                {!fx.fold && fx.again && again}
              </div>
            )}
          </>
        ) : (
          <>
            <div className="ep-row">
              <button className={`ep-btn big${latest ? " ghost" : " cta"}`} disabled={!!job.busy} onClick={() => job.start("episode-render")}>
                {rendering ? "만드는 중…" : latest ? "↻ 다시 만들기" : <>🎬 MP4 만들기 <Arrow /></>}
              </button>
              {series?.materialsPath && (emptyFiles > 0 || silentMine > 0) && (
                <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => job.start("materials-match")}>
                  {job.busy === "materials-match" ? "찾는 중…" : "📁 자료 폴더에서 찾기"}
                </button>
              )}
              {toCapture > 0 && (
                <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => job.start("footage-capture")}>
                  {job.busy === "footage-capture" ? "촬영 중…" : `🎮 자동 촬영 ${toCapture}컷 찍기`}
                </button>
              )}
            </div>
            {finishSoon && !rendering && <p className="ep-muted">{finishSoon}</p>}
            {promise && !rendering && <p className="ep-muted">{promise}</p>}
          </>
        )}
      </StepHero>

      {latest && (
        <section className="ep-card ep-result">
          <span className="ep-result-peek" aria-hidden><Mini mood="popcorn" height={120} /></span>
          {latest.shorts && (
            <div className="ep-view-switch" role="tablist" aria-label="볼 영상">
              <button role="tab" aria-selected={!showTall} className={showTall ? "" : "on"} onClick={() => setTall(false)}>🖥 가로 영상</button>
              <button role="tab" aria-selected={showTall} className={showTall ? "on" : ""} onClick={() => setTall(true)}>📱 쇼츠</button>
            </div>
          )}
          <video key={showTall ? "tall" : "wide"} className={`ep-preview${showTall ? " tall" : ""}`}
            src={exportUrl(project.id, latest.id, false, showTall ? "shorts" : undefined)} controls playsInline />
          {showTall && shortsTooLong(latest.shorts?.duration) && <div className="ep-warning">3분이 넘으면 유튜브가 쇼츠로 받아 주지 않아요. 장면을 줄이면 돼요.</div>}
          <div className="ep-row">
            <span className="ep-muted">{latest.duration.toFixed(1)}초 · {new Date(latest.createdAt).toLocaleString("ko-KR")}</span>
            <span className="ep-spacer" />
            <button className="ep-btn ghost" onClick={() => context.go("series")}>홈으로</button>
          </div>
        </section>
      )}

      {latest ? (
        <section className="ep-panel">
          <h2 className="ep-panel-title">📺 유튜브에 올릴 때 <small className="ep-muted">썸네일과 제목을 챙겨 가요</small></h2>
          <PublishCard context={context} job={job} latest={latest} onMakeAgain={() => makeAgain()} />
        </section>
      ) : project.scenes.length > 0 && (
        <Disclosure title="유튜브용 글자와 음악" hint="첫 화면 글자 · 썸네일 글자 · 배경 음악 · 제목" open={context.expert}>
          <PublishCard context={context} job={job} onMakeAgain={() => makeAgain()} />
        </Disclosure>
      )}

      {fx?.fold && (
        <Disclosure title={fx.fold.title} open={context.expert}>
          <div className="ep-fx-rows">
            {fx.fold.rows.map((row, i) => <span key={i} className="ep-fx-row">{row}</span>)}
          </div>
          {fx.again && <div className="ep-links">{again}</div>}
        </Disclosure>
      )}

      {cuts !== null && (listOpen ? (
        <section className="ep-panel">
          <h2 className="ep-panel-title">🎞 화면 소재 <small className="ep-muted">비어 있는 화면에 파일을 골라 주세요</small></h2>
          {list}
        </section>
      ) : (
        <Disclosure title="화면 소재 보기" hint={`${all.filter((c) => c.kind !== "skip").length}개 · 다른 파일로 바꿀 수 있어요`} open={context.expert}>
          {list}
        </Disclosure>
      ))}
      {picking && series && (
        <MaterialPicker seriesId={series.id} kinds={["video", "image"]} title={`${picking.code ?? ""} 화면에 붙일 자료`}
          onPick={(m) => void pick(m)} onClose={() => setPicking(null)} onOpenSeries={() => { setPicking(null); context.editSeries(series); }} />
      )}
    </main>
  );
}
