import { useEffect, useState } from "react";
import { api } from "./api";
import { estimateAnalysis, MAX_MAP_CALLS, TOTAL_LIMIT } from "./aionRules";
import type {
  ChannelProfile,
  ChannelReview,
  ChannelRule,
  Job,
  ScanFile,
  ScanResult,
} from "./types";

const CATEGORY_ORDER = [
  "identity",
  "audience",
  "tone",
  "avoid",
  "structure",
  "caption",
  "cut",
  "composition",
  "packaging",
  "output",
];
const CATEGORY_LABELS: Record<string, string> = {
  identity: "정체성",
  audience: "시청자",
  tone: "말투",
  avoid: "피할 표현",
  structure: "구조",
  caption: "자막",
  cut: "컷·호흡",
  composition: "장면 구성",
  packaging: "포장",
  output: "출력",
};
const STEP_NAMES = ["폴더·파일 확인", "AI 분석", "결과 검토·적용"];

type Caption = {
  captionColor?: string;
  fontSize?: number;
  captionPosition?: string;
  stroke?: number;
  fontFamily?: string;
};

function initialReview(profile: ChannelProfile): ChannelReview {
  if (profile.review) return structuredClone(profile.review);
  return {
    name: profile.name,
    summary: profile.analysis.summary,
    rules: profile.analysis.rules.map((rule) => ({
      ...rule,
      // Only document-backed rules start checked; AI inferences need a deliberate choice.
      checked: rule.evidence === "document",
    })),
    structure: profile.analysis.structure.map((step) => ({ ...step })),
    caption: { ...profile.analysis.caption },
  };
}

export default function ChannelSetupPanel({
  onClose,
  onDone,
  onCreateVideo,
}: {
  onClose: () => void;
  onDone: () => void;
  onCreateVideo: () => void;
}) {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [folder, setFolder] = useState("");
  const [scan, setScan] = useState<ScanResult | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [showExcluded, setShowExcluded] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [profile, setProfile] = useState<ChannelProfile | null>(null);
  const [review, setReview] = useState<ChannelReview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ name: string; styleName: string; ruleCount: number } | null>(null);

  const chosen: ScanFile[] = scan
    ? scan.files.filter((f) => picked.includes(f.relPath))
    : [];
  const estimate = estimateAnalysis(chosen);
  const desktop = !!window.aionDesktop?.chooseFolder;

  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const current = await api<Job>(`/api/jobs/${job.id}`);
        if (!active) return;
        if (current.status === "succeeded") {
          // Load the profile before publishing the new job status: a status change re-runs this
          // effect and its cleanup would otherwise cancel this in-flight step change.
          const loaded = await api<ChannelProfile>(
            `/api/channel-setup/profiles/${String(current.result?.profileId || "")}`,
          );
          setProfile(loaded);
          setReview(initialReview(loaded));
          setJob(current);
          setStep(3);
          return;
        }
        setJob(current);
        if (["failed", "cancelled"].includes(current.status)) {
          setError(current.error || current.message || "분석을 완료하지 못했어요.");
        } else {
          timer = setTimeout(poll, 900);
        }
      } catch (e) {
        if (active) setError((e as Error).message);
      }
    };
    timer = setTimeout(poll, 500);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [job?.id, job?.status]);

  async function pickFolder() {
    try {
      const path = await window.aionDesktop?.chooseFolder?.();
      if (path) {
        setFolder(path);
        setScan(null);
      }
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function scanFolder() {
    setBusy(true);
    setError("");
    try {
      const next = await api<ScanResult>("/api/channel-setup/scan", "POST", {
        path: folder.trim(),
      });
      setScan(next);
      setPicked(next.selection.relPaths);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function startAnalysis() {
    if (!scan || estimate.problem) return;
    setBusy(true);
    setError("");
    try {
      const started = await api<{ job: Job }>(
        "/api/channel-setup/analyze",
        "POST",
        {
          path: folder.trim(),
          files: chosen.map((f) => ({ relPath: f.relPath, sha256: f.sha256 })),
        },
      );
      setJob(started.job);
      setStep(2);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function cancelAnalysis() {
    if (!job) return;
    try {
      setJob(await api<Job>(`/api/jobs/${job.id}/cancel`, "POST", {}));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function applyReview() {
    if (!profile || !review) return;
    setBusy(true);
    setError("");
    try {
      const applied = await api<{ style: { name: string } }>(
        `/api/channel-setup/profiles/${profile.id}/apply`,
        "POST",
        {
          review: {
            name: review.name,
            summary: review.summary,
            rules: review.rules.map((r) => ({
              id: r.id,
              rule: r.rule,
              checked: r.checked,
            })),
            structure: review.structure.map((s) => ({
              title: s.title,
              purpose: s.purpose,
            })),
            caption: review.caption,
          },
        },
      );
      setResult({
        name: review.name,
        styleName: applied.style.name,
        ruleCount: review.rules.filter((r) => r.checked).length,
      });
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function setRule(id: string, patch: Partial<ChannelRule>) {
    setReview((r) =>
      r
        ? {
            ...r,
            rules: r.rules.map((rule) =>
              rule.id === id ? { ...rule, ...patch } : rule,
            ),
          }
        : r,
    );
  }

  function setCaption(patch: Caption) {
    setReview((r) =>
      r ? { ...r, caption: { ...r.caption, ...patch } } : r,
    );
  }

  function moveStep(index: number, delta: number) {
    setReview((r) => {
      if (!r) return r;
      const target = index + delta;
      if (target < 0 || target >= r.structure.length) return r;
      const next = [...r.structure];
      [next[index], next[target]] = [next[target], next[index]];
      return { ...r, structure: next };
    });
  }

  const caption = (review?.caption || {}) as Caption;
  const grouped = review
    ? CATEGORY_ORDER.map((category) => ({
        category,
        rules: review.rules.filter((r) => r.category === category),
      })).filter((group) => group.rules.length)
    : [];

  return (
    <div className="settings-backdrop">
      <section
        className="settings-dialog channel-setup"
        role="dialog"
        aria-modal="true"
        aria-label="내 채널 기획 불러오기"
      >
        <div className="panel-heading">
          <div>
            <span className="eyebrow">CHANNEL SETUP</span>
            <h2>내 채널 기획 불러오기</h2>
          </div>
          <button onClick={onClose} disabled={busy && step === 2}>
            닫기
          </button>
        </div>
        <ol className="wizard-steps" aria-label="진행 단계">
          {STEP_NAMES.map((name, i) => (
            <li
              key={name}
              className={step === i + 1 ? "current" : step > i + 1 ? "done" : ""}
            >
              <span>{i + 1}</span> {name}
            </li>
          ))}
        </ol>
        <p className="muted">
          폴더의 파일은 읽기만 합니다. 원본 폴더에는 아무것도 쓰지 않아요.
        </p>
        {error && (
          <div className="notice error" role="alert">
            <span>{error}</span>
            <button onClick={() => setError("")}>닫기</button>
          </div>
        )}

        {step === 1 && (
          <div className="wizard-body">
            <div className="wizard-row">
              <label>
                기획 폴더 경로
                <input
                  aria-label="기획 폴더 경로"
                  value={folder}
                  placeholder="예: C:\\Users\\나\\기획"
                  onChange={(e) => {
                    setFolder(e.target.value);
                    setScan(null);
                  }}
                />
              </label>
              {desktop && (
                <button onClick={() => void pickFolder()} disabled={busy}>
                  폴더 선택
                </button>
              )}
              <button
                className="primary"
                disabled={busy || !folder.trim()}
                onClick={() => void scanFolder()}
              >
                {busy ? "확인 중…" : "폴더 확인"}
              </button>
            </div>
            <small className="hint">
              이 PC의 로컬 폴더만 사용합니다. 네트워크 경로, 비밀 정보 폴더와
              파일(.secrets, 토큰·키 파일 등)은 자동으로 제외합니다.
            </small>

            {scan && (
              <>
                <div className="scan-summary">
                  <span>
                    <strong>{scan.folderName}</strong>
                    {scan.resolvedFolder !== folder.trim() && (
                      <small> · 실제 위치 {scan.resolvedFolder}</small>
                    )}
                  </span>
                  <small>
                    텍스트 파일 {scan.stats.totalTextFiles}개 · 제외{" "}
                    {scan.excludedCount}개 · 항목 {scan.stats.visited}개 확인
                    {scan.stats.truncated && " (5,000개까지만 확인했어요)"}
                  </small>
                  {scan.excludedCount > 0 && (
                    <button onClick={() => setShowExcluded((v) => !v)}>
                      {showExcluded ? "제외 목록 닫기" : "제외 목록 보기"}
                    </button>
                  )}
                </div>
                {showExcluded && (
                  <ul className="excluded-list">
                    {scan.excluded.map((row) => (
                      <li key={row.relPath + row.reason}>
                        <code>{row.relPath}</code> <small>{row.reason}</small>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="file-table" role="table" aria-label="분석할 파일">
                  {scan.files.map((file) => (
                    <label key={file.relPath} className="file-row" role="row">
                      <input
                        type="checkbox"
                        aria-label={`${file.relPath} 분석`}
                        checked={picked.includes(file.relPath)}
                        onChange={(e) =>
                          setPicked((list) =>
                            e.target.checked
                              ? [...list, file.relPath]
                              : list.filter((p) => p !== file.relPath),
                          )
                        }
                      />
                      <span className="file-name">{file.relPath}</span>
                      <small>{file.categoryGuess}</small>
                      <small>{file.chars.toLocaleString("ko-KR")}자</small>
                      {file.flags.map((flag) => (
                        <span key={flag} className="tag warn">
                          {flag}
                        </span>
                      ))}
                    </label>
                  ))}
                  {!scan.files.length && (
                    <p className="hint">분석할 텍스트 파일(md, txt, yaml, json, csv)을 찾지 못했어요.</p>
                  )}
                </div>
                <div className="wizard-footer">
                  <small>
                    선택 {chosen.length}개 · {estimate.chars.toLocaleString("ko-KR")}자 ·
                    예상 AI 요청 {estimate.requests}회 (조각 {estimate.mapCalls}회 + 정리 1회)
                  </small>
                  <small className="hint">
                    한도: 전체 {TOTAL_LIMIT.toLocaleString("ko-KR")}자 · AI 조각 {MAX_MAP_CALLS}회
                  </small>
                  {estimate.problem && (
                    <p className="chat-error">{estimate.problem}</p>
                  )}
                  <button
                    className="primary"
                    disabled={busy || !!estimate.problem}
                    onClick={() => void startAnalysis()}
                  >
                    이 파일로 AI 분석 시작
                  </button>
                </div>
              </>
            )}
          </div>
        )}

        {step === 2 && (
          <div className="wizard-body">
            <div className="job-progress">
              <strong>{job?.message || "준비 중"}</strong>
              <progress value={job?.progress || 0} max="1" />
              <small>
                AI는 선택한 텍스트만 받습니다. 원본 폴더에 접근하지 않아요. 취소하면
                이 분석은 저장되지 않습니다.
              </small>
            </div>
            {job && ["queued", "running"].includes(job.status) && (
              <button onClick={() => void cancelAnalysis()}>분석 취소</button>
            )}
            {job && ["failed", "cancelled"].includes(job.status) && (
              <button onClick={() => setStep(1)}>파일 다시 고르기</button>
            )}
          </div>
        )}

        {step === 3 && review && profile && !result && (
          <div className="wizard-body review">
            <div className="wizard-row">
              <label>
                채널 이름
                <input
                  aria-label="채널 이름"
                  value={review.name}
                  maxLength={100}
                  onChange={(e) => setReview({ ...review, name: e.target.value })}
                />
              </label>
              <small>
                분석 v{profile.version} · {profile.files.length}개 파일 ·{" "}
                {new Date(profile.analyzedAt).toLocaleString("ko-KR")}
              </small>
            </div>
            {!!profile.analysis.warnings.length && (
              <ul className="warn-list">
                {profile.analysis.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            )}
            <label>
              채널 요약
              <textarea
                aria-label="채널 요약"
                maxLength={800}
                value={review.summary}
                onChange={(e) => setReview({ ...review, summary: e.target.value })}
              />
            </label>

            <h3>카테고리별 규칙</h3>
            {!grouped.length && (
              <p className="hint">규칙을 찾지 못했어요. 구조와 자막 설정만 적용할 수 있습니다.</p>
            )}
            {grouped.map((group) => (
              <div key={group.category} className="rule-group">
                <strong>{CATEGORY_LABELS[group.category]}</strong>
                {group.rules.map((rule) => (
                  <div key={rule.id} className="rule">
                    <div className="rule-top">
                      <input
                        type="checkbox"
                        aria-label={`${CATEGORY_LABELS[rule.category]} 규칙 적용`}
                        checked={rule.checked}
                        onChange={(e) => setRule(rule.id, { checked: e.target.checked })}
                      />
                      <span
                        className={`evidence ${rule.evidence === "document" ? "" : "inferred"}`}
                      >
                        {rule.evidence === "document"
                          ? `문서 근거 · ${rule.file}`
                          : "AI 추론 · 원문 근거 없음"}
                      </span>
                    </div>
                    <input
                      aria-label={`${CATEGORY_LABELS[rule.category]} 규칙 내용`}
                      value={rule.rule}
                      maxLength={600}
                      onChange={(e) => setRule(rule.id, { rule: e.target.value })}
                    />
                    {rule.quote && (
                      <details>
                        <summary>원문 보기</summary>
                        <blockquote>{rule.quote}</blockquote>
                      </details>
                    )}
                  </div>
                ))}
              </div>
            ))}

            <h3>영상 구조 단계</h3>
            <p className="hint">새 영상을 만들면 이 단계마다 빈 장면이 생깁니다. 대본은 비어 있어요.</p>
            {review.structure.map((step, index) => (
              <div key={step.id || index} className="structure-row">
                <span className="scene-number">{String(index + 1).padStart(2, "0")}</span>
                <input
                  aria-label={`구조 ${index + 1} 이름`}
                  value={step.title}
                  maxLength={60}
                  onChange={(e) =>
                    setReview({
                      ...review,
                      structure: review.structure.map((s, i) =>
                        i === index ? { ...s, title: e.target.value } : s,
                      ),
                    })
                  }
                />
                <input
                  aria-label={`구조 ${index + 1} 목적`}
                  value={step.purpose}
                  maxLength={200}
                  onChange={(e) =>
                    setReview({
                      ...review,
                      structure: review.structure.map((s, i) =>
                        i === index ? { ...s, purpose: e.target.value } : s,
                      ),
                    })
                  }
                />
                <button aria-label={`구조 ${index + 1} 위로`} onClick={() => moveStep(index, -1)}>↑</button>
                <button aria-label={`구조 ${index + 1} 아래로`} onClick={() => moveStep(index, 1)}>↓</button>
                <button
                  onClick={() =>
                    setReview({
                      ...review,
                      structure: review.structure.filter((_, i) => i !== index),
                    })
                  }
                >
                  삭제
                </button>
              </div>
            ))}
            <button
              onClick={() =>
                setReview({
                  ...review,
                  structure: [
                    ...review.structure,
                    { id: crypto.randomUUID(), title: "", purpose: "" },
                  ],
                })
              }
            >
              단계 추가
            </button>

            <h3>자막 미리보기</h3>
            <div className="caption-controls">
              <label>
                자막 색
                <input
                  type="color"
                  aria-label="채널 자막 색"
                  value={caption.captionColor || "#ffffff"}
                  onChange={(e) => setCaption({ captionColor: e.target.value })}
                />
              </label>
              <label>
                글자 크기
                <input
                  type="number"
                  aria-label="채널 글자 크기"
                  min={12}
                  max={200}
                  value={caption.fontSize ?? ""}
                  placeholder="명시 안 됨"
                  onChange={(e) =>
                    setCaption({
                      fontSize: e.target.value ? Number(e.target.value) : undefined,
                    })
                  }
                />
              </label>
              <label>
                자막 위치
                <select
                  aria-label="채널 자막 위치"
                  value={caption.captionPosition || ""}
                  onChange={(e) =>
                    setCaption({ captionPosition: e.target.value || undefined })
                  }
                >
                  <option value="">명시 안 됨</option>
                  <option value="bottom">하단</option>
                  <option value="center">가운데</option>
                  <option value="top">상단</option>
                </select>
              </label>
            </div>
            <div
              className="caption-sample"
              style={{
                color: caption.captionColor || "#ffffff",
                fontFamily: `"${caption.fontFamily || "Pretendard"}", sans-serif`,
              }}
            >
              이 채널의 자막은 이렇게 보여요.
            </div>

            <div className="wizard-footer">
              <button onClick={() => setStep(1)} disabled={busy}>
                다른 파일로 다시 분석
              </button>
              <button
                className="primary"
                disabled={busy || !review.name.trim()}
                onClick={() => void applyReview()}
              >
                {busy ? "적용 중…" : "이 기획으로 앱 세팅"}
              </button>
              <small className="hint">
                스타일 프리셋을 저장하고, 기획 채팅에 이 채널 요약을 함께 보냅니다. 새 영상은
                이 구조로 시작합니다.
              </small>
            </div>
          </div>
        )}

        {result && (
          <div className="wizard-body">
            <div className="notice success" role="status">
              "{result.name}" 채널 설정을 적용했어요. 스타일 프리셋 "{result.styleName}"과
              규칙 {result.ruleCount}개가 저장되었습니다.
            </div>
            <div className="button-row">
              <button
                className="primary"
                onClick={() => {
                  onCreateVideo();
                }}
              >
                이 설정으로 새 영상 만들기
              </button>
              <button onClick={onClose}>닫기</button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
