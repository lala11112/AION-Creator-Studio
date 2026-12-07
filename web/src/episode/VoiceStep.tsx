import { useEffect, useRef, useState } from "react";
import { api, mediaUrl } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeProject, TtsQuote, VoiceLine } from "./episodeTypes";
import JobProgress from "./JobProgress";
import LineCard, { type CardMode } from "./LineCard";
import { allLines } from "./lineRules";
import MaterialPicker from "./MaterialPicker";
import Disclosure from "./ui/Disclosure";
import { StageSay } from "../stage/WorkStage";
import StepHero, { Arrow, SORRY } from "./ui/StepHero";
import { useEpisodeJob } from "./useEpisodeJob";
import { useLineEdits } from "./useLineEdits";
import {
  cueLine, firstUnrecorded, formatUsd, isVoiced, myQueue, offerPcVoice, PC_VOICE, payArmed, recordButton, ttsAction, ttsSummary, unrecorded,
  voiceChip, voiceStage,
} from "./voiceRules";
import type { EpisodeSettings } from "./AdvancedSettings";

const MIC_ERRORS: Record<string, string> = {
  NotAllowedError: "마이크 사용이 막혀 있어요. 윈도우 설정 › 개인 정보 › 마이크에서 앱의 마이크 접근을 켜 주세요.",
  NotFoundError: "마이크를 찾지 못했어요. 마이크를 연결한 뒤 다시 눌러 주세요.",
  NotReadableError: "다른 프로그램이 마이크를 쓰고 있어요. 그 프로그램을 닫고 다시 눌러 주세요.",
};

/** Voice: one line of mine at a time, on the same card as the lines view (record, stop, next line). After my last
 *  line come the other speakers' voices in one go, then the way to the finish. A quiet link on my card sends my
 *  lines to TTS too, for an episode with nothing to record. Everything else is folded away. */
export default function VoiceStep({ context }: { context: EpisodeContext }) {
  const project = context.project!;
  const job = useEpisodeJob(context);
  const [voice, setVoice] = useState<VoiceLine[] | null>(null);
  const [quote, setQuote] = useState<TtsQuote | null>(null);
  const [index, setIndex] = useState<number | null>(null);      // in my lines; their count is the card after the last one
  const [mode, setMode] = useState<CardMode>("view");
  const [recording, setRecording] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [askedAt, setAskedAt] = useState<number | null>(null);  // when the price was asked for; null until then
  const [picking, setPicking] = useState(false);
  const [withMine, setWithMine] = useState(false);              // my lines without a take go to TTS too
  const [error, setError] = useState("");
  const series = context.currentSeries;
  const recorder = useRef<MediaRecorder | null>(null);
  const starting = useRef(false);
  const leaving = useRef(false);
  const path = (part: string) => `/api/projects/${encodeURIComponent(project.id)}/${part}`;
  const quotePath = (mine: boolean) => path(`voice-tts-quote${mine ? "?mine=1" : ""}`);

  async function load() {
    const [got, price] = await Promise.all([api<{ lines: VoiceLine[] }>(path("voice")), api<TtsQuote>(quotePath(withMine)).catch(() => null)]);
    setVoice(got.lines);
    setQuote(price);
    // Only the first time: a take saved or a line changed later keeps the place.
    setIndex((i) => i ?? firstUnrecorded(myQueue(allLines(project, got.lines))));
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

  const lines = voice ? allLines(project, voice) : [];
  const queue = myQueue(lines);
  const at = Math.min(index ?? 0, queue.length);
  const stage = voiceStage(lines, at, withMine);
  const line = stage === "mine" ? queue[at] : null;
  const busy = recording || uploading;

  const edits = useLineEdits(context, lines, ({ voice: next, lines: changed, key }) => {
    setVoice(next);
    const mine = myQueue(changed);
    const found = key ? mine.findIndex((l) => l.key === key) : -1;
    // A line taken out leaves the next one in its place (the one before, at the very end).
    setIndex(found >= 0 ? found : Math.min(at, Math.max(0, mine.length - 1)));
  });

  function move(to: number) {
    edits.settle();
    setMode("view");
    setError("");
    setIndex(Math.max(0, Math.min(to, queue.length)));
  }

  async function startRecording() {
    if (!line || starting.current || recorder.current) return;  // a second click while the microphone opens
    const key = line.key;
    starting.current = true;
    setError("");
    edits.settle();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: Blob[] = [];
      const rec = new MediaRecorder(stream);
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        if (!leaving.current) void upload(key, new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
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
  async function upload(key: string, blob: Blob) {
    setUploading(true);
    try {
      const file = new File([blob], "take.webm", { type: blob.type });
      context.setProject(await api<EpisodeProject>(path(`voice-record?key=${encodeURIComponent(key)}`), "POST", file));
      await load();      // the take is on the line before the button changes to [다음 줄]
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
  /** No recording: my lines without a take join the TTS card. The price shown there is asked for first, so the
   *  card never opens on the smaller amount. */
  async function ttsInstead() {
    try {
      setQuote(await api<TtsQuote>(quotePath(true)));
      setWithMine(true);
      setAskedAt(null);
      move(queue.length);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function makeTts() {
    if (!quote || !payArmed(askedAt, Date.now())) return;
    setAskedAt(null);
    await job.start("voice-tts", { confirmUsd: quote.usd, ...(withMine ? { mine: true } : {}) });
  }
  /** The free PC voice: one press makes the lines, no amount to confirm (the engine still checks the quote's 0). */
  async function makePcVoice() {
    if (!quote?.local || !quote.localReady) return;
    await job.start("voice-tts", { confirmUsd: quote.usd, ...(withMine ? { mine: true } : {}) });
  }
  /** No fal key: choose the free PC voice in settings, then read the (now free) quote again. */
  async function switchToPcVoice() {
    setError("");
    try {
      const saved = await api<EpisodeSettings>("/api/settings", "PUT", { provider: context.settings.provider, ttsModel: PC_VOICE });
      // Back to the app, so the settings dialog opens on the PC voice and its next save keeps it.
      context.saveSettings(saved);
      setQuote(await api<TtsQuote>(quotePath(withMine)));
      setAskedAt(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const failed = error || job.error;
  if (!voice) return <main className="ep-page narrow">{failed && <div className="ep-error" role="alert">{failed}</div>}</main>;

  const button = line ? recordButton(line, recording, at === queue.length - 1) : null;
  const press = { record: () => void startRecording(), stop: stopRecording, next: () => move(at + 1) };
  const code = line ? voice.find((v) => v.key === line.key)?.code : null;
  const pcAction = ttsAction(quote ?? {});
  const missing = unrecorded(queue);
  const mineToo = withMine && missing > 0;
  const others = lines.filter((l) => !l.mine || (withMine && !isVoiced(l)));
  const backToMine = <button className="ep-link" disabled={!queue.length} onClick={() => move(queue.length - 1)}>← 앞 줄</button>;
  // A line of mine taken out as the last thing on its card: the way back stays on the card that follows.
  const undo = edits.notice?.undo && (
    <p className="ep-line-msg">{edits.notice.text} · <button className="ep-link" disabled={edits.busy} onClick={() => void edits.undo()}>되돌리기</button></p>
  );

  return (
    <main className="ep-page narrow">
      {line && button ? (
        <LineCard project={project} lines={lines} line={line} dim={cueLine(lines, line)} me={series?.creatorName || "하이작"}
          position={`${at + 1} / ${queue.length}`} mode={mode} setMode={setMode} edits={edits} allowInsert={false} locked={busy}
          primary={(
            <button className={`ep-btn big cta${button.act === "stop" ? " rec" : ""}`} disabled={uploading || edits.busy} onClick={press[button.act]}>
              {button.label}{button.act === "next" && <> <Arrow /></>}
            </button>
          )}
          links={(
            <>
              <button className="ep-link" disabled={at === 0 || busy} onClick={() => move(at - 1)}>← 앞 줄</button>
              {isVoiced(line)
                ? <button className="ep-link" disabled={busy} onClick={() => void startRecording()}>다시 녹음</button>
                : <button className="ep-link" disabled={busy} onClick={() => move(at + 1)}>건너뛰기 →</button>}
              {!isVoiced(line) && <button className="ep-link" disabled={busy || edits.busy} onClick={() => void ttsInstead()}>녹음 대신 TTS</button>}
            </>
          )}>
          {recording && <span className="ep-rec-wave" aria-hidden><i /><i /><i /><i /><i /></span>}
          {uploading && <p className="ep-muted">녹음을 저장하는 중이에요…</p>}
          {!busy && isVoiced(line) && <audio key={line.voice!.assetId} className="ep-take" controls src={mediaUrl(project.id, line.voice!.assetId!)} />}
          {failed && <div className="ep-error" role="alert">{failed}</div>}
        </LineCard>
      ) : stage === "others" ? (
        <StepHero compact mood={failed ? "sorry" : "recording"} title={mineToo ? "목소리를 TTS로 만들어요" : "다른 목소리를 만들어요"}
          say={failed ? SORRY : "목소리를 만들고 있어요. 잠깐만요!"}>
          {job.view && <JobProgress job={job.view} />}
          {failed && <div className="ep-error" role="alert">{failed}</div>}
          {undo}
          {!quote ? (
            <div className="ep-go">
              <span className="ep-muted">TTS 값을 불러오지 못했어요.</span>
              <button className="ep-link" onClick={reloadQuote}>다시 불러오기</button>
            </div>
          ) : (
            <>
              {quote.keys.length > 0 && <p className="ep-summary">{ttsSummary(quote)}</p>}
              {quote.attention.length > 0 && (
                <div className="ep-tts-uncertain ep-wide">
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
              <div className="ep-go">
                {quote.missingVoices.length > 0 ? (
                  <>
                    <span className="ep-muted">{quote.missingVoices.join(", ")} 목소리를 먼저 골라 주세요.</span>
                    <button className="ep-link" onClick={() => context.openSettings(reloadQuote)}>설정 열기</button>
                  </>
                ) : quote.uncertain > 0 ? null : quote.pending > 0 ? (
                  <button className="ep-btn big cta" disabled={!!job.busy} onClick={() => job.start("voice-tts-fetch")}>결과 가져오기 ({quote.pending}줄)</button>
                ) : quote.keys.length === 0 ? null : quote.local ? (
                  <>
                    <button key="pc" className="ep-btn big cta" disabled={pcAction.disabled || !!job.busy} onClick={() => void makePcVoice()}>
                      {job.busy ? "만드는 중…" : pcAction.label}
                    </button>
                    <span className="ep-muted">{pcAction.note}</span>
                  </>
                ) : !quote.falConnected ? (
                  <>
                    <span className="ep-muted">TTS를 만들려면 fal.ai 키가 필요해요.</span>
                    <button className="ep-link" onClick={() => context.openSettings(reloadQuote)}>설정에서 키 넣기</button>
                  </>
                ) : askedAt !== null ? (
                  <>
                    <button key="pay" className="ep-btn big cta" disabled={!!job.busy} onClick={() => void makeTts()}>{formatUsd(quote.usd)} 결제하고 만들기</button>
                    <button className="ep-link" onClick={() => setAskedAt(null)}>취소</button>
                  </>
                ) : (
                  <button key="ask" className="ep-btn big cta" disabled={!!job.busy} onClick={() => setAskedAt(Date.now())}>{job.busy ? "만드는 중…" : "TTS 만들기"}</button>
                )}
                {offerPcVoice(quote, { busy: !!job.busy, confirming: askedAt !== null }) && (
                  <button className="ep-link" onClick={() => void switchToPcVoice()}>무료 PC 목소리로 바꾸기</button>
                )}
              </div>
            </>
          )}
          <div className="ep-links">
            {backToMine}
            <button className="ep-link" onClick={() => context.go("final")}>그냥 완성하러 가기</button>
          </div>
        </StepHero>
      ) : (
        <StepHero compact mood={failed ? "sorry" : "listening"}
          title={!lines.length ? "대사가 없어요" : missing ? `녹음 안 한 줄이 ${missing}개 있어요` : "목소리가 다 들어갔어요"}
          say={failed ? SORRY : !lines.length ? "이번 편에는 읽을 대사가 없어요." : missing ? "아직 비어 있는 줄이 있어요. 지금 채워도, 이대로 가도 돼요." : "목소리가 다 들어갔어요! 마지막 단계로 가요."}>
          {failed && <div className="ep-error" role="alert">{failed}</div>}
          {undo}
          <div className="ep-go">
            <button className="ep-btn big cta" onClick={() => context.go("final")}>완성하러 가기 <Arrow /></button>
          </div>
          <div className="ep-links">
            {missing ? <button className="ep-link" onClick={() => move(firstUnrecorded(queue))}>녹음 안 한 줄로 가기</button> : backToMine}
          </div>
        </StepHero>
      )}

      {stage === "others" && (
        <Disclosure title="대사 보기" hint={`${others.length}줄`}>
          {others.map((l) => <p key={l.key} className="ep-line-dim"><b>{l.speaker}</b>{l.text}</p>)}
          <div className="ep-links"><button className="ep-link" onClick={() => context.go("lines")}>대본 보기에서 고치기</button></div>
        </Disclosure>
      )}
      {lines.length > 0 && (
        <Disclosure title="전체 대사" hint={`${lines.length}줄`}>
          {project.scenes.map((s, i) => {
            const own = lines.filter((l) => l.sceneId === s.id);
            if (!own.length) return null;
            return (
              <div key={s.id} className="ep-line-group">
                <h3>{i + 1}. {s.title}</h3>
                {own.map((l) => (
                  <button key={l.key} className={`ep-line${l.key === line?.key ? " sel" : ""}`} disabled={!l.mine || busy} onClick={() => move(queue.indexOf(l))}>
                    <span>{l.mine ? "🎙" : "🤖"}</span>
                    <span className="ep-line-text">{l.mine ? "" : `${l.speaker}: `}{l.text}</span>
                    <span className={`ep-chip${isVoiced(l) ? " on" : " quiet"}`}>{voiceChip(l, withMine)}</span>
                  </button>
                ))}
              </div>
            );
          })}
        </Disclosure>
      )}
      {line && (
        <Disclosure title="녹음 파일 붙이기" hint="다른 곳에서 녹음한 이 줄">
          <div className="ep-row">
            {series?.materialsPath && <button className="ep-btn ghost" disabled={busy || !!job.busy} onClick={() => setPicking(true)}>📁 자료에서 고르기</button>}
            <button className="ep-btn ghost" disabled={busy || !!job.busy} onClick={() => void chooseFile()}>파일 고르기</button>
          </div>
          {code && <p className="ep-muted">다른 곳에서 녹음하면 파일 이름을 <b>{code}</b>로 시작해 주세요</p>}
        </Disclosure>
      )}
      {picking && series && line && (
        <MaterialPicker seriesId={series.id} kinds={["audio"]} title={`${code ?? "이 줄"}에 붙일 녹음`}
          note="녹음은 프로젝트에 복사해서 써요. 자료 폴더의 원본은 그대로예요."
          onPick={(m) => { setPicking(false); void attach(m.path); }} onClose={() => setPicking(false)}
          onOpenSeries={() => { setPicking(false); context.editSeries(series); }} />
      )}
    </main>
  );
}
