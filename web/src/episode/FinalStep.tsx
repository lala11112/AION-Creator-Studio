import { useEffect, useState } from "react";
import { api, exportUrl } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import type { FootageCut, Material, VoiceLine } from "./episodeTypes";
import JobProgress from "./JobProgress";
import Mascot from "./Mascot";
import MaterialPicker, { seconds } from "./MaterialPicker";
import { SOURCES } from "./ScriptStep";
import { useEpisodeJob } from "./useEpisodeJob";
import { isVoiced } from "./voiceRules";

const KIND: Record<FootageCut["kind"], string> = { capture: "🎮 자동 촬영", recording: "⏺ 개발 과정", file: "🙋 직접 고를 영상", skip: "🖼 AI 콘티" };
const VIA: Record<string, string> = { ai: "AI가 고름", code: "번호로 찾음" };
const fileName = (path: string) => path.split(/[\\/]/).pop();
const label = (c: FootageCut) => {
  const source = SOURCES.find((s) => s.id === c.source);
  return c.kind === "file" && source ? `${source.icon} ${source.label}` : KIND[c.kind];
};

/** Finish: footage for every cut, then one MP4 (missing pieces show as "준비 중" cards rather than blocking). */
export default function FinalStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const series = context.currentSeries;
  const job = useEpisodeJob(context);
  const [cuts, setCuts] = useState<FootageCut[]>([]);
  const [lines, setLines] = useState<VoiceLine[]>([]);
  const [picking, setPicking] = useState<FootageCut | null>(null);
  const [error, setError] = useState("");
  const path = (part: string) => `/api/projects/${encodeURIComponent(project.id)}/${part}`;

  useEffect(() => {
    Promise.all([api<{ cuts: FootageCut[] }>(path("footage")), api<{ lines: VoiceLine[] }>(path("voice"))])
      .then(([f, v]) => {
        setCuts(f.cuts);
        setLines(v.lines);
      })
      .catch((e) => setError((e as Error).message));
  }, [project.revision]);

  async function chooseFile(cut: FootageCut) {
    const desktop = window.aionDesktop;
    const chosen = desktop?.chooseFile ? await desktop.chooseFile("media")
      : desktop?.chooseVideo ? await desktop.chooseVideo() : window.prompt("영상이나 사진 파일 경로를 붙여 넣어 주세요");
    if (chosen) await job.act("footage-attach", { cutId: cut.cutId, path: chosen, via: "pick" });
  }
  async function pick(material: Material) {
    const cut = picking;
    setPicking(null);
    if (cut) await job.act("footage-attach", { cutId: cut.cutId, path: material.path, via: "pick" });
  }

  const toCapture = cuts.filter((c) => c.kind === "capture" && !c.footage).length;
  const emptyCuts = cuts.filter((c) => c.kind !== "skip" && !c.footage).length;
  const emptyFiles = cuts.filter((c) => c.kind === "file" && !c.footage).length;
  const silent = lines.filter((l) => !isVoiced(l)).length;
  const silentMine = lines.filter((l) => l.mine && !isVoiced(l)).length;
  const exports = (project.exports as { id: string; createdAt: string; duration: number }[] | undefined) ?? [];
  const latest = exports[exports.length - 1];
  const rendering = job.busy === "episode-render";
  return (
    <main className="ep-final">
      <section className="ep-card ep-hero ep-final-head">
        <Mascot mood={rendering ? "filming" : latest ? "celebrate" : "check"} size={130} />
        <div>
          <h1>{rendering ? "MP4를 만들고 있어요" : latest ? "첫 MP4가 나왔어요" : "컷 소재를 모으고 MP4를 만들어요"}</h1>
          <p className="ep-muted">
            {emptyCuts || silent ? `소재 없는 컷 ${emptyCuts}개 · 목소리 없는 줄 ${silent}개는 "준비 중" 카드와 무음으로 들어가요.` : "모든 컷과 대사가 준비됐어요."}
          </p>
          <div className="ep-row">
            {series?.materialsPath && (emptyFiles > 0 || silentMine > 0) && (
              <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => job.start("materials-match")}>
                {job.busy === "materials-match" ? "찾는 중…" : "자료 폴더에서 찾기"}
              </button>
            )}
            {toCapture > 0 && (
              <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => job.start("footage-capture")}>
                {job.busy === "footage-capture" ? "촬영 중…" : `자동 촬영 ${toCapture}컷 찍기`}
              </button>
            )}
            <button className="ep-btn big" disabled={!!job.busy} onClick={() => job.start("episode-render")}>{rendering ? "만드는 중…" : "MP4 만들기"}</button>
          </div>
          {job.view && <JobProgress job={job.view} />}
          {(error || job.error) && <div className="ep-error" role="alert">{error || job.error}</div>}
        </div>
      </section>

      {latest && (
        <section className="ep-card ep-result">
          <video className="ep-preview" src={exportUrl(project.id, latest.id)} controls playsInline />
          <div className="ep-row">
            <span className="ep-muted">{latest.duration.toFixed(1)}초 · {new Date(latest.createdAt).toLocaleString("ko-KR")}</span>
            <span className="ep-spacer" />
            <a className="ep-btn ghost" href={exportUrl(project.id, latest.id, true)}>파일로 저장</a>
          </div>
        </section>
      )}

      <section className="ep-card ep-cuts-list">
        <h2>컷 소재</h2>
        {project.scenes.map((s, i) => (
          <div key={s.id} className="ep-line-group">
            <h3>{i + 1}. {s.title}</h3>
            {cuts.filter((c) => c.sceneId === s.id).map((c) => (
              <div key={c.cutId} className="ep-footage">
                <span className="ep-chip">{c.kind === "file" && c.code ? `${c.code} · ` : ""}{label(c)}</span>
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
                        <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => job.act("footage-clear", { cutId: c.cutId })}>빼기</button>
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
      </section>
      {picking && series && (
        <MaterialPicker seriesId={series.id} kinds={["video", "image"]} title={`${picking.code ?? ""} 컷에 붙일 자료`}
          onPick={(m) => void pick(m)} onClose={() => setPicking(null)} onOpenSeries={() => { setPicking(null); context.editSeries(series); }} />
      )}
    </main>
  );
}
