import { useEffect, useRef, useState } from "react";
import { mediaUrl } from "./api";
import { clientEstimate, estimateLabel, isModelRejection, openExternal } from "./connectionRules";
import type { FalStatus, Project, Scene, VideoGeneration } from "./types";
import {
  DEFAULT_RESOLUTION,
  canCancelRecord,
  canResume,
  dismissNeedsCheck,
  newRequestKey,
  videoButtonLabel,
  videoConfirmLines,
} from "./videoRules";

const stateText: Record<VideoGeneration["state"], string> = {
  preparing: "요청 준비 중",
  submitted: "fal.ai 접수 완료 · 생성 대기",
  queued: "대기 중",
  running: "영상 생성 중",
  completed: "완료",
  failed: "실패",
  cancelled: "취소됨",
  uncertain: "접수 여부 확인 필요",
  lost: "요청을 찾지 못함",
};
const dismissable = ["preparing", "uncertain", "failed", "cancelled", "lost"];
const modelLabels: Record<"fast" | "quality" | "audio", string> = {
  fast: "빠른 초안 (기본)",
  quality: "고품질",
  audio: "소리 포함 (Kling 3)",
};

export type VideoStartBody = {
  model: string;
  resolution: string | null;
  durationSec: number;
  prompt: string;
  estimatedUsd: number;
  sceneId: string;
  imageAssetId: string;
  boardId: string | null;
  requestKey: string;
};

type VideoPanelProps = {
  project: Project;
  scene: Scene;
  fal?: FalStatus;
  working: boolean;
  onStart: (body: VideoStartBody) => Promise<void>;
  onResume: (recordId: string) => Promise<void>;
  onCancel: (recordId: string) => Promise<void>;
  onDismiss: (recordId: string, confirmed: boolean) => Promise<void>;
  onUseClip: (assetId: string) => void;
  onConnect: () => void;
  onError: (message: string) => void;
};

export default function VideoClipPanel(props: VideoPanelProps) {
  // A fresh draft per scene: the prompt, the confirm step and the model choice never carry over to another scene (review U-01).
  return <VideoClipDraft key={props.scene.id} {...props} />;
}

function VideoClipDraft({
  project,
  scene,
  fal,
  working,
  onStart,
  onResume,
  onCancel,
  onDismiss,
  onUseClip,
  onConnect,
  onError,
}: VideoPanelProps) {
  const boardId =
    scene.storyboards.find((b) => b.assetId === scene.imageAssetId)?.id || null;
  const images = scene.imageAssetId || scene.storyboards.at(-1)?.assetId;
  const [model, setModel] = useState<"fast" | "quality" | "audio">("fast"),
    [resolution, setResolution] = useState(DEFAULT_RESOLUTION),
    [seconds, setSeconds] = useState(5),
    [prompt, setPrompt] = useState(() => defaultPrompt(project, scene)),
    [confirming, setConfirming] = useState(false),
    [sending, setSending] = useState(false),
    [askingCancel, setAskingCancel] = useState(""),
    [checked, setChecked] = useState<Record<string, boolean>>({});
  // One key per attempt: a retry after a dropped response reuses it; any change to the request starts a new one.
  const requestKey = useRef<string | null>(null);
  useEffect(() => {
    requestKey.current = null;
  }, [model, resolution, seconds, prompt]);
  const connected = !!fal?.connected;
  const spec = fal?.models?.find((m) => m.id === model);
  const isMinimax = model !== "audio";
  const usd = clientEstimate(fal?.models || [], model, isMinimax ? resolution : null, seconds);
  const records = (project.aiVideoGenerations || []).filter((r) => r.sceneId === scene.id);
  const assetOf = (id?: string | null) => project.assets.find((a) => a.id === id);
  const sceneNumber = project.scenes.findIndex((s) => s.id === scene.id) + 1;

  if (!images)
    return (
      <div className="video-panel">
        <h3>AI 영상 클립</h3>
        <p className="hint">콘티 이미지를 먼저 만들어 주세요. 콘티 이미지를 영상 클립으로 바꿀 수 있어요.</p>
      </div>
    );

  async function confirmed() {
    if (usd === null || !images) return;
    if (!requestKey.current) requestKey.current = newRequestKey();
    setSending(true);
    try {
      await onStart({
        model,
        resolution: isMinimax ? resolution : null,
        durationSec: seconds,
        prompt: prompt.trim(),
        estimatedUsd: usd,
        sceneId: scene.id,
        imageAssetId: images,
        boardId,
        requestKey: requestKey.current,
      });
      requestKey.current = null;
      setConfirming(false);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setSending(false);
    }
  }

  const confirmLines =
    usd === null
      ? []
      : videoConfirmLines({
          sceneNumber,
          sceneTitle: scene.title,
          modelLabel: modelLabels[model],
          resolution: isMinimax ? resolution : null,
          durationSec: seconds,
          usd,
          appSpentUsd: fal?.spentEstimateUsd ?? 0,
        });

  return (
    <div className="video-panel">
      <div className="panel-heading">
        <h3>AI 영상 클립</h3>
        <span className="tag">콘티 → 영상</span>
      </div>
      {!connected && (
        <div className="notice error" role="status">
          <span>영상 생성을 쓰려면 fal.ai 키를 먼저 연결해 주세요. 키는 이 PC에만 암호화되어 저장돼요.</span>
          <button onClick={onConnect}>fal.ai 연결하러 가기 →</button>
        </div>
      )}
      <label>
        모델
        <select
          aria-label="영상 모델"
          value={model}
          disabled={!connected || working || sending}
          onChange={(e) => setModel(e.target.value as "fast" | "quality" | "audio")}
        >
          <option value="fast">{modelLabels.fast}</option>
          <option value="quality">{modelLabels.quality}</option>
          <option value="audio">{modelLabels.audio}</option>
        </select>
      </label>
      <div className="video-options">
        {isMinimax && (
          <label>
            해상도
            <select
              aria-label="영상 해상도"
              value={resolution}
              disabled={!connected || working || sending}
              onChange={(e) => setResolution(e.target.value)}
            >
              <option value="480P">480P (기본)</option>
              <option value="768P">768P</option>
              <option value="1080P">1080P</option>
            </select>
          </label>
        )}
        <label>
          길이
          <select
            aria-label="영상 길이"
            value={seconds}
            disabled={!connected || working || sending}
            onChange={(e) => setSeconds(Number(e.target.value))}
          >
            <option value={5}>5초</option>
            <option value={8}>8초</option>
            <option value={10}>10초</option>
          </select>
        </label>
      </div>
      <label>
        영상 설명 <small>{prompt.length.toLocaleString()} / 2,000자</small>
        <textarea
          aria-label="영상 설명"
          value={prompt}
          maxLength={2000}
          disabled={!connected || working || sending}
          onChange={(e) => setPrompt(e.target.value)}
        />
      </label>
      <small className="hint">
        대본 원문은 바꾸지 않아요. 장면 설명과 구도만 영상 요청에 씁니다.
        {spec && isMinimax ? ` 초당 $${spec.ratePerSecond[resolution]?.toFixed(4) ?? "-"}.` : ""}
      </small>
      {!confirming ? (
        <button
          className="primary full"
          disabled={!connected || working || sending || usd === null || !prompt.trim()}
          onClick={() => setConfirming(true)}
        >
          {videoButtonLabel(connected, usd)}
        </button>
      ) : (
        <div className="notice" role="alertdialog" aria-label="영상 생성 확인">
          <ul className="confirm-lines">
            {confirmLines.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <div className="button-row">
            <button className="primary" disabled={sending} onClick={confirmed}>
              {sending ? "요청 중…" : "영상 만들기"}
            </button>
            <button disabled={sending} onClick={() => setConfirming(false)}>
              그만두기
            </button>
          </div>
        </div>
      )}
      {connected && (
        <small className="hint">이 앱에서 쓴 예상 금액 약 ${(fal?.spentEstimateUsd ?? 0).toFixed(2)}</small>
      )}
      {!!records.length && (
        <ul className="video-records">
          {records.map((record) => {
            const asset = assetOf(record.assetId);
            const linked = !!asset && scene.videoAssetId === asset.id;
            const asking = askingCancel === record.id;
            const confirmedCheck = !!checked[record.id];
            return (
              <li key={record.id} className={`video-record ${record.state}`}>
                <div className="video-record-head">
                  <strong>{record.label}</strong>
                  <span className="tag">{stateText[record.state]}</span>
                </div>
                <small>
                  {record.durationSec}초 · 예상 {estimateLabel(record.estimatedUsd)} · {new Date(record.createdAt).toLocaleString("ko-KR")}
                </small>
                {canResume(record) && (
                  <div className="button-row">
                    <button disabled={working} onClick={() => onResume(record.id)}>
                      결과 가져오기
                    </button>
                    {canCancelRecord(record) && !asking && (
                      <button disabled={working} onClick={() => setAskingCancel(record.id)}>
                        취소
                      </button>
                    )}
                  </div>
                )}
                {asking && (
                  <div className="notice" role="alertdialog" aria-label="영상 요청 취소 확인">
                    <span>취소하더라도 이미 접수된 생성은 과금될 수 있어요. 취소를 요청할까요?</span>
                    <div className="button-row">
                      <button
                        className="primary"
                        disabled={working}
                        onClick={() => {
                          setAskingCancel("");
                          void onCancel(record.id);
                        }}
                      >
                        취소 요청
                      </button>
                      <button onClick={() => setAskingCancel("")}>계속 기다리기</button>
                    </div>
                  </div>
                )}
                {record.state === "preparing" && (
                  <p className="chat-error">
                    요청 도중 앱이 닫혔다면 fal.ai에서 이미 접수됐을 수 있어요. 대시보드에서 확인한 뒤 지워 주세요.
                  </p>
                )}
                {record.error && record.state !== "completed" && <p className="chat-error">{record.error}</p>}
                {isModelRejection(record.errorCode) && <p className="chat-error">모델을 바꿔 주세요.</p>}
                {record.state === "completed" && asset && (
                  <div className="video-result">
                    <span className="ai-badge">AI 생성 영상</span>
                    <video
                      aria-label="AI 생성 영상 미리보기"
                      controls
                      playsInline
                      src={mediaUrl(project.id, asset.id)}
                    />
                    <small>
                      {asset.name}
                      {asset.duration ? ` · ${asset.duration.toFixed(1)}초` : ""}
                    </small>
                    {linked ? (
                      <small className="hint">지금 이 장면의 영상으로 쓰고 있어요.</small>
                    ) : (
                      <button className="primary" onClick={() => onUseClip(asset.id)}>
                        이 장면 영상으로 쓰기
                      </button>
                    )}
                  </div>
                )}
                {dismissable.includes(record.state) &&
                  (dismissNeedsCheck(record) ? (
                    <div className="dismiss-check">
                      <label className="checkbox-row">
                        <input
                          type="checkbox"
                          aria-label={`${record.label} 접수 여부 확인함`}
                          checked={confirmedCheck}
                          disabled={working}
                          onChange={(e) => setChecked((c) => ({ ...c, [record.id]: e.target.checked }))}
                        />
                        fal.ai 대시보드에서 이 요청이 접수됐는지 확인했어요
                      </label>
                      <div className="button-row">
                        <button onClick={() => void openExternal("https://fal.ai/dashboard").catch((e) => onError((e as Error).message))}>
                          fal.ai 대시보드 열기 ↗
                        </button>
                        <button disabled={working || !confirmedCheck} onClick={() => onDismiss(record.id, true)}>
                          목록에서 지우기
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button disabled={working} onClick={() => onDismiss(record.id, false)}>
                      목록에서 지우기
                    </button>
                  ))}
              </li>
            );
          })}
        </ul>
      )}
      <p className="hint">
        영상은 자동으로 장면에 연결되지 않아요. 확인한 뒤 &apos;이 장면 영상으로 쓰기&apos;를 누르세요. 기존 촬영본은 그대로 남습니다.
      </p>
    </div>
  );
}

function defaultPrompt(project: Project, scene: Scene): string {
  return [scene.description, scene.shotPrompt, project.style.compositionNotes]
    .filter((text): text is string => !!text && text.trim().length > 0)
    .join("\n")
    .slice(0, 2000);
}
