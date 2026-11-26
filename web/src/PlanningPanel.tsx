import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Job, YouTube } from "./types";
import type { Provider } from "./SettingsPanel";
import { isModelRejection, type ReferenceCard } from "./connectionRules";
import YouTubeReferencePanel from "./YouTubeReferencePanel";
type Message = {
  id: string;
  role: string;
  text: string;
  provider: Provider;
  status: string;
  draft?: string;
  editedDraft?: string;
  error?: string;
  errorCode?: string;
  jobId?: string;
  baseDocumentId?: string | null;
  createdAt: string;
};
type Conversation = {
  messages: Message[];
  archives: { createdAt: string; messages: Message[] }[];
  scratch?: { text: string; selected: string; draft: string };
};
const names = { codex: "Codex", claude: "Claude", gemini: "Antigravity" };

export default function PlanningPanel({
  projectId,
  documentId,
  documentText,
  provider,
  channelName,
  youtube,
  references,
  onRemoveReference,
  onReferencesSent,
  onAttachReference,
  onConnectYouTube,
  onOpenModelSettings,
  onNotice,
  onProvider,
  onBeforeSend,
  onApply,
  onDirty,
}: {
  projectId: string;
  documentId?: string;
  documentText: string;
  provider: Provider;
  channelName?: string | null;
  youtube: YouTube;
  references: ReferenceCard[];
  onRemoveReference: (url: string) => void;
  onReferencesSent: () => void;
  onAttachReference: (card: ReferenceCard) => void;
  onConnectYouTube: () => void;
  onOpenModelSettings: () => void;
  onNotice: (message: string) => void;
  onProvider: (p: Provider) => void;
  onBeforeSend: () => Promise<unknown>;
  onApply: (id: string, text: string) => Promise<void>;
  onDirty: (dirty: boolean) => void;
}) {
  const [conversation, setConversation] = useState<Conversation>({
    messages: [],
    archives: [],
  });
  const [text, setText] = useState("");
  const [include, setInclude] = useState(true);
  const [includeProfile, setIncludeProfile] = useState(true);
  const [selected, setSelected] = useState("");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [archiveIndex, setArchiveIndex] = useState(-1);
  const end = useRef<HTMLDivElement>(null);
  const pending = conversation.messages.find((m) => m.status === "pending");
  const messages =
    archiveIndex < 0
      ? conversation.messages
      : conversation.archives[archiveIndex]?.messages || [];
  const proposal = conversation.messages.find((m) => m.id === selected);
  const stale =
    proposal && (proposal.baseDocumentId || null) !== (documentId || null);
  const [scratchReady, setScratchReady] = useState(false);
  const [scratchSaving, setScratchSaving] = useState(true);
  const saveQueue = useRef<Promise<unknown>>(Promise.resolve());
  const scratchRevision = useRef(0);
  useEffect(() => {
    setConversation({ messages: [], archives: [] });
    setError("");
    setArchiveIndex(-1);
    setSelected("");
    setDraft("");
    setText("");
    setScratchReady(false);
    let active = true;
    api<Conversation>(`/api/projects/${projectId}/planning`)
      .then((c) => {
        if (active) {
          setConversation(c);
          setText(c.scratch?.text || "");
          setSelected(c.scratch?.selected || "");
          setDraft(c.scratch?.draft || "");
          setScratchReady(true);
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [projectId]);
  useEffect(() => {
    if (!scratchReady) return;
    const revision = ++scratchRevision.current;
    onDirty(true);
    setScratchSaving(true);
    const timer = setTimeout(() => {
      saveQueue.current = saveQueue.current
        .catch(() => {})
        .then(() =>
          api(`/api/projects/${projectId}/planning-scratch`, "POST", {
            text,
            selected,
            draft,
          }),
        )
        .then(() => {
          if (selected)
            setConversation((c) => ({
              ...c,
              messages: c.messages.map((m) =>
                m.id === selected ? { ...m, editedDraft: draft } : m,
              ),
            }));
          if (revision === scratchRevision.current) {
            onDirty(false);
            setScratchSaving(false);
          }
        })
        .catch((e) => setError(e.message));
    }, 300);
    return () => clearTimeout(timer);
  }, [text, selected, draft, scratchReady]);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages.length, pending?.status]);
  useEffect(() => {
    if (!pending) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const c = await api<Conversation>(
          `/api/projects/${projectId}/planning`,
        );
        if (active) setConversation(c);
      } catch (e) {
        if (active) setError((e as Error).message);
      }
      if (active) timer = setTimeout(poll, 1000);
    }
    timer = setTimeout(poll, 500);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [projectId, pending?.id]);
  async function refresh() {
    setConversation(
      await api<Conversation>(`/api/projects/${projectId}/planning`),
    );
  }
  async function send() {
    if (!text.trim() || pending || busy) return;
    setBusy(true);
    setError("");
    try {
      await onBeforeSend();
      await api<{ job: Job }>(
        `/api/projects/${projectId}/planning-chat`,
        "POST",
        {
          provider,
          message: text,
          includeDocument: include,
          includeProfile: !!channelName && includeProfile,
          references: references.map((r) => ({ title: r.title, text: r.text })),
        },
      );
      setText("");
      setArchiveIndex(-1);
      if (references.length) onReferencesSent();
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function select(message: Message) {
    if (message.id === selected || scratchSaving) return;
    setSelected(message.id);
    setDraft(message.editedDraft ?? message.draft ?? "");
  }
  return (
    <div className="planning-layout">
      <section className="panel planning-chat">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">PLANNING PARTNER</span>
            <h2>대화로 시작하는 기획</h2>
          </div>
          <select
            aria-label="기획 AI 선택"
            value={provider}
            disabled={!!pending || busy}
            onChange={(e) => onProvider(e.target.value as Provider)}
          >
            <option value="codex">Codex</option>
            <option value="claude">Claude · Opus 5.5</option>
            <option value="gemini">Antigravity · Gemini</option>
          </select>
        </div>
        <div className="conversation-tools">
          <button
            disabled={
              !!pending ||
              busy ||
              scratchSaving ||
              !conversation.messages.length
            }
            onClick={async () => {
              setBusy(true);
              try {
                await api(
                  `/api/projects/${projectId}/planning-new`,
                  "POST",
                  {},
                );
                setSelected("");
                setDraft("");
                setArchiveIndex(-1);
                await refresh();
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            새 대화
          </button>
          {!!conversation.archives.length && (
            <select
              aria-label="이전 대화 보기"
              value={archiveIndex}
              onChange={(e) => setArchiveIndex(Number(e.target.value))}
            >
              <option value={-1}>현재 대화</option>
              {conversation.archives.map((a, i) => (
                <option key={i} value={i}>
                  이전 대화 {i + 1} ·{" "}
                  {new Date(a.createdAt).toLocaleDateString("ko-KR")}
                </option>
              ))}
            </select>
          )}
          <small>최근 6개 메시지를 맥락으로 보냅니다.</small>
        </div>
        <div className="conversation" aria-live="polite">
          {!messages.length && (
            <div className="chat-welcome">
              <span>무엇을 만들고 싶으세요?</span>
              <p>
                아이디어만 있어도 괜찮아요.
                <br />
                주제, 시청자, 내 말투부터 함께 정리해 보세요.
              </p>
              <div className="prompt-examples">
                {[
                  "내 채널 기획을 같이 정리해 줘. 먼저 필요한 질문 하나를 해 줘.",
                  "현재 기획을 바탕으로 30초 영상의 목표와 흐름을 초안으로 정리해 줘.",
                ].map((t) => (
                  <button key={t} onClick={() => setText(t)}>
                    {t}
                  </button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => (
            <article className={`chat-message ${m.role}`} key={m.id}>
              <div className="message-author">
                {m.role === "user" ? "나" : names[m.provider]}{" "}
                <small>
                  {new Date(m.createdAt).toLocaleTimeString("ko-KR", {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </small>
              </div>
              {m.text && <div className="message-text">{m.text}</div>}
              {m.status === "pending" && (
                <div className="thinking">
                  <span className="pulse" />
                  {names[m.provider]}가 생각하고 있어요…
                  <button
                    onClick={async () => {
                      if (m.jobId) {
                        try {
                          await api(`/api/jobs/${m.jobId}/cancel`, "POST", {});
                        } catch (e) {
                          setError((e as Error).message);
                        }
                      }
                    }}
                  >
                    답변 취소
                  </button>
                </div>
              )}
              {m.error && <p className="chat-error">{m.error}</p>}
              {isModelRejection(m.errorCode) && (
                <button className="model-fix" onClick={onOpenModelSettings}>
                  AI 연결에서 모델 바꾸기
                </button>
              )}
              {m.draft && archiveIndex < 0 && (
                <button
                  className="draft-button"
                  disabled={scratchSaving}
                  onClick={() => select(m)}
                >
                  기획 초안 검토 →
                </button>
              )}
              {!!m.draft && archiveIndex >= 0 && (
                <details>
                  <summary>당시 기획 초안 보기</summary>
                  <pre>{m.editedDraft ?? m.draft}</pre>
                </details>
              )}
            </article>
          ))}
          <div ref={end} />
        </div>
        {error && (
          <div className="notice error" role="alert">
            {error}
            <button onClick={() => setError("")}>닫기</button>
          </div>
        )}
        <div className="composer">
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={include}
              onChange={(e) => setInclude(e.target.checked)}
            />
            현재 기획 문서 포함{" "}
            <small>{documentText.length.toLocaleString()}자</small>
          </label>
          {channelName && (
            <label className="checkbox-row">
              <input
                type="checkbox"
                aria-label="채널 프로필 포함"
                checked={includeProfile}
                onChange={(e) => setIncludeProfile(e.target.checked)}
              />
              채널 프로필 포함 <small>{channelName} · 요약 1,200자 이내</small>
            </label>
          )}
          {!!references.length && (
            <div className="reference-chips" aria-label="첨부한 유튜브 참고">
              {references.map((r) => (
                <span className="reference-chip" key={r.url}>
                  <span>유튜브 · {r.title.slice(0, 40)}</span>
                  <button aria-label={`참고 빼기: ${r.title.slice(0, 40)}`} onClick={() => onRemoveReference(r.url)}>
                    ✕
                  </button>
                </span>
              ))}
            </div>
          )}
          <textarea
            aria-label="AI에게 기획 메시지"
            disabled={!scratchReady}
            placeholder="어떤 영상을 만들고 싶은지 이야기해 주세요…"
            value={text}
            maxLength={3000}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void send();
              }
            }}
          />
          <div className="panel-heading">
            <small>Ctrl + Enter로 전송 · 선택한 구독 사용량 소비</small>
            <button
              className="primary"
              disabled={busy || !!pending || !text.trim()}
              onClick={send}
            >
              {busy ? "보내는 중…" : "보내기 ↑"}
            </button>
          </div>
        </div>
      </section>
      <section className="panel planning-draft">
        <div className="panel-heading">
          <h2>기획 노트</h2>
          <span className="tag">내가 확인하고 반영</span>
        </div>
        {proposal ? (
          <>
            <p>AI 초안을 직접 고친 뒤 기획 문서로 저장하세요.</p>
            <textarea
              aria-label="AI 기획 초안"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              maxLength={20000}
            />
            {stale && (
              <p className="chat-error">
                이 답변 이후 기획 문서가 바뀌었습니다. 현재 기획을 포함해 다시
                정리를 요청해 주세요.
              </p>
            )}
            <button
              className="primary full"
              disabled={busy || scratchSaving || !!stale || !draft.trim()}
              onClick={async () => {
                setBusy(true);
                setError("");
                try {
                  await onApply(proposal.id, draft);
                  setSelected("");
                  setDraft("");
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              기획 문서로 저장
            </button>
            <small>기존 문서는 이전 버전으로 보관합니다.</small>
          </>
        ) : (
          <>
            <p>대화에서 기획 초안을 요청하면 여기서 검토할 수 있어요.</p>
            <div className="current-document">
              <span className="eyebrow">현재 기획</span>
              <pre>
                {documentText ||
                  "아직 기획 문서가 없습니다. 채팅으로 첫 초안을 만들어 보세요."}
              </pre>
            </div>
          </>
        )}
      </section>
      <YouTubeReferencePanel
        youtube={youtube}
        attachedUrls={references.map((r) => r.url)}
        onAttach={onAttachReference}
        onConnect={onConnectYouTube}
        onNotice={onNotice}
      />
    </div>
  );
}
