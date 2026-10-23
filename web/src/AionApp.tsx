import { useCallback, useEffect, useRef, useState } from "react";
import { api, exportUrl, mediaUrl } from "./api";
import {
  editClip,
  moveScene,
  newScene,
  visibleCaptions,
  withSceneCaption,
} from "./state";
import type { Bootstrap, Job, Project, Scene } from "./types";
import { FontSelect, type FontOption } from "./FontSelect";
import SettingsPanel from "./SettingsPanel";
import PlanningPanel from "./PlanningPanel";
import "./desktop.css";

type Candidate = {
  id: string;
  category: string;
  rule: string;
  quote: string;
  evidence: string;
  status: string;
  settings: Record<string, unknown>;
};
type Brief = {
  id: string;
  name: string;
  text: string;
  sha256: string;
  candidates: Candidate[];
  approved: Candidate[];
  analyzedAt?: string;
  appliedAt?: string;
};
type AionProject = Project & { brief?: Brief };
const labels: Record<string, string> = {
  tone: "말투",
  caption: "자막",
  avoid: "피할 표현",
  composition: "장면 구성",
  cut: "컷과 호흡",
};
const jobs: Record<string, string> = {
  "style-extract": "스타일 찾기",
  "scene-plan": "장면 설계",
  storyboard: "콘티 이미지 생성",
  render: "MP4 만들기",
  preview: "재생용 영상 준비",
};
const sample =
  "# 나의 채널 기획\n\n말투는 담백한 존댓말을 사용합니다.\n자막은 짧게 쓰고, 색상은 #FFFFFF, 위치는 하단으로 합니다.\n결과와 반전을 자막으로 먼저 설명하지 않습니다.\n\n이번 영상: 실제 게임 개발 기록에서 회피·배치·확인 과정을 보여줍니다.\n";

export default function AionApp() {
  const [boot, setBoot] = useState<Bootstrap | null>(null),
    [project, setProject] = useState<AionProject | null>(null);
  const [tab, setTab] = useState<"planning" | "style" | "scenes" | "export">(
      "planning",
    ),
    [sceneId, setSceneId] = useState("");
  const [fonts, setFonts] = useState<FontOption[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [chatDirty, setChatDirty] = useState(false);
  const [docName, setDocName] = useState("채널 기획.md"),
    [docText, setDocText] = useState("");
  const [choices, setChoices] = useState<
    Record<string, { checked: boolean; rule: string }>
  >({});
  const [dirty, setDirty] = useState(false),
    [docDirty, setDocDirty] = useState(false),
    [busy, setBusy] = useState(false),
    [job, setJob] = useState<Job | null>(null);
  const [message, setMessage] = useState(""),
    [error, setError] = useState(""),
    [request, setRequest] = useState(
      "대사는 유지하고, 중요한 동작이 잘 보이게 구도를 정리해 주세요.",
    );
  const [viewer, setViewer] = useState<"video" | "board">("video"),
    [clipTime, setClipTime] = useState(0),
    [trimReset, setTrimReset] = useState(0);
  const video = useRef<HTMLVideoElement>(null),
    projectRef = useRef<AionProject | null>(null);
  projectRef.current = project;
  useEffect(() => {
    api<{ fonts: FontOption[] }>("/api/fonts")
      .then((r) => setFonts(r.fonts))
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    document.documentElement.style.setProperty(
      "--ui-font",
      `"${boot?.settings.uiFontFamily || "Pretendard"}"`,
    );
  }, [boot?.settings.uiFontFamily]);
  useEffect(() => {
    window.aionDesktop?.setDirty(dirty || docDirty || chatDirty);
  }, [dirty, docDirty, chatDirty]);
  const working = busy || (!!job && ["queued", "running"].includes(job.status));
  const scene =
    project?.scenes.find((s) => s.id === sceneId) || project?.scenes[0];
  const source = project?.assets.find((a) => a.id === scene?.videoAssetId);
  const total =
    project?.scenes
      .filter((s) => s.included)
      .reduce((n, s) => n + s.duration, 0) || 0;
  const latestExport = project?.exports.at(-1);

  const loadProject = useCallback((p: AionProject) => {
    setProject(p);
    setDirty(false);
  }, []);
  async function refreshBoot() {
    const b = await api<Bootstrap>("/api/bootstrap");
    setBoot(b);
    return b;
  }
  useEffect(() => {
    let active = true;
    api<Bootstrap>("/api/bootstrap")
      .then(async (b) => {
        if (!active) return;
        setBoot(b);
        if (b.projects.length) {
          const p = await api<AionProject>(`/api/projects/${b.projects[0].id}`);
          if (active) loadProject(p);
        }
      })
      .catch((e) => setError(e.message));
    return () => {
      active = false;
    };
  }, [loadProject]);
  useEffect(() => {
    if (project) {
      setSceneId(project.scenes[0]?.id || "");
      setDocName(project.brief?.name || "채널 기획.md");
      setDocText(project.brief?.text || "");
      setDocDirty(false);
    }
  }, [project?.id]);
  useEffect(() => {
    const b = project?.brief;
    if (b) {
      setChoices(
        Object.fromEntries(
          b.candidates.map((c) => [
            c.id,
            {
              checked: b.appliedAt
                ? b.approved.some((a) => a.id === c.id)
                : c.evidence === "document",
              rule: b.approved.find((a) => a.id === c.id)?.rule || c.rule,
            },
          ]),
        ),
      );
    }
  }, [project?.brief?.id, project?.brief?.analyzedAt]);
  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) return;
    let active = true,
      timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const j = await api<Job>(`/api/jobs/${job.id}`);
        if (!active) return;
        setJob(j);
        if (["succeeded", "failed", "cancelled"].includes(j.status)) {
          if (projectRef.current)
            loadProject(
              await api<AionProject>(`/api/projects/${projectRef.current.id}`),
            );
          if (j.status === "succeeded")
            setMessage(`${jobs[j.kind] || "작업"} 완료`);
          if (j.status === "failed")
            setError(j.error || j.message || "작업에 실패했습니다.");
        } else timer = setTimeout(poll, 900);
      } catch (e) {
        if (active) {
          setError((e as Error).message);
          timer = setTimeout(poll, 2000);
        }
      }
    };
    timer = setTimeout(poll, 500);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [job?.id, job?.status, loadProject]);
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function edit(change: (p: AionProject) => AionProject) {
    setProject((p) => (p ? change(p) : p));
    setDirty(true);
    setMessage("");
  }
  function editScene(change: (s: Scene) => Scene) {
    if (scene)
      edit((p) => ({
        ...p,
        scenes: p.scenes.map((s) => (s.id === scene.id ? change(s) : s)),
      }));
  }
  async function save(p = project) {
    if (!p) throw Error("프로젝트를 먼저 만들어 주세요.");
    if (
      docDirty &&
      (!docName.trim() ||
        docName.length > 200 ||
        !docText.trim() ||
        docText.length > 20000)
    )
      throw Error("문서 이름과 1~20,000자의 내용을 확인해 주세요.");
    let saved = await api<AionProject>(`/api/projects/${p.id}`, "PUT", {
      project: p,
      expectedRevision: p.revision,
    });
    loadProject(saved);
    if (docDirty) {
      saved = await api<AionProject>(`/api/projects/${p.id}/brief`, "POST", {
        name: docName,
        text: docText,
      });
      loadProject(saved);
      setDocDirty(false);
    }
    setMessage("저장했어요.");
    return saved;
  }
  async function startJob(
    kind: string,
    data: Record<string, unknown> = {},
    p?: AionProject,
  ) {
    const current = p || (await save());
    const result = await api<{ job: Job }>(
      `/api/projects/${current.id}/${kind}`,
      "POST",
      data,
    );
    setJob(result.job);
    setMessage("");
  }
  async function create() {
    if (chatDirty)
      throw Error(
        "작성 중인 기획 메모를 저장하고 있어요. 잠시 후 다시 눌러 주세요.",
      );
    if (project && (dirty || docDirty)) await save();
    const p = await api<AionProject>("/api/projects", "POST", {
      title: "나의 새 영상",
      mode: "script",
    });
    p.scenes = [newScene()];
    loadProject(
      await api<AionProject>(`/api/projects/${p.id}`, "PUT", {
        project: p,
        expectedRevision: p.revision,
      }),
    );
    await refreshBoot();
    setTab("style");
  }
  async function analyze() {
    if (!project) return;
    let p = await save();
    if (!p.brief) {
      p = await api<AionProject>(`/api/projects/${p.id}/brief`, "POST", {
        name: docName,
        text: docText,
      });
      loadProject(p);
    }
    await startJob("style-extract", {}, p);
  }
  async function approve() {
    if (!project?.brief) return;
    if (docDirty)
      throw Error("문서가 바뀌었습니다. 저장하고 스타일을 다시 분석해 주세요.");
    await save();
    const p = await api<AionProject>(
      `/api/projects/${project.id}/apply-style`,
      "POST",
      {
        documentId: project.brief.id,
        selections: project.brief.candidates
          .filter((c) => choices[c.id]?.checked)
          .map((c) => ({ id: c.id, rule: choices[c.id].rule })),
      },
    );
    loadProject(p);
    setMessage("확인한 스타일을 이 영상에 적용했어요.");
  }
  async function upload(file: File) {
    if (!project || !scene) return;
    const p = await save();
    const result = await api<{
      project: AionProject;
      asset: { id: string; duration?: number };
      job?: Job;
    }>(
      `/api/projects/${p.id}/assets?kind=video&name=${encodeURIComponent(file.name)}`,
      "POST",
      file,
    );
    const duration = Math.min(result.asset.duration || 10, 10);
    result.project.scenes = result.project.scenes.map((s) =>
      s.id === scene.id
        ? {
            ...s,
            videoAssetId: result.asset.id,
            videoIn: 0,
            videoOut: duration,
            duration,
            status: "filmed",
          }
        : s,
    );
    await save(result.project);
    if (result.job) setJob(result.job);
    setViewer("video");
  }
  async function readDocument(file: File) {
    if (!/\.(md|txt)$/i.test(file.name))
      throw Error("TXT 또는 Markdown 문서를 선택해 주세요.");
    if (file.size > 100000)
      throw Error("20,000자 이내의 문서를 사용해 주세요.");
    setDocText(await file.text());
    setDocName(file.name);
    setDocDirty(true);
    setMessage("문서를 읽었어요. AI로 스타일 찾기를 누르면 분석합니다.");
  }
  function trim(start: number, end: number) {
    try {
      if (!scene) return;
      const changed = editClip(
        scene,
        start,
        end,
        source?.duration || Number.MAX_SAFE_INTEGER,
      );
      editScene(() => changed);
      setError("");
    } catch (e) {
      setError((e as Error).message);
      setTrimReset((v) => v + 1);
    }
  }
  const styleControls = project && (
    <div className="style-controls">
      <FontSelect
        label="영상 자막 글꼴"
        value={project.style.fontFamily}
        fonts={fonts}
        onChange={(family) =>
          edit((p) => ({ ...p, style: { ...p.style, fontFamily: family } }))
        }
      />
      <label>
        자막 색
        <input
          aria-label="자막 색"
          type="color"
          value={project.style.captionColor}
          onChange={(e) =>
            edit((p) => ({
              ...p,
              style: { ...p.style, captionColor: e.target.value },
            }))
          }
        />
      </label>
      <label>
        글자 크기
        <input
          aria-label="글자 크기"
          type="number"
          min="12"
          max="200"
          value={project.style.fontSize}
          onChange={(e) =>
            edit((p) => ({
              ...p,
              style: { ...p.style, fontSize: Number(e.target.value) },
            }))
          }
        />
      </label>
      <label>
        자막 위치
        <select
          aria-label="자막 위치"
          value={project.style.captionPosition}
          onChange={(e) =>
            edit((p) => ({
              ...p,
              style: { ...p.style, captionPosition: e.target.value },
            }))
          }
        >
          <option value="bottom">하단</option>
          <option value="center">가운데</option>
          <option value="top">상단</option>
        </select>
      </label>
    </div>
  );
  const preview = project && scene && (
    <div className="preview">
      <span className="media-tag">
        {viewer === "video" && scene.videoAssetId
          ? "촬영 영상"
          : scene.storyboards.some((b) => b.assetId === scene.imageAssetId)
            ? "AI 콘티 이미지"
            : "참고 이미지"}
      </span>
      {viewer === "video" && scene.videoAssetId ? (
        <video
          ref={video}
          key={scene.id + scene.videoAssetId}
          src={mediaUrl(project.id, scene.videoAssetId)}
          controls
          playsInline
          onLoadedMetadata={(e) => {
            e.currentTarget.currentTime = scene.videoIn;
            setClipTime(0);
          }}
          onPlay={(e) => {
            if (
              e.currentTarget.currentTime < scene.videoIn ||
              e.currentTarget.currentTime >= (scene.videoOut || Infinity)
            )
              e.currentTarget.currentTime = scene.videoIn;
          }}
          onTimeUpdate={(e) => {
            const t = e.currentTarget.currentTime;
            setClipTime(Math.max(0, t - scene.videoIn));
            if (scene.videoOut && t >= scene.videoOut) e.currentTarget.pause();
          }}
        />
      ) : scene.imageAssetId || scene.storyboards.at(-1)?.assetId ? (
        <img
          alt="선택 장면 참고 이미지"
          src={mediaUrl(
            project.id,
            scene.imageAssetId || scene.storyboards.at(-1)!.assetId,
          )}
        />
      ) : (
        <div className="empty-preview">
          <span>장면을 눈앞에</span>
          <p>촬영 영상을 연결하거나 콘티 이미지를 만들어 보세요.</p>
        </div>
      )}
      {viewer === "video" && (
        <div
          className={`caption ${project.style.captionPosition}`}
          style={{
            color: project.style.captionColor,
            fontFamily: project.style.fontFamily,
            fontSize: `${project.style.fontSize / 19.2}cqw`,
            WebkitTextStroke: `${project.style.stroke / 19.2}cqw #141a22`,
          }}
        >
          {visibleCaptions(scene.captions, clipTime).map((c) => (
            <div key={c.id}>{c.text}</div>
          ))}
        </div>
      )}
    </div>
  );

  return (
    <div className="aion-shell">
      <header>
        <a className="brand" href="/">
          AION<span>CREATOR STUDIO</span>
        </a>
        <div className="project-heading">
          {project ? (
            <input
              aria-label="프로젝트 제목"
              value={project.title}
              disabled={working}
              onChange={(e) => edit((p) => ({ ...p, title: e.target.value }))}
            />
          ) : (
            <span>내 채널의 개성을, 다음 영상에도.</span>
          )}
          <span className="save-state">
            {dirty || docDirty
              ? "저장 전"
              : project
                ? "저장됨"
                : "로컬 제작 공간"}
          </span>
        </div>
        <button
          disabled={working || !project}
          onClick={() =>
            act(async () => {
              await save();
            })
          }
        >
          저장
        </button>
        <button disabled={working || chatDirty} onClick={() => act(create)}>
          ＋ 새 영상
        </button>
        <button onClick={() => setSettingsOpen(true)}>설정</button>
      </header>
      <aside className="sidebar">
        <div className="workspace-label">제작 공간</div>
        {(
          [
            ["planning", "✦", "기획 채팅"],
            ["style", "01", "내 스타일"],
            ["scenes", "02", "장면 콘티"],
            ["export", "03", "편집 · 내보내기"],
          ] as const
        ).map(([id, n, name]) => (
          <button
            key={id}
            className={tab === id ? "nav active" : "nav"}
            onClick={() => setTab(id)}
          >
            <span>{n}</span>
            {name}
          </button>
        ))}
        <div className="project-list">
          <label>
            내 프로젝트
            <select
              aria-label="프로젝트 선택"
              value={project?.id || ""}
              disabled={working || dirty || docDirty || chatDirty}
              onChange={(e) =>
                act(async () =>
                  loadProject(
                    await api<AionProject>(`/api/projects/${e.target.value}`),
                  ),
                )
              }
            >
              <option value="" disabled>
                프로젝트 선택
              </option>
              {boot?.projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="sidebar-bottom">
          <span className="dot" />{" "}
          {boot?.capabilities.planning ? "AI 연결됨" : "AI 연결 확인 중"}
          <p>
            원본을 보존하는
            <br />
            나만의 제작 공간
          </p>
          <small>
            {window.aionDesktop ? "Windows 앱 · 로컬 저장" : "로컬 미리보기"}
          </small>
        </div>
      </aside>
      <main>
        {error && (
          <div className="notice error" role="alert">
            <span>{error}</span>
            <button onClick={() => setError("")}>닫기</button>
          </div>
        )}
        {message && (
          <div className="notice success" role="status">
            {message}
          </div>
        )}
        {job && (
          <div className={`job ${job.status}`} role="status">
            <div>
              <strong>{jobs[job.kind] || job.kind}</strong>
              <span>
                {
                  (
                    {
                      queued: "준비 중",
                      running: "진행 중",
                      succeeded: "완료",
                      failed: "실패",
                      cancelled: "취소됨",
                    } as Record<string, string>
                  )[job.status]
                }{" "}
                · {job.message}
              </span>
            </div>
            {["queued", "running"].includes(job.status) && (
              <>
                <progress value={job.progress} max="1" />
                <button
                  onClick={() =>
                    act(async () => {
                      setJob(
                        await api<Job>(
                          `/api/jobs/${job.id}/cancel`,
                          "POST",
                          {},
                        ),
                      );
                    })
                  }
                >
                  작업 취소
                </button>
              </>
            )}
          </div>
        )}
        {!project ? (
          <div className="welcome">
            <span className="eyebrow">YOUR STORY. YOUR STYLE.</span>
            <h1>
              매번 설명하던 내 스타일,
              <br />한 번 정리하고 시작하세요.
            </h1>
            <p>기획 문서에서 장면을 만들고, 실제 촬영본을 연결해 한 편으로.</p>
            <button
              className="primary"
              onClick={() => act(create)}
              disabled={working}
            >
              첫 영상 만들기 →
            </button>
          </div>
        ) : (
          <fieldset disabled={working}>
            <div hidden={tab !== "planning"}>
              <PlanningPanel
                key={project.id}
                projectId={project.id}
                documentId={project.brief?.id}
                documentText={docText}
                provider={boot?.settings.chatProvider || "codex"}
                onDirty={setChatDirty}
                onProvider={(p) => {
                  api<Bootstrap["settings"]>("/api/settings", "PUT", {
                    chatProvider: p,
                  })
                    .then((settings) =>
                      setBoot((b) => (b ? { ...b, settings } : b)),
                    )
                    .catch((e) => setError(e.message));
                }}
                onBeforeSend={async () => {
                  if (dirty || docDirty) return save();
                  return project;
                }}
                onApply={async (id, text) => {
                  if (dirty || docDirty)
                    throw Error(
                      "현재 편집 중인 내용을 먼저 저장한 뒤 초안을 반영해 주세요.",
                    );
                  const p = await api<AionProject>(
                    `/api/projects/${project.id}/planning-apply`,
                    "POST",
                    { messageId: id, text, name: "AI와 정리한 기획.md" },
                  );
                  loadProject(p);
                  setDocName(p.brief!.name);
                  setDocText(p.brief!.text);
                  setDocDirty(false);
                  setMessage(
                    "기획 문서를 새 버전으로 저장했어요. 내 스타일에서 이어갈 수 있습니다.",
                  );
                }}
              />
            </div>
            {tab === "style" && (
              <>
                <div className="page-heading">
                  <div>
                    <span className="eyebrow">01 / CHANNEL STYLE</span>
                    <h1>내 기획을, 내 스타일로</h1>
                    <p>문서에서 찾은 기준을 확인하고 저장하세요.</p>
                  </div>
                  <button onClick={() => setTab("scenes")}>장면으로 →</button>
                </div>
                <div className="style-grid">
                  <section className="panel document">
                    <div className="panel-heading">
                      <h2>기획 문서</h2>
                      <label className="file-button">
                        문서 열기
                        <input
                          aria-label="기획 문서 파일"
                          type="file"
                          accept=".txt,.md"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) act(() => readDocument(f));
                            e.target.value = "";
                          }}
                        />
                      </label>
                    </div>
                    <input
                      aria-label="문서 이름"
                      value={docName}
                      onChange={(e) => {
                        setDocName(e.target.value);
                        setDocDirty(true);
                      }}
                    />
                    <textarea
                      aria-label="기획 문서 내용"
                      value={docText}
                      onChange={(e) => {
                        setDocText(e.target.value);
                        setDocDirty(true);
                      }}
                      placeholder="기획·대본·편집 기준을 붙여 넣어 주세요. 말투나 자막 규칙이 적혀 있으면 더 구체적으로 제안할 수 있어요."
                    />
                    <div className="document-footer">
                      <button
                        onClick={() => {
                          setDocText(sample);
                          setDocName("예시 채널 기획.md");
                          setDocDirty(true);
                        }}
                      >
                        샘플 문서
                      </button>
                      <small>
                        {docText.length.toLocaleString()} / 20,000자
                      </small>
                    </div>
                    <button
                      className="primary full"
                      disabled={
                        !docText.trim() ||
                        docText.length > 20000 ||
                        !boot?.capabilities.planning
                      }
                      onClick={() => act(analyze)}
                    >
                      AI로 스타일 찾기
                    </button>
                    <small className="hint">
                      선택한 문서 텍스트를 연결된 AI로 분석합니다. 저장한 원문은
                      보존해요.
                    </small>
                  </section>
                  <section className="panel rules">
                    <div className="panel-heading">
                      <h2>스타일 제안</h2>
                      <span className="tag">
                        {project.brief?.appliedAt
                          ? "적용한 스타일 있음"
                          : "확인 후 적용"}
                      </span>
                    </div>
                    {project.brief?.candidates.length ? (
                      project.brief.candidates.map((c) => (
                        <div className="rule" key={c.id}>
                          <div className="rule-top">
                            <input
                              type="checkbox"
                              aria-label={`${labels[c.category]} 적용 선택`}
                              checked={choices[c.id]?.checked || false}
                              onChange={(e) =>
                                setChoices((v) => ({
                                  ...v,
                                  [c.id]: {
                                    ...v[c.id],
                                    checked: e.target.checked,
                                  },
                                }))
                              }
                            />
                            <strong>{labels[c.category]}</strong>
                            <span
                              className={`evidence ${c.evidence === "document" ? "" : "inferred"}`}
                            >
                              {c.evidence === "document"
                                ? "문서 근거"
                                : "AI 제안 · 근거 없음"}
                            </span>
                          </div>
                          <input
                            aria-label={`${labels[c.category]} 기준`}
                            value={choices[c.id]?.rule ?? c.rule}
                            onChange={(e) =>
                              setChoices((v) => ({
                                ...v,
                                [c.id]: { ...v[c.id], rule: e.target.value },
                              }))
                            }
                          />
                          {c.quote && (
                            <details>
                              <summary>원문 근거 보기</summary>
                              <blockquote>{c.quote}</blockquote>
                            </details>
                          )}
                        </div>
                      ))
                    ) : (
                      <div className="empty-rules">
                        <span>당신의 기준부터</span>
                        <p>
                          {project.brief?.analyzedAt
                            ? "이 문서에서 편집 기준을 찾지 못했어요. 기준을 덧붙이거나 아래에서 직접 조정해 주세요."
                            : "문서를 불러오면 말투·자막·장면 구성의 후보가 여기에 나타납니다."}
                        </p>
                      </div>
                    )}
                    {!!project.brief?.candidates.length && (
                      <button
                        className="primary full"
                        onClick={() => act(approve)}
                        disabled={docDirty}
                      >
                        확인한 스타일 적용
                      </button>
                    )}
                    <div className="direct-style">
                      <h3>직접 조정</h3>
                      {styleControls}
                      <div
                        className="caption-sample"
                        style={{
                          color: project.style.captionColor,
                          fontFamily: project.style.fontFamily,
                        }}
                      >
                        내가 정한 기준으로,
                        <br />내 채널답게.
                      </div>
                      <div className="button-row">
                        <button
                          onClick={() =>
                            act(async () => {
                              const p = await save();
                              await api("/api/styles", "POST", {
                                name: p.title + " 스타일",
                                style: p.style,
                              });
                              await refreshBoot();
                              setMessage(
                                "다음 영상에서도 선택할 수 있게 저장했어요.",
                              );
                            })
                          }
                        >
                          다음 영상에도 사용
                        </button>
                        <select
                          aria-label="저장된 스타일"
                          defaultValue=""
                          onChange={(e) => {
                            const s = boot?.styles.find(
                              (s) => s.id === e.target.value,
                            );
                            if (s) edit((p) => ({ ...p, style: s.style }));
                          }}
                        >
                          <option value="">저장된 스타일 불러오기</option>
                          {boot?.styles.map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.name}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </section>
                </div>
              </>
            )}
            {tab === "scenes" && (
              <>
                <div className="page-heading">
                  <div>
                    <span className="eyebrow">02 / STORYBOARD</span>
                    <h1>장면을 고르고, 내 말로 다듬기</h1>
                    <p>콘티와 촬영본을 연결하고 대본을 직접 고치세요.</p>
                  </div>
                  <span className="tag">
                    {project.scenes.length}장면 · {total.toFixed(1)}초
                  </span>
                </div>
                <div className="scene-strip">
                  {project.scenes.map((s, i) => (
                    <button
                      key={s.id}
                      className={
                        s.id === scene?.id
                          ? "scene-card selected"
                          : "scene-card"
                      }
                      onClick={() => {
                        setSceneId(s.id);
                        setClipTime(0);
                      }}
                    >
                      <span className="scene-number">
                        {String(i + 1).padStart(2, "0")}
                      </span>
                      <span>
                        <strong>{s.title}</strong>
                        <small>
                          {s.duration.toFixed(1)}초 ·{" "}
                          {s.videoAssetId ? "촬영본 연결" : "콘티"}
                        </small>
                      </span>
                      {s.imageAssetId && (
                        <img
                          alt=""
                          src={mediaUrl(project.id, s.imageAssetId)}
                        />
                      )}
                    </button>
                  ))}
                  <button
                    className="add-scene"
                    onClick={() => {
                      const s = newScene();
                      edit((p) => ({ ...p, scenes: [...p.scenes, s] }));
                      setSceneId(s.id);
                    }}
                  >
                    ＋ 장면
                  </button>
                </div>
                {scene && (
                  <div className="editor-grid">
                    <section>
                      <div className="preview-tabs">
                        <button
                          className={viewer === "video" ? "selected" : ""}
                          onClick={() => setViewer("video")}
                        >
                          촬영 영상
                        </button>
                        <button
                          className={viewer === "board" ? "selected" : ""}
                          onClick={() => setViewer("board")}
                        >
                          콘티·참고
                        </button>
                      </div>
                      {preview}
                      <div className="panel script-panel">
                        <div className="panel-heading">
                          <h2>장면 대본</h2>
                          <span className="tag">AI가 원문을 바꾸지 않아요</span>
                        </div>
                        <label>
                          장면 이름
                          <input
                            aria-label="장면 이름"
                            value={scene.title}
                            onChange={(e) =>
                              editScene((s) => ({
                                ...s,
                                title: e.target.value,
                              }))
                            }
                          />
                        </label>
                        <label>
                          화자
                          <input
                            aria-label="화자"
                            value={scene.speaker || ""}
                            onChange={(e) =>
                              editScene((s) => ({
                                ...s,
                                speaker: e.target.value,
                              }))
                            }
                          />
                        </label>
                        <textarea
                          aria-label="장면 대본"
                          value={scene.script}
                          onChange={(e) =>
                            editScene((s) => ({ ...s, script: e.target.value }))
                          }
                        />
                        <div className="button-row">
                          <button
                            onClick={() =>
                              edit((p) => ({
                                ...p,
                                scenes: moveScene(p.scenes, scene.id, -1),
                              }))
                            }
                          >
                            ← 앞으로
                          </button>
                          <button
                            onClick={() =>
                              edit((p) => ({
                                ...p,
                                scenes: moveScene(p.scenes, scene.id, 1),
                              }))
                            }
                          >
                            뒤로 →
                          </button>
                        </div>
                      </div>
                    </section>
                    <section className="panel scene-details">
                      <h2>이 장면만 다듬기</h2>
                      <label className="file-button full">
                        촬영 영상 연결
                        <input
                          aria-label="촬영 영상 파일"
                          type="file"
                          accept="video/*,.mkv"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) act(() => upload(f));
                            e.target.value = "";
                          }}
                        />
                      </label>
                      {source && (
                        <div className="source-info">
                          <span>{source.name}</span>
                          <small>
                            원본 {(source.duration || 0).toFixed(1)}초
                          </small>
                        </div>
                      )}
                      {source && (
                        <div className="trim">
                          <label>
                            시작(초)
                            <input
                              key={scene.id + "in" + scene.videoIn + trimReset}
                              aria-label="시작 시간"
                              type="number"
                              step="0.1"
                              defaultValue={scene.videoIn}
                              onBlur={(e) =>
                                trim(
                                  Number(e.target.value),
                                  scene.videoOut ||
                                    scene.videoIn + scene.duration,
                                )
                              }
                            />
                          </label>
                          <label>
                            끝(초)
                            <input
                              key={
                                scene.id + "out" + scene.videoOut + trimReset
                              }
                              aria-label="끝 시간"
                              type="number"
                              step="0.1"
                              defaultValue={
                                scene.videoOut ?? scene.videoIn + scene.duration
                              }
                              onBlur={(e) =>
                                trim(scene.videoIn, Number(e.target.value))
                              }
                            />
                          </label>
                        </div>
                      )}
                      <label>
                        화면 자막
                        <textarea
                          aria-label="화면 자막"
                          value={scene.captions[0]?.text || ""}
                          onChange={(e) =>
                            editScene((s) =>
                              withSceneCaption(s, e.target.value),
                            )
                          }
                        />
                      </label>
                      <small className="hint">
                        자막을 바꿔도 대본 원문은 유지됩니다.
                      </small>
                      <hr />
                      <h3>AI와 장면 설계</h3>
                      <textarea
                        aria-label="장면 수정 요청"
                        value={request}
                        onChange={(e) => setRequest(e.target.value)}
                      />
                      <div className="button-row">
                        <button
                          disabled={
                            !scene.script.trim() || !boot?.capabilities.planning
                          }
                          onClick={() =>
                            act(() =>
                              startJob("scene-plan", { sceneId: scene.id }),
                            )
                          }
                        >
                          구도 제안
                        </button>
                        <button
                          className="primary"
                          disabled={
                            !boot?.capabilities.image ||
                            !(scene.shotPrompt || scene.description)
                          }
                          onClick={() =>
                            act(async () => {
                              setViewer("board");
                              await startJob("storyboard", {
                                sceneId: scene.id,
                                candidateOnly: true,
                                prompt:
                                  (scene.shotPrompt || scene.description) +
                                  "\n수정 요청: " +
                                  request +
                                  "\n대본 원문은 변경하지 마세요.",
                              });
                            })
                          }
                        >
                          콘티 이미지 만들기
                        </button>
                      </div>
                      {scene.description && (
                        <details>
                          <summary>장면 설명·구도</summary>
                          <p className="scene-description">
                            {scene.description}
                          </p>
                          <p className="scene-description">
                            {scene.shotPrompt}
                          </p>
                        </details>
                      )}
                      {!!scene.storyboards.length && (
                        <div className="boards">
                          {scene.storyboards.map((b, i) => (
                            <button
                              key={b.id}
                              className={
                                b.assetId === scene.imageAssetId
                                  ? "board applied"
                                  : "board"
                              }
                              onClick={() => {
                                editScene((s) => ({
                                  ...s,
                                  imageAssetId: b.assetId,
                                }));
                                setViewer("board");
                              }}
                            >
                              <img
                                alt={`콘티 후보 ${i + 1}`}
                                src={mediaUrl(project.id, b.assetId)}
                              />
                              <span>
                                {b.assetId === scene.imageAssetId
                                  ? "선택됨"
                                  : `후보 ${i + 1} 적용`}
                              </span>
                            </button>
                          ))}
                        </div>
                      )}
                      <button className="full" onClick={() => setTab("export")}>
                        편집 확인 · MP4 →
                      </button>
                    </section>
                  </div>
                )}
              </>
            )}
            {tab === "export" && (
              <>
                <div className="page-heading">
                  <div>
                    <span className="eyebrow">03 / EDIT & EXPORT</span>
                    <h1>내 스타일로 이어진, 한 편</h1>
                    <p>촬영본의 컷·자막을 확인하고 새로운 MP4로 저장하세요.</p>
                  </div>
                  <span className="tag">원본 보존</span>
                </div>
                <div className="export-grid">
                  <section className="export-preview">
                    {latestExport ? (
                      <video
                        key={latestExport.id}
                        aria-label="완성 영상"
                        className="finished-video"
                        controls
                        src={exportUrl(project.id, latestExport.id)}
                      />
                    ) : (
                      <div className="empty-export">
                        <h2>내보낼 준비가 됐나요?</h2>
                        <p>
                          영상 만들기를 누르면 선택한 순서와 자막으로 MP4를
                          만듭니다.
                        </p>
                      </div>
                    )}
                    <div className="timeline">
                      {project.scenes
                        .filter((s) => s.included)
                        .map((s, i) => (
                          <button
                            style={{ flex: Math.max(s.duration, 1) }}
                            key={s.id}
                            onClick={() => {
                              setSceneId(s.id);
                              setTab("scenes");
                            }}
                          >
                            <span>{String(i + 1).padStart(2, "0")}</span>
                            <strong>{s.title}</strong>
                            <small>{s.duration.toFixed(1)}초</small>
                          </button>
                        ))}
                    </div>
                    {latestExport && (
                      <p className="hint">
                        저장된 출력 · 이후 수정한 내용은 다시 영상 만들기를 눌러
                        반영하세요.
                      </p>
                    )}
                  </section>
                  <section className="panel export-settings">
                    <h2>출력 준비</h2>
                    <div className="export-stats">
                      <div>
                        <small>장면</small>
                        <strong>
                          {project.scenes.filter((s) => s.included).length}개
                        </strong>
                      </div>
                      <div>
                        <small>길이</small>
                        <strong>{total.toFixed(1)}초</strong>
                      </div>
                      <div>
                        <small>화면</small>
                        <strong>16:9</strong>
                      </div>
                    </div>
                    {styleControls}
                    <button
                      className="primary full"
                      disabled={!project.scenes.length}
                      onClick={() => act(() => startJob("render"))}
                    >
                      컷·자막 적용해 MP4 만들기
                    </button>
                    {latestExport && (
                      <a
                        className="download full"
                        href={exportUrl(project.id, latestExport.id, true)}
                        download
                      >
                        ↓ MP4 저장
                      </a>
                    )}
                    <button className="full" onClick={() => setTab("scenes")}>
                      장면으로 돌아가기
                    </button>
                    <p className="hint">
                      실제 촬영 영상과 선택한 이미지가 사용됩니다. 녹화 원본을
                      덮어쓰지 않습니다.
                    </p>
                  </section>
                </div>
              </>
            )}
          </fieldset>
        )}
      </main>
      {settingsOpen && boot && (
        <SettingsPanel
          settings={boot.settings}
          fonts={fonts}
          onSettings={(settings) =>
            setBoot((b) => (b ? { ...b, settings } : b))
          }
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </div>
  );
}
