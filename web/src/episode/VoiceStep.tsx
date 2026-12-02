import { useEffect, useRef, useState } from "react";
import { api, mediaUrl } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeProject, TtsQuote, VoiceLine } from "./episodeTypes";
import JobProgress from "./JobProgress";
import MaterialPicker from "./MaterialPicker";
import { recordOf } from "./productionRules";
import StepHero, { Arrow } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";
import { formatUsd, isVoiced, nextToRecord, voiceProgress } from "./voiceRules";

const MIC_ERRORS: Record<string, string> = {
  NotAllowedError: "마이크 사용이 막혀 있어요. 윈도우 설정 › 개인 정보 › 마이크에서 앱의 마이크 접근을 켜 주세요.",
  NotFoundError: "마이크를 찾지 못했어요. 마이크를 연결한 뒤 다시 눌러 주세요.",
  NotReadableError: "다른 프로그램이 마이크를 쓰고 있어요. 그 프로그램을 닫고 다시 눌러 주세요.",
};

/** Voice: my lines on a prompter (one take per line, or a take recorded elsewhere) and the other speakers' TTS. */
export default function VoiceStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const job = useEpisodeJob(context);
  const [lines, setLines] = useState<VoiceLine[]>([]);
  const [quote, setQuote] = useState<TtsQuote | null>(null);
  const [current, setCurrent] = useState<string | null>(null);
  const [recording, setRecording] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [picking, setPicking] = useState(false);
  const [error, setError] = useState("");
  const series = context.currentSeries;
  const recorder = useRef<MediaRecorder | null>(null);
  const starting = useRef(false);
  const leaving = useRef(false);
  const path = (part: string) => `/api/projects/${encodeURIComponent(project.id)}/${part}`;

  async function load() {
    const [voice, price] = await Promise.all([api<{ lines: VoiceLine[] }>(path("voice")), api<TtsQuote>(path("voice-tts-quote")).catch(() => null)]);
    setLines(voice.lines);
    setQuote(price);
    setCurrent((key) => (key && voice.lines.some((l) => l.key === key) ? key : nextToRecord(voice.lines)?.key ?? voice.lines.find((l) => l.mine)?.key ?? null));
  }
  // A fal key saved in advanced settings changes no setting, so the quote is re-read when the dialog closes.
  const reloadQuote = () => {
    load().catch((e) => setError((e as Error).message));
  };
  // The quote also depends on the TTS model and character voices chosen in advanced settings.
  const voiceSettings = JSON.stringify([context.settings.ttsModel, context.settings.ttsVoices]);
  useEffect(() => {
    load().catch((e) => setError((e as Error).message));
  }, [project.revision, voiceSettings]);
  // Leaving mid-take releases the microphone and throws the unfinished take away.
  useEffect(() => () => {
    leaving.current = true;
    if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
  }, []);

  const line = lines.find((l) => l.key === current) ?? null;
  const progress = voiceProgress(lines);

  async function startRecording() {
    if (starting.current || recorder.current) return;  // a second click while the microphone opens
    starting.current = true;
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: Blob[] = [];
      const rec = new MediaRecorder(stream);
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        if (!leaving.current) upload(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
      };
      recorder.current = rec;
      rec.start();
      setRecording(true);
    } catch (e) {
      setError(MIC_ERRORS[(e as Error).name] ?? `마이크를 쓰지 못했어요: ${(e as Error).message}`);
    } finally {
      starting.current = false;
    }
  }
  function stopRecording() {
    recorder.current?.stop();
    recorder.current = null;
    setRecording(false);
  }
  async function upload(blob: Blob) {
    if (!line) return;
    setUploading(true);
    try {
      const file = new File([blob], "take.webm", { type: blob.type });
      const updated = await api<EpisodeProject>(path(`voice-record?key=${encodeURIComponent(line.key)}`), "POST", file);
      context.setProject(updated);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  }
  /** A take recorded on another computer or a phone: converted and kept in the project (the original stays). */
  async function attach(file: string | null) {
    if (!line || !file) return;
    await job.act("voice-attach", { key: line.key, path: file });
  }
  async function chooseFile() {
    const desktop = window.aionDesktop;
    await attach(desktop?.chooseFile ? await desktop.chooseFile("audio") : window.prompt("녹음 파일 경로를 붙여 넣어 주세요"));
  }
  async function makeTts() {
    setConfirming(false);
    if (quote) await job.start("voice-tts", { confirmUsd: quote.usd });
  }

  const scene = line ? project.scenes.find((s) => s.id === line.sceneId) : null;
  const preview = scene ? recordOf(project, scene.id)?.previewAssetId : null;
  const own = line ? lines.filter((l) => l.sceneId === line.sceneId) : [];
  const failed = error || job.error;
  const allDone = lines.length > 0 && lines.every(isVoiced);
  const say = recording ? "녹음 중이에요. 다 말했으면 정지를 눌러 주세요."
    : allDone ? "모든 대사에 목소리가 들어갔어요. 이제 완성하러 가요!"
    : line?.mine ? "한 줄씩 편하게 읽어 주세요. 마음에 안 들면 다시 녹음하면 돼요."
    : "내가 말할 대사는 다 됐어요. 다른 목소리는 오른쪽에서 만들어요.";
  return (
    <main className="ep-page wide">
      <StepHero compact mood={failed ? "sorry" : allDone ? "listening" : "recording"} title="목소리를 넣어요" say={say}>
        <div className="ep-row ep-wide">
          <span className={`ep-chip${progress.mine.done === progress.mine.total ? " on" : ""}`}>🎙 내 대사 {progress.mine.done}/{progress.mine.total}</span>
          <span className={`ep-chip${progress.others.done === progress.others.total ? " on" : ""}`}>🤖 다른 목소리 {progress.others.done}/{progress.others.total}</span>
          <span className="ep-spacer" />
          <button className={`ep-btn${allDone ? " cta" : " soft"}`} disabled={recording} onClick={() => context.go("final")}>완성하러 가기 <Arrow /></button>
        </div>
        {job.view && <JobProgress job={job.view} />}
        {failed && <div className="ep-error" role="alert">{failed}</div>}
      </StepHero>

      <section className="ep-voice-body">
        {line && line.mine ? (
          <div className="ep-card ep-prompter">
            <small className="ep-muted">
              장면 {project.scenes.findIndex((s) => s.id === line.sceneId) + 1} · {scene?.title}
              {line.code ? <> · 다른 곳에서 녹음하면 파일 이름을 <b>{line.code}</b>로 시작해 주세요</> : null}
            </small>
            {preview && <video className="ep-prompter-video" src={mediaUrl(project.id, preview)} autoPlay muted loop playsInline />}
            <div className="ep-prompter-lines">
              {own.map((l) => (
                <p key={l.key} className={l.key === line.key ? "now" : ""}>{l.mine ? "" : `${l.speaker}: `}{l.text}</p>
              ))}
            </div>
            <div className="ep-row">
              {recording
                ? <button className="ep-btn big rec" onClick={stopRecording}>■ 정지</button>
                : <button className="ep-btn big" disabled={uploading} onClick={startRecording}>● {isVoiced(line) ? "다시 녹음" : "녹음 시작"}</button>}
              {recording && <span className="ep-rec-wave" aria-hidden><i /><i /><i /><i /><i /></span>}
              {isVoiced(line) && !recording && <audio controls src={mediaUrl(project.id, line.voice!.assetId!)} />}
              <span className="ep-spacer" />
              <button className="ep-btn ghost" disabled={recording || uploading} onClick={() => setCurrent(nextToRecord(lines, line.key)?.key ?? line.key)}>다음 줄 →</button>
            </div>
            {!recording && (
              <div className="ep-row">
                <span className="ep-muted">이미 녹음한 파일이 있나요?</span>
                {series?.materialsPath && (
                  <button className="ep-btn soft" disabled={uploading || !!job.busy} onClick={() => setPicking(true)}>📁 자료에서 고르기</button>
                )}
                <button className="ep-btn soft" disabled={uploading || !!job.busy} onClick={() => void chooseFile()}>파일 고르기</button>
              </div>
            )}
            {uploading && <p className="ep-muted">녹음을 저장하는 중이에요…</p>}
          </div>
        ) : (
          <div className="ep-panel ep-prompter"><p className="ep-muted">녹음할 내 대사가 없어요.</p></div>
        )}

        <aside className="ep-panel ep-lines">
          {quote && (quote.keys.length > 0 || quote.pending > 0 || quote.attention.length > 0) && (
            <div className="ep-tts">
              <strong>🤖 다른 목소리 만들기 (TTS)</strong>
              {quote.keys.length > 0 && <span>{quote.keys.length}줄 · {quote.modelName} · 약 {formatUsd(quote.usd)}</span>}
              {quote.attention.length > 0 && (
                <div className="ep-tts-uncertain">
                  {quote.uncertain > 0 && <span className="ep-muted">fal.ai에 접수됐는지 모르는 대사가 있어요(돈이 나갔을 수 있어요). fal.ai 대시보드에서 확인한 뒤 다시 만들지 정해 주세요.</span>}
                  {quote.failed > 0 && <span className="ep-muted">TTS가 실패한 대사가 있어요. 이유를 보고 다시 만들지 정해 주세요. 다시 만들면 새로 결제돼요.</span>}
                  {quote.attention.map((a) => (
                    <div key={a.key} className="ep-tts-attention">
                      <span>{a.speaker}: “{a.text.slice(0, 24)}”{a.error ? <small className="ep-muted"> · {a.error}</small> : null}</span>
                      <button className="ep-btn ghost" disabled={!!job.busy} onClick={() => job.act("voice-tts-release", { key: a.key })}>다시 만들어도 돼요</button>
                    </div>
                  ))}
                </div>
              )}
              {quote.missingVoices.length > 0 ? (
                <div className="ep-row">
                  <span className="ep-muted">{quote.missingVoices.join(", ")} 목소리를 먼저 골라 주세요.</span>
                  <button className="ep-link" onClick={() => context.openSettings(reloadQuote)}>설정 열기</button>
                </div>
              ) : quote.uncertain > 0 ? null : quote.pending > 0 ? (
                <button className="ep-btn" disabled={!!job.busy} onClick={() => job.start("voice-tts-fetch")}>결과 가져오기 ({quote.pending}줄)</button>
              ) : quote.keys.length === 0 ? null : !quote.falConnected ? (
                <div className="ep-row">
                  <span className="ep-muted">TTS를 만들려면 fal.ai 키가 필요해요.</span>
                  <button className="ep-link" onClick={() => context.openSettings(reloadQuote)}>설정에서 키 넣기</button>
                </div>
              ) : confirming ? (
                <div className="ep-row">
                  <button className="ep-btn" disabled={!!job.busy} onClick={makeTts}>{formatUsd(quote.usd)} 결제하고 만들기</button>
                  <button className="ep-btn ghost" onClick={() => setConfirming(false)}>취소</button>
                </div>
              ) : (
                <button className="ep-btn" disabled={!!job.busy} onClick={() => setConfirming(true)}>{job.busy ? "만드는 중…" : "TTS 만들기"}</button>
              )}
            </div>
          )}
          {project.scenes.map((s, i) => {
            const mine = lines.filter((l) => l.sceneId === s.id);
            if (!mine.length) return null;
            return (
              <div key={s.id} className="ep-line-group">
                <h3>{i + 1}. {s.title}</h3>
                {mine.map((l) => (
                  <button key={l.key} className={`ep-line${l.key === current ? " sel" : ""}`} disabled={!l.mine || recording}
                    onClick={() => setCurrent(l.key)}>
                    <span>{l.mine ? "🎙" : "🤖"}</span>
                    <span className="ep-line-text">{l.mine ? "" : `${l.speaker}: `}{l.text}</span>
                    <span className={`ep-chip${isVoiced(l) ? " on" : " quiet"}`}>
                      {isVoiced(l) ? (l.voice?.source === "file" ? "파일 연결됨" : l.mine ? "녹음됨" : "TTS 완료") : l.voice?.source === "tts_pending" ? "결과 기다림"
                        : l.voice?.source === "tts_submitting" ? "접수 확인 필요" : l.voice?.source === "tts_failed" ? "TTS 실패"
                        : l.mine ? "녹음 전" : "TTS 전"}
                    </span>
                  </button>
                ))}
              </div>
            );
          })}
        </aside>
      </section>
      {picking && series && line && (
        <MaterialPicker seriesId={series.id} kinds={["audio"]} title={`${line.code ?? "이 줄"}에 붙일 녹음`}
          note="녹음은 프로젝트에 복사해서 써요. 자료 폴더의 원본은 그대로예요."
          onPick={(m) => { setPicking(false); void attach(m.path); }} onClose={() => setPicking(false)}
          onOpenSeries={() => { setPicking(false); context.editSeries(series); }} />
      )}
    </main>
  );
}
