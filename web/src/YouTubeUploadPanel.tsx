import { useState } from "react";
import { api } from "./api";
import { openExternal } from "./connectionRules";
import type { Export, Job, Project, YouTube } from "./types";
import { uploadNeedsDuplicateConfirm } from "./videoRules";

type Preparation = {
  confirmationToken: string;
  channel: { id: string; title: string };
  metadata: {
    title: string;
    description: string;
    privacyStatus: string;
    madeForKids: boolean;
    containsSyntheticMedia: boolean;
  };
  expiresAt: number;
};

const privacyLabels: Record<string, string> = {
  private: "비공개 (기본)",
  unlisted: "일부 공개",
  public: "공개",
};

export default function YouTubeUploadPanel({
  project,
  exported,
  youtube,
  working,
  onConnect,
  onStarted,
  onError,
}: {
  project: Project;
  exported?: Export;
  youtube: YouTube;
  working: boolean;
  onConnect: () => void;
  onStarted: (job: Job) => void;
  onError: (message: string) => void;
}) {
  const aiIncluded = !!exported?.aiVideoAssetIds?.length;
  const [title, setTitle] = useState(project.title.slice(0, 100)),
    [description, setDescription] = useState(""),
    [privacy, setPrivacy] = useState<"private" | "unlisted" | "public">("private"),
    [madeForKids, setMadeForKids] = useState(false),
    [synthetic, setSynthetic] = useState(aiIncluded),
    [preparing, setPreparing] = useState<Preparation | null>(null),
    [allowDuplicate, setAllowDuplicate] = useState(false),
    [busy, setBusy] = useState(false);
  const bytes = new TextEncoder().encode(description).length;
  const titleProblem =
    !title.trim() || title.length > 100 || /[<>]/.test(title)
      ? "제목은 1~100자이고 < > 기호를 쓸 수 없어요."
      : "";
  const descriptionProblem =
    bytes > 5000 || /[<>]/.test(description) ? "설명은 5,000바이트 이하이고 < > 기호를 쓸 수 없어요." : "";

  if (!youtube.connected)
    return (
      <section className="panel youtube-upload">
        <h2>YouTube에 올리기</h2>
        <div className="notice error" role="status">
          <span>YouTube 채널을 연결하면 완성된 MP4를 올릴 수 있어요. 기본은 비공개예요.</span>
          <button onClick={onConnect}>YouTube 연결하러 가기 →</button>
        </div>
      </section>
    );

  if (!exported)
    return (
      <section className="panel youtube-upload">
        <h2>YouTube에 올리기</h2>
        <p className="hint">먼저 MP4를 만들어 주세요. 완성된 MP4만 올릴 수 있어요.</p>
      </section>
    );

  const exportId = exported.id;
  const duplicate = uploadNeedsDuplicateConfirm(exported);

  async function prepare() {
    setBusy(true);
    try {
      const result = await api<Preparation>(`/api/projects/${project.id}/upload/prepare`, "POST", {
        exportId,
        metadata: {
          title,
          description,
          privacyStatus: privacy,
          madeForKids,
          containsSyntheticMedia: synthetic,
        },
      });
      setPreparing(result);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function start() {
    if (!preparing) return;
    setBusy(true);
    try {
      const result = await api<{ job: Job }>(`/api/projects/${project.id}/upload`, "POST", {
        exportId,
        metadata: preparing.metadata,
        confirmationToken: preparing.confirmationToken,
        allowDuplicate: duplicate && allowDuplicate,
      });
      setPreparing(null);
      onStarted(result.job);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel youtube-upload" aria-label="YouTube 업로드">
      <div className="panel-heading">
        <h2>YouTube에 올리기</h2>
        <span className="tag">{youtube.channel?.title || "연결된 채널"}</span>
      </div>
      {exported.youtube?.url && (
        <div className="notice success" role="status">
          <span>이 MP4는 이미 업로드했어요 · {exported.youtube.status}</span>
          <button onClick={() => void openExternal(exported.youtube!.url).catch((e) => onError((e as Error).message))}>
            YouTube에서 보기 ↗
          </button>
        </div>
      )}
      {!preparing ? (
        <>
          <label>
            제목 <small>{title.length} / 100자</small>
            <input aria-label="유튜브 제목" value={title} maxLength={100} disabled={working || busy} onChange={(e) => setTitle(e.target.value)} />
          </label>
          {titleProblem && <p className="chat-error">{titleProblem}</p>}
          <label>
            설명 <small>{bytes.toLocaleString()} / 5,000바이트</small>
            <textarea aria-label="유튜브 설명" value={description} disabled={working || busy} onChange={(e) => setDescription(e.target.value)} />
          </label>
          {descriptionProblem && <p className="chat-error">{descriptionProblem}</p>}
          <label>
            공개 범위
            <select aria-label="공개 범위" value={privacy} disabled={working || busy} onChange={(e) => setPrivacy(e.target.value as "private" | "unlisted" | "public")}>
              <option value="private">{privacyLabels.private}</option>
              <option value="unlisted">{privacyLabels.unlisted}</option>
              <option value="public">{privacyLabels.public}</option>
            </select>
          </label>
          <label className="checkbox-row">
            <input aria-label="아동용 콘텐츠" type="checkbox" checked={madeForKids} disabled={working || busy} onChange={(e) => setMadeForKids(e.target.checked)} />
            아동용으로 만든 콘텐츠입니다 (기본: 아님)
          </label>
          <label className="checkbox-row">
            <input aria-label="합성 콘텐츠 표시" type="checkbox" checked={synthetic} disabled={working || busy} onChange={(e) => setSynthetic(e.target.checked)} />
            합성·AI 생성 콘텐츠로 표시
          </label>
          {aiIncluded && (
            <p className="hint">
              이 MP4에는 AI로 만든 영상이 들어 있어 합성 콘텐츠 표시를 기본으로 켰어요. 사실과 다르면 직접 끌 수 있지만 권장하지 않아요.
            </p>
          )}
          {duplicate && (
            <label className="checkbox-row">
              <input
                type="checkbox"
                aria-label="같은 MP4 다시 올리기 확인"
                checked={allowDuplicate}
                disabled={working || busy}
                onChange={(e) => setAllowDuplicate(e.target.checked)}
              />
              이 MP4는 이미 올렸어요. 제목을 바꿔도 채널에 영상이 하나 더 생기는 것을 알고 있어요.
            </label>
          )}
          <button
            className="primary full"
            disabled={working || busy || !!titleProblem || !!descriptionProblem || (duplicate && !allowDuplicate)}
            onClick={prepare}
          >
            올리기 전 확인
          </button>
          <small className="hint">실제 업로드는 확인 화면에서 한 번 더 누를 때만 시작해요. 업로드 도중 취소하면 이어서 올릴 수 있어요.</small>
        </>
      ) : (
        <div className="upload-confirm" role="alertdialog" aria-label="업로드 확인">
          <strong>이 채널에 올릴까요?</strong>
          <dl>
            <div><dt>채널</dt><dd>{preparing.channel.title}</dd></div>
            <div><dt>제목</dt><dd>{preparing.metadata.title}</dd></div>
            <div><dt>공개 범위</dt><dd>{privacyLabels[preparing.metadata.privacyStatus] || preparing.metadata.privacyStatus}</dd></div>
            <div><dt>아동용</dt><dd>{preparing.metadata.madeForKids ? "예" : "아니요"}</dd></div>
            <div><dt>합성 콘텐츠</dt><dd>{preparing.metadata.containsSyntheticMedia ? "표시함" : "표시 안 함"}</dd></div>
            <div><dt>파일</dt><dd>{exported.name || "완성 MP4"}</dd></div>
          </dl>
          <div className="button-row">
            <button className="primary" disabled={busy || working} onClick={start}>
              업로드 시작
            </button>
            <button disabled={busy} onClick={() => setPreparing(null)}>
              취소
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
