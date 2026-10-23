import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useId,
  cloneElement,
  isValidElement,
} from "react";
import type { ReactNode, ReactElement } from "react";
import { api, ApiError, mediaUrl, exportUrl } from "./api";
import {
  newScene,
  moveScene,
  adoptHighlight,
  visibleCaptions,
  prepareMetadata,
  mergeJobProject,
  uid,
  seconds,
} from "./state";
import type {
  Bootstrap,
  Project,
  Scene,
  Job,
  Asset,
  StyleRecord,
  Settings,
  YouTube,
  Metadata,
  Preparation,
  StyleReference,
} from "./types";

const statusNames = {
  planned: "촬영 전",
  filmed: "촬영 완료",
  edited: "편집 완료",
};
const jobNames: Record<string, string> = {
  "scene-plan": "촬영 계획",
  storyboard: "콘티 생성",
  render: "영상 만들기",
  transcribe: "음성 받아쓰기",
  highlights: "하이라이트 찾기",
  "youtube-connect": "YouTube 연결",
  "youtube-upload": "YouTube 업로드",
  upload: "YouTube 업로드",
  preview: "재생용 미리보기",
};
function Icon({ name, size = 20 }: { name: string; size?: number }) {
  const paths: Record<string, ReactNode> = {
    plus: <path d="M12 5v14M5 12h14" />,
    play: <path d="m9 5 11 7-11 7z" />,
    back: <path d="m14 5-7 7 7 7" />,
    up: <path d="m6 14 6-6 6 6" />,
    down: <path d="m6 10 6 6 6-6" />,
    settings: (
      <>
        <path d="M4 7h16M4 17h16" />
        <circle cx="9" cy="7" r="3" />
        <circle cx="15" cy="17" r="3" />
      </>
    ),
    film: (
      <>
        <rect x="3" y="4" width="18" height="16" rx="3" />
        <path d="M7 4v16M17 4v16M3 9h4m-4 6h4m10-6h4m-4 6h4" />
      </>
    ),
    write: (
      <>
        <path d="m15 4 5 5-10 10-6 1 1-6zM13 6l5 5" />
      </>
    ),
    spark: (
      <>
        <path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z" />
      </>
    ),
    check: <path d="m5 12 4 4L19 6" />,
    upload: (
      <>
        <path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5" />
      </>
    ),
    archive: (
      <>
        <rect x="3" y="3" width="18" height="4" rx="1" />
        <path d="M5 7v14h14V7m-10 5h6" />
      </>
    ),
    youtube: (
      <>
        <rect x="2" y="5" width="20" height="14" rx="4" />
        <path d="m10 9 5 3-5 3z" />
      </>
    ),
    image: (
      <>
        <rect x="3" y="3" width="18" height="18" rx="3" />
        <circle cx="8" cy="8" r="1" />
        <path d="m3 17 6-6 4 4 3-3 5 5" />
      </>
    ),
    voice: (
      <>
        <rect x="9" y="3" width="6" height="12" rx="3" />
        <path d="M5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-4 0h8" />
      </>
    ),
    close: <path d="m6 6 12 12M6 18 18 6" />,
    save: (
      <>
        <path d="M4 3h14l3 3v15H3V3h1m3 0v7h10V3M7 21v-7h10v7" />
      </>
    ),
    clock: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
  };
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name] || paths.film}
    </svg>
  );
}
function Button({
  children,
  icon,
  onClick,
  disabled,
  primary = false,
  className = "",
  title,
  type = "button",
}: {
  children?: ReactNode;
  icon?: string;
  onClick?: () => void;
  disabled?: boolean;
  primary?: boolean;
  className?: string;
  title?: string;
  type?: "button" | "submit";
}) {
  return (
    <button
      type={type}
      className={`btn ${primary ? "primary" : ""} ${className}`}
      title={title}
      aria-label={title}
      onClick={onClick}
      disabled={disabled}
    >
      {icon && <Icon name={icon} size={18} />} {children}
    </button>
  );
}
function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: ReactNode;
  hint?: string;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {isValidElement(children)
        ? cloneElement(
            children as ReactElement<{
              id: string;
              "aria-describedby"?: string;
            }>,
            { id, ...(hint ? { "aria-describedby": id + "-hint" } : {}) },
          )
        : children}
      {hint && <small id={id + "-hint"}>{hint}</small>}
    </div>
  );
}
function Modal({
  title,
  children,
  onClose,
  wide = false,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    d?.showModal();
    return () => d?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={`modal ${wide ? "wide" : ""}`}
      onCancel={onClose}
    >
      <header>
        <h2>{title}</h2>
        <Button icon="close" title="닫기" onClick={onClose} />
      </header>
      {children}
    </dialog>
  );
}
function PickFile({
  label,
  kind,
  onFile,
  disabled = false,
}: {
  label: string;
  kind: "video" | "audio" | "image";
  onFile: (file: File) => void;
  disabled?: boolean;
}) {
  return (
    <label className={`btn file-picker ${disabled ? "disabled" : ""}`}>
      <Icon
        name={
          kind === "audio" ? "voice" : kind === "image" ? "image" : "upload"
        }
        size={17}
      />
      {label}
      <input
        type="file"
        accept={`${kind}/*`}
        disabled={disabled}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFile(f);
          e.target.value = "";
        }}
      />
    </label>
  );
}

export default function App() {
  const [boot, setBoot] = useState<Bootstrap | null>(null),
    [project, setProject] = useState<Project | null>(null),
    [selected, setSelected] = useState(""),
    [dirty, setDirty] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [conflict, setConflict] = useState(false),
    [jobs, setJobs] = useState<Job[]>([]),
    [modal, setModal] = useState<
      "settings" | "youtube" | "export" | "create" | null
    >(null),
    [mode, setMode] = useState<"script" | "highlight">("script"),
    [title, setTitle] = useState(""),
    [time, setTime] = useState(0),
    [tab, setTab] = useState<"script" | "captions" | "media">("script"),
    [showArchived, setShowArchived] = useState(false),
    [source, setSource] = useState(""),
    [candidate, setCandidate] = useState(""),
    [sourceTrack, setSourceTrack] = useState(0);
  const projectRef = useRef(project),
    baseRef = useRef<Project | null>(null),
    dirtyRef = useRef(false),
    jobsRef = useRef(jobs),
    mounted = useRef(true);
  projectRef.current = project;
  dirtyRef.current = dirty;
  jobsRef.current = jobs;
  const scene = project?.scenes.find((s) => s.id === selected),
    activeScenes = project?.scenes.filter((s) => s.included) || [];
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      if (e instanceof ApiError && e.status === 409) setConflict(true);
    } finally {
      if (mounted.current) setBusy(false);
    }
  };
  const bootstrap = useCallback(async () => {
    const b = await api<Bootstrap>("/api/bootstrap");
    setBoot(b);
  }, []);
  useEffect(() => {
    mounted.current = true;
    bootstrap().catch((e) => setError(e.message));
    return () => {
      mounted.current = false;
    };
  }, [bootstrap]);
  const loadProject = async (id: string) => {
    const p = await api<Project>(`/api/projects/${id}`);
    baseRef.current = p;
    setProject(p);
    setSelected(p.scenes.find((s) => s.included)?.id || p.scenes[0]?.id || "");
    setSource(p.assets.find((a) => a.kind === "video")?.id || "");
    setDirty(false);
    setConflict(false);
    setTime(0);
    setCandidate("");
  };
  const editProject = (fn: (p: Project) => Project) => {
    setProject((p) => (p ? fn(p) : p));
    setDirty(true);
    setNotice("");
  };
  const editScene = (patch: Partial<Scene>) =>
    editProject((p) => ({
      ...p,
      scenes: p.scenes.map((s) => (s.id === selected ? { ...s, ...patch } : s)),
    }));
  const save = async () => {
    const p = projectRef.current;
    if (!p) return null;
    if (!dirtyRef.current) return p;
    const saved = await api<Project>(`/api/projects/${p.id}`, "PUT", {
      project: p,
      expectedRevision: p.revision,
    });
    const latest = projectRef.current;
    const changed = latest !== p;
    const next = changed && latest ? mergeJobProject(p, latest, saved) : saved;
    baseRef.current = saved;
    setProject(next);
    setDirty(changed);
    dirtyRef.current = changed;
    projectRef.current = next;
    setConflict(false);
    setNotice(
      changed
        ? "저장 후 새 입력이 있습니다. 다시 저장해 주세요."
        : "작업을 저장했습니다.",
    );
    return saved;
  };
  const addJob = (j: Job) =>
    setJobs((old) => [j, ...old.filter((x) => x.id !== j.id)]);
  const startJob = (endpoint: string, payload: unknown = {}) =>
    run(async () => {
      const p = await save();
      if (!p) return;
      const result = await api<{ job: Job }>(
        `/api/projects/${p.id}/${endpoint}`,
        "POST",
        payload,
      );
      addJob(result.job);
    });
  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      for (const j of jobsRef.current.filter(
        (j) => j.status === "running" || j.status === "queued",
      )) {
        try {
          const next = await api<Job>(`/api/jobs/${j.id}`);
          if (!live) return;
          setJobs((old) => old.map((x) => (x.id === next.id ? next : x)));
          if (next.status === "succeeded") {
            if (projectRef.current) {
              const local = projectRef.current,
                base = baseRef.current;
              const remote = await api<Project>(`/api/projects/${local.id}`);
              if (!live) return;
              const merged =
                dirtyRef.current && base
                  ? mergeJobProject(base, projectRef.current!, remote)
                  : remote;
              baseRef.current = remote;
              setProject(merged);
              projectRef.current = merged;
            }
            await bootstrap();
            setNotice("작업이 완료되었습니다.");
          } else if (next.status === "failed")
            setError(
              next.error?.startsWith("Voice duration exceeds")
                ? "내레이션이 장면보다 깁니다. 음성 전체를 보존하도록 장면 길이를 늘려 주세요."
                : next.error || next.message || "작업을 완료할 수 없습니다.",
            );
        } catch (e) {
          if (live)
            setError(
              e instanceof Error
                ? e.message
                : "진행 상태를 확인할 수 없습니다.",
            );
        }
      }
      if (live) timer = setTimeout(poll, 1200);
    };
    timer = setTimeout(poll, 600);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [bootstrap]);
  useEffect(() => {
    const before = (e: BeforeUnloadEvent) => {
      if (dirtyRef.current) e.preventDefault();
    };
    const keys = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") {
        e.preventDefault();
        run(async () => {
          await save();
        });
      }
    };
    window.addEventListener("beforeunload", before);
    window.addEventListener("keydown", keys);
    return () => {
      window.removeEventListener("beforeunload", before);
      window.removeEventListener("keydown", keys);
    };
  });
  const upload = (
    file: File,
    kind: Asset["kind"],
    target: "videoAssetId" | "voiceAssetId" | "imageAssetId" | "source" | "bgm",
  ) =>
    run(async () => {
      const p = await save();
      if (!p) return;
      const targetScene = selected;
      const result = await api<{ asset: Asset; project: Project; job?: Job }>(
        `/api/projects/${p.id}/assets?name=${encodeURIComponent(file.name)}&kind=${kind}`,
        "POST",
        file,
      );
      if (result.job) addJob(result.job);
      const local = projectRef.current;
      const remote =
        local && dirtyRef.current
          ? mergeJobProject(p, local, result.project)
          : result.project;
      const hadEdits = dirtyRef.current;
      baseRef.current = result.project;
      const next =
        target === "bgm"
          ? { ...remote, bgmAssetId: result.asset.id }
          : target === "source"
            ? remote
            : {
                ...remote,
                scenes: remote.scenes.map((s) =>
                  s.id === targetScene
                    ? {
                        ...s,
                        [target]: result.asset.id,
                        ...(target === "videoAssetId"
                          ? {
                              status: "filmed" as const,
                              duration: result.asset.duration || s.duration,
                              videoIn: 0,
                              videoOut: result.asset.duration || null,
                            }
                          : {}),
                      }
                    : s,
                ),
              };
      setProject(next);
      projectRef.current = next;
      setDirty(hadEdits || target !== "source");
      dirtyRef.current = hadEdits || target !== "source";
      if (target === "source") setSource(result.asset.id);
      setNotice(`${file.name} 파일을 연결했습니다.`);
    });
  const ai = boot?.capabilities?.ai || boot?.capabilities || {},
    aiMessage = ai.message || "설정에서 AI 연결과 지원 기능을 확인하세요.";
  const changeSelection = (id: string) => {
    setSelected(id);
    setTime(0);
    setCandidate("");
  };
  const sourceAsset = project?.assets.find((a) => a.id === source);
  const selectedHighlight = project?.highlights.find((h) => h.id === candidate);
  return (
    <>
      <div className="app-shell">
        <header className="topbar">
          <button
            className="brand"
            onClick={() =>
              run(async () => {
                await save();
                setProject(null);
                await bootstrap();
              })
            }
          >
            <span className="brand-mark">
              <Icon name="film" />
            </span>
            <span>
              creator<span className="brand-light"> studio</span>
              <small>나의 영상 작업실</small>
            </span>
          </button>
          <nav aria-label="작업실 메뉴">
            <Button icon="youtube" onClick={() => setModal("youtube")}>
              YouTube
            </Button>
            <Button icon="settings" onClick={() => setModal("settings")}>
              설정
            </Button>
            <span className="local-pill">
              <i />
              로컬 작업실
            </span>
          </nav>
        </header>
        {error && (
          <div className="banner error" role="alert">
            <div>
              <strong>
                {conflict
                  ? "다른 작업에서 프로젝트가 변경되었습니다."
                  : "작업을 확인해 주세요."}
              </strong>
              <span>{error}</span>
              {conflict && (
                <span>
                  현재 입력은 남아 있습니다. 최근 저장본을 다시 열거나, 현재
                  작업을 새 프로젝트로 복사할 수 있습니다.
                </span>
              )}
            </div>
            {conflict && (
              <>
                <Button
                  onClick={() =>
                    run(async () => {
                      if (project) await loadProject(project.id);
                    })
                  }
                >
                  최근 저장본 열기
                </Button>
                <Button
                  onClick={() =>
                    run(async () => {
                      const p = projectRef.current;
                      if (!p) return;
                      const copy = await api<Project>("/api/projects", "POST", {
                        title: p.title + " (복사)",
                        mode: p.mode,
                      });
                      const saved = await api<Project>(
                        `/api/projects/${copy.id}`,
                        "PUT",
                        {
                          project: {
                            ...copy,
                            style: p.style,
                            scenes: p.scenes.map((s) => ({
                              ...s,
                              videoAssetId: null,
                              voiceAssetId: null,
                              imageAssetId: null,
                              storyboards: [],
                            })),
                          },
                          expectedRevision: copy.revision,
                        },
                      );
                      await loadProject(saved.id);
                      setNotice(
                        "입력 내용을 복사했습니다. 미디어는 다시 연결해 주세요.",
                      );
                    })
                  }
                >
                  입력 내용 복사
                </Button>
              </>
            )}
            <Button
              icon="close"
              title="알림 닫기"
              onClick={() => setError("")}
            />
          </div>
        )}
        {notice && (
          <div className="banner notice" role="status">
            <Icon name="check" size={18} />
            <span>{notice}</span>
            <Button
              icon="close"
              title="알림 닫기"
              onClick={() => setNotice("")}
            />
          </div>
        )}
        {!project ? (
          <main className="home">
            <div className="home-heading">
              <p className="eyebrow">MAKE SOMETHING YOURS</p>
              <h1>
                다음 이야기를
                <br />
                만들어 볼까요?
              </h1>
              <p>
                떠오른 대본부터 방송 속 한 순간까지.
                <br />
                당신의 스타일로, 한 편의 영상이 되는 작업실.
              </p>
            </div>
            <div className="mode-grid">
              <button
                className="mode-card"
                onClick={() => {
                  setMode("highlight");
                  setTitle("");
                  setModal("create");
                }}
              >
                <span className="mode-icon">
                  <Icon name="film" size={30} />
                </span>
                <span className="tiny">FROM YOUR LIVE</span>
                <h2>방송 하이라이트</h2>
                <p>
                  녹화에서 좋은 순간을 찾고,
                  <br />
                  잘라 붙여 나만의 하이라이트로.
                </p>
                <span className="mode-link">
                  방송 영상으로 시작 <span>↗</span>
                </span>
                <div className="card-decoration wave" aria-hidden="true">
                  ▂ ▅ ▃ ▇ ▄ ▆ ▂ ▅ ▃ ▆ ▄ ▂
                </div>
              </button>
              <button
                className="mode-card script-mode"
                onClick={() => {
                  setMode("script");
                  setTitle("");
                  setModal("create");
                }}
              >
                <span className="mode-icon">
                  <Icon name="write" size={30} />
                </span>
                <span className="tiny">FROM YOUR IDEA</span>
                <h2>대본·내레이션</h2>
                <p>
                  대본을 쓰고 콘티를 만들고,
                  <br />
                  직접 찍은 화면에 이야기를 더해요.
                </p>
                <span className="mode-link">
                  새 이야기로 시작 <span>↗</span>
                </span>
                <div className="card-decoration lines" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </div>
              </button>
            </div>
            <section className="recent">
              <div className="section-heading">
                <h2>최근 작업</h2>
                <span>{boot?.projects.length || 0}개의 프로젝트</span>
              </div>
              {!boot && !error ? (
                <p className="empty-note">작업실을 불러오는 중입니다…</p>
              ) : boot?.projects.length ? (
                <div className="recent-grid">
                  {boot.projects.map((p) => (
                    <button
                      key={p.id}
                      className="recent-card"
                      onClick={() => run(() => loadProject(p.id))}
                    >
                      <div className="recent-placeholder">
                        <Icon
                          name={p.mode === "script" ? "write" : "film"}
                          size={26}
                        />
                      </div>
                      <div>
                        <span className="tiny">
                          {p.mode === "script"
                            ? "대본·내레이션"
                            : "방송 하이라이트"}
                        </span>
                        <h3>{p.title}</h3>
                        <small>
                          {new Date(p.updatedAt).toLocaleDateString("ko-KR")}
                        </small>
                      </div>
                      <span>↗</span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="recent-empty">
                  <Icon name="clock" size={22} />
                  <div>
                    <strong>첫 이야기를 기다리고 있어요.</strong>
                    <p>
                      위에서 작업 방식을 선택하면 프로젝트가 여기에 저장됩니다.
                    </p>
                  </div>
                </div>
              )}
            </section>
            <footer className="home-footer">
              <span>장면을 쌓고, 이야기를 완성하세요.</span>
              <span>LOCAL FIRST · CREATOR STUDIO</span>
            </footer>
          </main>
        ) : (
          <main className="workspace">
            <div className="project-bar">
              <div className="project-heading">
                <Button
                  icon="back"
                  title="홈으로"
                  onClick={() =>
                    run(async () => {
                      await save();
                      setProject(null);
                      await bootstrap();
                    })
                  }
                />
                <div>
                  <span className="tiny">
                    {project.mode === "script"
                      ? "대본·내레이션"
                      : "방송 하이라이트"}
                  </span>
                  <input
                    className="project-title"
                    aria-label="프로젝트 제목"
                    value={project.title}
                    onChange={(e) =>
                      editProject((p) => ({ ...p, title: e.target.value }))
                    }
                  />
                </div>
              </div>
              <div className="project-actions">
                <span className={`save-state ${dirty ? "unsaved" : ""}`}>
                  <i />
                  {dirty ? "저장하지 않은 변경" : "모든 변경 저장됨"}
                </span>
                <Button
                  icon="save"
                  disabled={busy || !dirty}
                  onClick={() =>
                    run(async () => {
                      await save();
                    })
                  }
                >
                  저장
                </Button>
                <Button primary icon="play" onClick={() => setModal("export")}>
                  영상 만들기
                </Button>
              </div>
            </div>
            {project.mode === "highlight" && (
              <section className="highlight-panel">
                <div className="section-heading">
                  <div>
                    <span className="tiny">01 · 좋은 순간 찾기</span>
                    <h2>방송 원본</h2>
                  </div>
                  <PickFile
                    label="녹화 파일 추가"
                    kind="video"
                    disabled={busy}
                    onFile={(f) => upload(f, "video", "source")}
                  />
                </div>
                <div className="source-tools">
                  <select
                    aria-label="방송 원본 선택"
                    value={source}
                    onChange={(e) => {
                      setSource(e.target.value);
                      setSourceTrack(0);
                      setCandidate("");
                    }}
                  >
                    <option value="">원본 영상을 선택하세요</option>
                    {project.assets
                      .filter((a) => a.kind === "video")
                      .map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.name}
                        </option>
                      ))}
                  </select>
                  <Button
                    icon="voice"
                    disabled={busy || !source}
                    onClick={() =>
                      startJob("transcribe", {
                        assetId: source,
                        audioStream: sourceTrack,
                      })
                    }
                  >
                    음성 받아쓰기
                  </Button>
                  <Button
                    icon="spark"
                    disabled={busy || !source}
                    onClick={() =>
                      startJob("highlights", {
                        assetId: source,
                        audioStream: sourceTrack,
                      })
                    }
                  >
                    AI 후보 찾기
                  </Button>
                </div>
                <p className="helper">
                  원본 음성을 먼저 받아쓴 뒤 후보를 찾으세요. 추천 이유와 실제
                  구간을 보고 장면으로 가져옵니다.
                </p>
                <TrackPicker
                  project={project}
                  assetId={source}
                  value={sourceTrack}
                  onChange={setSourceTrack}
                  label="받아쓰기 오디오 트랙"
                />
                {!!sourceAsset?.transcript?.length && (
                  <details className="advanced source-transcript">
                    <summary>받아쓴 내용 보기</summary>
                    {sourceAsset.transcript.map((segment, i) => (
                      <p key={i}>
                        <span>
                          {seconds(segment.start)} — {seconds(segment.end)}
                        </span>
                        {segment.text}
                      </p>
                    ))}
                  </details>
                )}
                {project.highlights.length > 0 && (
                  <div className="candidate-list">
                    {project.highlights
                      .filter((h) => !source || h.sourceAssetId === source)
                      .map((h) => (
                        <div
                          key={h.id}
                          className={`candidate ${candidate === h.id ? "active" : ""}`}
                        >
                          <button
                            onClick={() => {
                              setCandidate(h.id);
                              setTime(0);
                            }}
                          >
                            <span className="tiny">
                              {seconds(h.start)} — {seconds(h.end)}
                            </span>
                            <strong>{h.title}</strong>
                            <p>{h.reason}</p>
                          </button>
                          <div className="candidate-trim">
                            <label>
                              시작 (초)
                              <input
                                type="number"
                                min="0"
                                step="0.1"
                                aria-label={`${h.title} 시작`}
                                value={h.start}
                                onChange={(e) =>
                                  editProject((p) => ({
                                    ...p,
                                    highlights: p.highlights.map((x) =>
                                      x.id === h.id
                                        ? {
                                            ...x,
                                            start: Number(e.target.value),
                                          }
                                        : x,
                                    ),
                                  }))
                                }
                              />
                            </label>
                            <label>
                              끝 (초)
                              <input
                                type="number"
                                min="0"
                                step="0.1"
                                aria-label={`${h.title} 끝`}
                                value={h.end}
                                onChange={(e) =>
                                  editProject((p) => ({
                                    ...p,
                                    highlights: p.highlights.map((x) =>
                                      x.id === h.id
                                        ? { ...x, end: Number(e.target.value) }
                                        : x,
                                    ),
                                  }))
                                }
                              />
                            </label>
                          </div>
                          <Button
                            disabled={h.included || h.end <= h.start}
                            onClick={() => {
                              const s = adoptHighlight(h);
                              editProject((p) => ({
                                ...p,
                                scenes: [...p.scenes, s],
                                highlights: p.highlights.map((x) =>
                                  x.id === h.id ? { ...x, included: true } : x,
                                ),
                              }));
                              changeSelection(s.id);
                            }}
                          >
                            {h.included ? "가져옴" : "장면으로 가져오기"}
                          </Button>
                        </div>
                      ))}
                  </div>
                )}
              </section>
            )}
            <div className="editor-grid">
              <aside className="scene-rail">
                <div className="rail-heading">
                  <h2>
                    장면{" "}
                    <span>
                      {activeScenes.length.toString().padStart(2, "0")}
                    </span>
                  </h2>
                  <Button
                    icon="plus"
                    title="장면 추가"
                    onClick={() => {
                      const s = newScene();
                      s.title = `장면 ${project.scenes.length + 1}`;
                      editProject((p) => ({ ...p, scenes: [...p.scenes, s] }));
                      changeSelection(s.id);
                    }}
                  />
                </div>
                <div className="scene-list">
                  {project.scenes
                    .filter((s) => s.included || showArchived)
                    .map((s, i) => (
                      <article
                        key={s.id}
                        className={`scene-card ${selected === s.id ? "selected" : ""} ${!s.included ? "archived" : ""}`}
                      >
                        <button
                          className="scene-select"
                          onClick={() => changeSelection(s.id)}
                        >
                          <div className="scene-thumb">
                            {s.imageAssetId ? (
                              <img
                                src={mediaUrl(project.id, s.imageAssetId)}
                                alt=""
                              />
                            ) : s.videoAssetId ? (
                              <Icon name="film" size={28} />
                            ) : (
                              <span>{(i + 1).toString().padStart(2, "0")}</span>
                            )}
                            <span className="duration-tag">
                              {seconds(s.duration)}
                            </span>
                          </div>
                          <div className="scene-info">
                            <span className={`status-dot ${s.status}`}>
                              {!s.included ? "보관됨" : statusNames[s.status]}
                            </span>
                            <strong>{s.title}</strong>
                            <p>
                              {s.script || "이 장면의 이야기를 적어 주세요."}
                            </p>
                          </div>
                        </button>
                        {selected === s.id && (
                          <div className="scene-card-tools">
                            <Button
                              icon="up"
                              title="장면 위로"
                              disabled={i === 0}
                              onClick={() =>
                                editProject((p) => ({
                                  ...p,
                                  scenes: moveScene(p.scenes, s.id, -1),
                                }))
                              }
                            />
                            <Button
                              icon="down"
                              title="장면 아래로"
                              disabled={i === project.scenes.length - 1}
                              onClick={() =>
                                editProject((p) => ({
                                  ...p,
                                  scenes: moveScene(p.scenes, s.id, 1),
                                }))
                              }
                            />
                            <Button
                              icon="archive"
                              title={s.included ? "장면 보관" : "장면 복원"}
                              onClick={() =>
                                editScene({ included: !s.included })
                              }
                            >
                              {s.included ? "보관" : "복원"}
                            </Button>
                          </div>
                        )}
                      </article>
                    ))}
                  {project.scenes.length === 0 && (
                    <p className="empty-note">
                      첫 장면을 추가해
                      <br />
                      이야기를 시작하세요.
                    </p>
                  )}
                </div>
                <button
                  className="add-scene"
                  onClick={() => {
                    const s = newScene();
                    s.title = `장면 ${project.scenes.length + 1}`;
                    editProject((p) => ({ ...p, scenes: [...p.scenes, s] }));
                    changeSelection(s.id);
                  }}
                >
                  <Icon name="plus" size={17} /> 새 장면
                </button>
                <label className="checkline archive-toggle">
                  <input
                    type="checkbox"
                    checked={showArchived}
                    onChange={(e) => setShowArchived(e.target.checked)}
                  />
                  보관한 장면 보기
                </label>
                <div className="rail-footer">
                  <span>
                    {seconds(
                      activeScenes.reduce((sum, s) => sum + s.duration, 0),
                    )}
                  </span>
                  <small>전체 영상 길이</small>
                </div>
              </aside>
              <section className="preview-column">
                <div className="preview-heading">
                  <span className="eyebrow">
                    {selectedHighlight ? "HIGHLIGHT PREVIEW" : "SCENE PREVIEW"}
                  </span>
                  <span>
                    {selectedHighlight?.title || scene?.title || "새로운 장면"}
                  </span>
                </div>
                <Preview
                  key={`${selected}:${candidate}`}
                  project={project}
                  scene={scene}
                  highlight={selectedHighlight}
                  time={time}
                  onTime={setTime}
                  onRetry={(assetId) => startJob("preview", { assetId })}
                  retryBusy={jobs.some(
                    (j) =>
                      j.kind === "preview" &&
                      ["queued", "running"].includes(j.status),
                  )}
                />
                <div className="preview-meta">
                  <span>
                    <Icon name="clock" size={16} />
                    {seconds(time)}{" "}
                    <span className="muted">
                      /{" "}
                      {seconds(
                        selectedHighlight
                          ? selectedHighlight.end - selectedHighlight.start
                          : scene?.duration || 0,
                      )}
                    </span>
                  </span>
                  <span>
                    {selectedHighlight
                      ? "추천 구간을 재생해 확인하세요."
                      : scene?.videoAssetId
                        ? "실제 촬영 영상"
                        : scene?.imageAssetId
                          ? "선택한 콘티"
                          : "미디어를 연결하면 여기서 미리 볼 수 있어요."}
                  </span>
                </div>
                {scene && (
                  <>
                    <div className="scene-summary">
                      <span className="tiny">이 장면의 화면</span>
                      <p>
                        {scene.description ||
                          "화면에 무엇이 보이는지, 어떻게 촬영할지 적어 주세요."}
                      </p>
                      <span className={`status-chip ${scene.status}`}>
                        {statusNames[scene.status]}
                      </span>
                    </div>
                    <section className="boards">
                      <div className="section-heading">
                        <h3>
                          콘티 보관함 <span>{scene.storyboards.length}</span>
                        </h3>
                        <span>이전 콘티도 함께 보관됩니다</span>
                      </div>
                      {scene.storyboards.length ? (
                        <div className="board-list">
                          {scene.storyboards.map((b, i) => (
                            <button
                              key={b.id}
                              className={
                                scene.imageAssetId === b.assetId ? "active" : ""
                              }
                              title={b.prompt}
                              onClick={() =>
                                editScene({ imageAssetId: b.assetId })
                              }
                            >
                              <img
                                src={mediaUrl(project.id, b.assetId)}
                                alt={`콘티 ${i + 1}`}
                              />
                              <span>
                                안 {(i + 1).toString().padStart(2, "0")}
                              </span>
                              {scene.imageAssetId === b.assetId && (
                                <Icon name="check" size={15} />
                              )}
                            </button>
                          ))}
                        </div>
                      ) : (
                        <div className="boards-empty">
                          <Icon name="image" size={23} />
                          <p>
                            촬영 계획에서 콘티를 생성하거나 이미지를 연결하세요.
                          </p>
                        </div>
                      )}
                    </section>
                  </>
                )}
              </section>
              <aside className="inspector">
                {scene ? (
                  <>
                    <div className="inspector-header">
                      <span className="tiny">장면 편집</span>
                      <input
                        className="scene-title"
                        aria-label="장면 제목"
                        value={scene.title}
                        onChange={(e) => editScene({ title: e.target.value })}
                      />
                      <select
                        className="status-select"
                        aria-label="촬영 상태"
                        value={scene.status}
                        onChange={(e) =>
                          editScene({
                            status: e.target.value as Scene["status"],
                          })
                        }
                      >
                        {Object.entries(statusNames).map(([k, v]) => (
                          <option key={k} value={k}>
                            {v}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div
                      className="tabs"
                      role="tablist"
                      aria-label="장면 편집 영역"
                    >
                      {(["script", "captions", "media"] as const).map((k) => (
                        <button
                          key={k}
                          role="tab"
                          aria-selected={tab === k}
                          onClick={() => setTab(k)}
                        >
                          {k === "script"
                            ? "대본·촬영"
                            : k === "captions"
                              ? "자막"
                              : "파일·길이"}
                        </button>
                      ))}
                    </div>
                    <div className="inspector-body">
                      {tab === "script" ? (
                        <>
                          <Field
                            label="화자"
                            hint="대본 안의 화자 표기도 그대로 보존됩니다."
                          >
                            <input
                              value={scene.speaker || ""}
                              placeholder="예: 해작, 시청자"
                              onChange={(e) =>
                                editScene({ speaker: e.target.value })
                              }
                            />
                          </Field>
                          <Field label="대본 전체">
                            <textarea
                              className="script-input"
                              value={scene.script}
                              placeholder={
                                "화자와 대사를 함께 적어 주세요.\n\n해작: 오늘은 이 장면부터 시작해 볼까요?"
                              }
                              onChange={(e) =>
                                editScene({ script: e.target.value })
                              }
                            />
                          </Field>
                          <Field label="화면·촬영 설명">
                            <textarea
                              rows={4}
                              value={scene.description}
                              placeholder="보여줄 화면, 구도, 카메라 움직임…"
                              onChange={(e) =>
                                editScene({ description: e.target.value })
                              }
                            />
                          </Field>
                          <div className="ai-action">
                            <Button
                              icon="spark"
                              disabled={busy}
                              onClick={() =>
                                startJob("scene-plan", { sceneId: scene.id })
                              }
                            >
                              AI 촬영 계획
                            </Button>
                            <small>{aiMessage}</small>
                          </div>
                          <details className="advanced">
                            <summary>콘티 프롬프트 · 이미지 생성</summary>
                            <Field label="이미지 프롬프트">
                              <textarea
                                rows={5}
                                value={scene.shotPrompt}
                                placeholder="촬영 계획을 먼저 만들거나 직접 입력하세요."
                                onChange={(e) =>
                                  editScene({ shotPrompt: e.target.value })
                                }
                              />
                            </Field>
                            <Button
                              primary
                              icon="spark"
                              disabled={busy || !scene.shotPrompt.trim()}
                              onClick={() =>
                                startJob("storyboard", {
                                  sceneId: scene.id,
                                  prompt: scene.shotPrompt,
                                  referenceAssetIds: scene.imageAssetId
                                    ? [scene.imageAssetId]
                                    : [],
                                })
                              }
                            >
                              {scene.storyboards.length
                                ? "수정 콘티 생성"
                                : "콘티 생성"}
                            </Button>
                            <p className="helper">
                              현재 콘티는 참고 이미지로 전달됩니다. 새 안을
                              생성해도 기존 이미지를 지우지 않습니다.
                            </p>
                          </details>
                        </>
                      ) : tab === "captions" ? (
                        <>
                          <div className="section-heading">
                            <div>
                              <h3>자막 타이밍</h3>
                              <small>장면 시작을 0초로 입력하세요.</small>
                            </div>
                            <Button
                              icon="plus"
                              title="자막 추가"
                              onClick={() =>
                                editScene({
                                  captions: [
                                    ...scene.captions,
                                    {
                                      id: uid(),
                                      start: 0,
                                      end: Math.min(4, scene.duration),
                                      text: scene.script || "",
                                    },
                                  ],
                                })
                              }
                            />
                          </div>
                          <div className="caption-list">
                            {scene.captions.map((c, i) => (
                              <div className="caption-edit" key={c.id}>
                                <div className="caption-timing">
                                  <span>
                                    {(i + 1).toString().padStart(2, "0")}
                                  </span>
                                  <label>
                                    시작
                                    <input
                                      type="number"
                                      min="0"
                                      step="0.1"
                                      value={c.start}
                                      onChange={(e) =>
                                        editScene({
                                          captions: scene.captions.map((x) =>
                                            x.id === c.id
                                              ? {
                                                  ...x,
                                                  start: Number(e.target.value),
                                                }
                                              : x,
                                          ),
                                        })
                                      }
                                    />
                                  </label>
                                  <span>→</span>
                                  <label>
                                    끝
                                    <input
                                      type="number"
                                      min="0"
                                      step="0.1"
                                      value={c.end}
                                      onChange={(e) =>
                                        editScene({
                                          captions: scene.captions.map((x) =>
                                            x.id === c.id
                                              ? {
                                                  ...x,
                                                  end: Number(e.target.value),
                                                }
                                              : x,
                                          ),
                                        })
                                      }
                                    />
                                  </label>
                                  <Button
                                    icon="close"
                                    title="자막 삭제"
                                    onClick={() =>
                                      editScene({
                                        captions: scene.captions.filter(
                                          (x) => x.id !== c.id,
                                        ),
                                      })
                                    }
                                  />
                                </div>
                                <textarea
                                  rows={2}
                                  aria-label={`자막 ${i + 1} 내용`}
                                  value={c.text}
                                  onChange={(e) =>
                                    editScene({
                                      captions: scene.captions.map((x) =>
                                        x.id === c.id
                                          ? { ...x, text: e.target.value }
                                          : x,
                                      ),
                                    })
                                  }
                                />
                              </div>
                            ))}
                          </div>
                          {!scene.captions.length && (
                            <p className="empty-note">
                              자막을 추가하거나 음성을 받아쓰세요.
                              <br />
                              시간과 내용을 바꾸면 미리보기에 반영됩니다.
                            </p>
                          )}
                          <Button
                            icon="voice"
                            disabled={
                              busy ||
                              !(scene.voiceAssetId || scene.videoAssetId)
                            }
                            onClick={() =>
                              startJob("transcribe", {
                                sceneId: scene.id,
                                audioStream: scene.voiceAssetId
                                  ? scene.voiceAudioStream || 0
                                  : scene.audioStream || 0,
                              })
                            }
                          >
                            이 장면 음성 받아쓰기
                          </Button>
                          <div className="caption-scrub">
                            <label>
                              자막 미리보기 · {seconds(time)}
                              <input
                                type="range"
                                min="0"
                                max={scene.duration}
                                step="0.1"
                                value={time}
                                onChange={(e) =>
                                  setTime(Number(e.target.value))
                                }
                              />
                            </label>
                          </div>
                        </>
                      ) : (
                        <>
                          <MediaField
                            title="촬영 영상"
                            kind="video"
                            value={scene.videoAssetId}
                            project={project}
                            busy={busy}
                            onChange={(v) =>
                              editScene({ videoAssetId: v || null })
                            }
                            onFile={(f) => upload(f, "video", "videoAssetId")}
                          />
                          <TrackPicker
                            project={project}
                            assetId={scene.videoAssetId}
                            value={scene.audioStream || 0}
                            onChange={(v) => editScene({ audioStream: v })}
                            label="원본 소리 트랙"
                          />
                          <MediaField
                            title="내레이션"
                            kind="audio"
                            value={scene.voiceAssetId}
                            project={project}
                            busy={busy}
                            onChange={(v) =>
                              editScene({ voiceAssetId: v || null })
                            }
                            onFile={(f) => upload(f, "audio", "voiceAssetId")}
                          />
                          <TrackPicker
                            project={project}
                            assetId={scene.voiceAssetId}
                            value={scene.voiceAudioStream || 0}
                            onChange={(v) => editScene({ voiceAudioStream: v })}
                            label="내레이션 소리 트랙"
                          />
                          <MediaField
                            title="콘티·이미지"
                            kind="image"
                            value={scene.imageAssetId}
                            project={project}
                            busy={busy}
                            onChange={(v) =>
                              editScene({ imageAssetId: v || null })
                            }
                            onFile={(f) => upload(f, "image", "imageAssetId")}
                          />
                          <div className="timing-grid">
                            <Field label="장면 길이 (초)">
                              <input
                                type="number"
                                min="0.1"
                                step="0.1"
                                value={scene.duration}
                                onChange={(e) =>
                                  editScene({
                                    duration: Number(e.target.value),
                                  })
                                }
                              />
                            </Field>
                            <Field label="원본 시작 (초)">
                              <input
                                type="number"
                                min="0"
                                step="0.1"
                                value={scene.videoIn}
                                onChange={(e) =>
                                  editScene({ videoIn: Number(e.target.value) })
                                }
                              />
                            </Field>
                            <Field label="원본 끝 (초)">
                              <input
                                type="number"
                                min="0"
                                step="0.1"
                                value={scene.videoOut ?? ""}
                                placeholder="자동"
                                onChange={(e) => {
                                  const end =
                                    e.target.value === ""
                                      ? null
                                      : Number(e.target.value);
                                  editScene({
                                    videoOut: end,
                                    ...(end !== null && end > scene.videoIn
                                      ? { duration: end - scene.videoIn }
                                      : {}),
                                  });
                                }}
                              />
                            </Field>
                          </div>
                          {(project.assets.find(
                            (a) => a.id === scene.voiceAssetId,
                          )?.duration || 0) >
                            scene.duration + 0.05 && (
                            <p className="inline-error">
                              내레이션이 장면보다 길어요. 음성 전체를 보존하려면
                              장면 길이를{" "}
                              {Math.ceil(
                                (project.assets.find(
                                  (a) => a.id === scene.voiceAssetId,
                                )?.duration || 0) * 10,
                              ) / 10}
                              초 이상으로 늘려 주세요.
                            </p>
                          )}
                          <p className="helper">
                            시작·끝은 원본 영상의 시간입니다. 끝을 지정하면 선택
                            구간의 길이가 반영됩니다.
                          </p>
                        </>
                      )}
                      <details className="advanced style-details">
                        <summary>스타일 · 소리 · BGM</summary>
                        <StyleEditor
                          project={project}
                          styles={boot?.styles || []}
                          onEdit={editProject}
                          onSaveStyle={(name) =>
                            run(async () => {
                              const r = await api<StyleRecord>(
                                "/api/styles",
                                "POST",
                                { name, style: project.style },
                              );
                              setBoot((b) =>
                                b ? { ...b, styles: [...b.styles, r] } : b,
                              );
                              setNotice("스타일을 저장했습니다.");
                            })
                          }
                          onBgm={(f) => upload(f, "audio", "bgm")}
                          onReference={(f) =>
                            run(async () => {
                              const ref = await api<StyleReference>(
                                `/api/style-references?name=${encodeURIComponent(f.name)}`,
                                "POST",
                                f,
                              );
                              editProject((p) => ({
                                ...p,
                                style: {
                                  ...p.style,
                                  referenceImages: [
                                    ...(p.style.referenceImages || []),
                                    ref,
                                  ],
                                },
                              }));
                              setNotice("스타일 참고 이미지를 추가했습니다.");
                            })
                          }
                          busy={busy}
                        />
                      </details>
                    </div>
                  </>
                ) : (
                  <div className="inspector-empty">
                    <Icon name="write" size={32} />
                    <h2>장면부터 시작해요.</h2>
                    <p>
                      장면을 추가하면 대본, 촬영 설명,
                      <br />
                      자막을 함께 편집할 수 있어요.
                    </p>
                  </div>
                )}
              </aside>
            </div>
          </main>
        )}
        {jobs.length > 0 && (
          <div
            className="jobs-dock"
            aria-label="작업 진행 상태"
            aria-live="polite"
          >
            {jobs.map((j) => (
              <div key={j.id} className={`job-card ${j.status}`}>
                <div className="job-top">
                  <strong>{jobNames[j.kind] || "작업"}</strong>
                  <span>
                    {j.status === "succeeded"
                      ? "완료"
                      : j.status === "failed"
                        ? "실패"
                        : j.status === "cancelled"
                          ? "취소됨"
                          : `${Math.round(j.progress * 100)}%`}
                  </span>
                  {j.status === "running" || j.status === "queued" ? (
                    <Button
                      title="작업 취소"
                      onClick={() =>
                        run(async () => {
                          const r = await api<Job>(
                            `/api/jobs/${j.id}/cancel`,
                            "POST",
                            {},
                          );
                          setJobs((old) =>
                            old.map((x) => (x.id === j.id ? r : x)),
                          );
                        })
                      }
                    >
                      취소
                    </Button>
                  ) : (
                    <Button
                      icon="close"
                      title="진행 알림 닫기"
                      onClick={() =>
                        setJobs((old) => old.filter((x) => x.id !== j.id))
                      }
                    />
                  )}
                </div>
                <p>{j.error || j.message}</p>
                {typeof j.result?.url === "string" && (
                  <a
                    className="job-result-link"
                    href={j.result.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    YouTube 영상 열기 ↗
                  </a>
                )}
                <progress value={j.progress} max="1" />
              </div>
            ))}
          </div>
        )}
      </div>
      {modal === "create" && (
        <Modal
          title={mode === "script" ? "새 이야기 시작" : "새 하이라이트 시작"}
          onClose={() => setModal(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run(async () => {
                const p = await api<Project>("/api/projects", "POST", {
                  title: title.trim() || "제목 없는 프로젝트",
                  mode,
                });
                await loadProject(p.id);
                setModal(null);
                await bootstrap();
              });
            }}
          >
            <p className="modal-intro">
              프로젝트 이름을 정해 주세요. 작업 중에도 바꿀 수 있어요.
            </p>
            <Field label="프로젝트 이름">
              <input
                autoFocus
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={
                  mode === "script"
                    ? "예: 오늘의 개발 이야기"
                    : "예: 금요일 방송 하이라이트"
                }
              />
            </Field>
            <div className="modal-actions">
              <Button onClick={() => setModal(null)}>취소</Button>
              <Button type="submit" primary disabled={busy}>
                작업실 열기 ↗
              </Button>
            </div>
          </form>
        </Modal>
      )}
      {modal === "settings" && boot && (
        <SettingsPanel
          initial={boot.settings}
          capabilities={boot.capabilities}
          busy={busy}
          onClose={() => setModal(null)}
          onSave={(value) =>
            run(async () => {
              const r = await api<Settings>("/api/settings", "PUT", value);
              setBoot((b) => (b ? { ...b, settings: r } : b));
              await bootstrap();
              setNotice("AI 설정을 저장했습니다.");
              setModal(null);
            })
          }
        />
      )}
      {modal === "youtube" && (
        <YouTubePanel
          initial={boot?.youtube}
          busy={busy}
          onClose={() => setModal(null)}
          onJob={addJob}
          run={run}
        />
      )}
      {modal === "export" && project && (
        <ExportPanel
          jobs={jobs.filter((j) => ["render", "upload"].includes(j.kind))}
          onCancel={(id) =>
            run(async () => {
              const r = await api<Job>(`/api/jobs/${id}/cancel`, "POST", {});
              setJobs((old) => old.map((x) => (x.id === id ? r : x)));
            })
          }
          project={project}
          youtube={boot?.youtube}
          busy={busy}
          onClose={() => setModal(null)}
          onRender={() => startJob("render")}
          onPrepare={async (exportId, metadata) => {
            await save();
            return api<Preparation>(
              `/api/projects/${project.id}/upload/prepare`,
              "POST",
              { exportId, metadata },
            );
          }}
          onUpload={(exportId, metadata, confirmationToken) =>
            run(async () => {
              const r = await api<{ job: Job }>(
                `/api/projects/${project.id}/upload`,
                "POST",
                { exportId, metadata, confirmationToken },
              );
              addJob(r.job);
              setNotice("YouTube 업로드를 시작했습니다.");
            })
          }
        />
      )}
    </>
  );
}

function Preview({
  project,
  scene,
  highlight,
  time,
  onTime,
  onRetry,
  retryBusy,
}: {
  project: Project;
  scene?: Scene;
  highlight?: Project["highlights"][number];
  time: number;
  onTime: (n: number) => void;
  onRetry: (assetId: string) => void;
  retryBusy: boolean;
}) {
  const video = useRef<HTMLVideoElement>(null),
    voice = useRef<HTMLAudioElement>(null),
    bgm = useRef<HTMLAudioElement>(null);
  const sourceId = highlight?.sourceAssetId || scene?.videoAssetId;
  const sourceAsset = project.assets.find((a) => a.id === sourceId),
    [playbackError, setPlaybackError] = useState(false),
    [playbackAttempt, setPlaybackAttempt] = useState(0);
  useEffect(() => {
    setPlaybackError(false);
  }, [sourceId, sourceAsset?.previewReady]);
  const pending = sourceAsset?.previewNeeded && !sourceAsset.previewReady;
  const nativeUrl = (assetId: string) =>
    mediaUrl(project.id, assetId) +
    (project.assets.find((a) => a.id === assetId)?.previewReady
      ? "?preview=ready"
      : "");
  const start = highlight?.start ?? scene?.videoIn ?? 0;
  const end =
    highlight?.end ?? scene?.videoOut ?? start + (scene?.duration || 0);
  const captions =
    scene && !highlight ? visibleCaptions(scene.captions, time) : [];
  useEffect(() => {
    if (video.current)
      video.current.volume = Math.min(
        1,
        Math.max(0, project.style.originalVolume),
      );
    if (voice.current)
      voice.current.volume = Math.min(
        1,
        Math.max(0, project.style.voiceVolume),
      );
    if (bgm.current)
      bgm.current.volume = Math.min(1, Math.max(0, project.style.bgmVolume));
  }, [project.style]);
  useEffect(() => {
    const v = video.current;
    if (v && Math.abs(v.currentTime - start - time) > 0.6 && v.paused)
      v.currentTime = start + time;
  }, [time, start]);
  const sync = (play: boolean) => {
    for (const a of [voice.current, bgm.current]) {
      if (a) {
        a.currentTime = video.current
          ? video.current.currentTime - start
          : time;
        if (play) a.play().catch(() => {});
        else a.pause();
      }
    }
  };
  return (
    <>
      <div className="preview-frame">
        {sourceId && (pending || playbackError) ? (
          <div className="preview-empty">
            <Icon name="film" size={36} />
            <h3>
              {pending
                ? "재생용 미리보기를 준비하고 있어요."
                : "이 파일의 미리보기를 다시 준비하세요."}
            </h3>
            <p>원본은 그대로 두고 브라우저에서 재생할 복사본을 만듭니다.</p>
            <Button
              disabled={retryBusy}
              onClick={() => {
                onRetry(sourceId);
                setPlaybackError(false);
                setPlaybackAttempt((n) => n + 1);
              }}
            >
              미리보기 다시 만들기
            </Button>
          </div>
        ) : sourceId ? (
          <video
            key={`${sourceId}:${sourceAsset?.previewReady}:${playbackAttempt}`}
            ref={video}
            controls
            playsInline
            onError={() => setPlaybackError(true)}
            src={
              nativeUrl(sourceId) +
              (sourceAsset?.previewReady ? "&" : "?") +
              `attempt=${playbackAttempt}`
            }
            onLoadedMetadata={(e) => (e.currentTarget.currentTime = start)}
            onPlay={() => sync(true)}
            onPause={() => sync(false)}
            onSeeked={() => sync(!video.current?.paused)}
            onTimeUpdate={(e) => {
              const v = e.currentTarget;
              if (end && v.currentTime >= end) {
                v.pause();
                sync(false);
              }
              onTime(Math.max(0, v.currentTime - start));
            }}
          />
        ) : scene?.imageAssetId ? (
          <img
            src={mediaUrl(project.id, scene.imageAssetId)}
            alt="선택한 장면 콘티"
          />
        ) : (
          <div className="preview-empty">
            <span className="frame-corners" />
            <Icon name="image" size={42} />
            <h3>이야기가 보이는 자리</h3>
            <p>
              촬영 영상이나 콘티 이미지를 연결하세요.
              <br />첫 장면부터 천천히 채워도 괜찮아요.
            </p>
            <span className="tiny">YOUR NEXT SCENE STARTS HERE</span>
          </div>
        )}
        {captions.length > 0 && (
          <div
            className={`caption-overlay ${project.style.captionPosition}`}
            style={{
              fontFamily: project.style.fontFamily,
              color: project.style.captionColor,
              fontSize: `${project.style.fontSize / 19.2}cqw`,
              WebkitTextStroke: `${project.style.stroke / 19.2}cqw #151515`,
              paintOrder: "stroke fill",
            }}
          >
            {captions.map((c) => (
              <div key={c.id}>{c.text}</div>
            ))}
          </div>
        )}
      </div>
      {scene?.voiceAssetId && !highlight && (
        <div className="audio-preview">
          <Icon name="voice" size={17} />
          <span>내레이션</span>
          <audio
            ref={voice}
            controls
            src={nativeUrl(scene.voiceAssetId)}
            onTimeUpdate={(e) => {
              if (!sourceId) onTime(e.currentTarget.currentTime);
            }}
          />
        </div>
      )}
      {project.bgmAssetId && (
        <div className="audio-preview">
          <Icon name="voice" size={17} />
          <span>BGM</span>
          <audio ref={bgm} controls src={nativeUrl(project.bgmAssetId)} />
        </div>
      )}
    </>
  );
}
function MediaField({
  title,
  kind,
  value,
  project,
  onChange,
  onFile,
  busy,
}: {
  title: string;
  kind: Asset["kind"];
  value: string | null;
  project: Project;
  onChange: (v: string) => void;
  onFile: (f: File) => void;
  busy: boolean;
}) {
  return (
    <div className="media-field">
      <Field label={title}>
        <select value={value || ""} onChange={(e) => onChange(e.target.value)}>
          <option value="">연결 안 함</option>
          {project.assets
            .filter((a) => a.kind === kind)
            .map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
        </select>
      </Field>
      <PickFile label="파일 추가" kind={kind} disabled={busy} onFile={onFile} />
    </div>
  );
}
function StyleEditor({
  project,
  styles,
  onEdit,
  onSaveStyle,
  onBgm,
  onReference,
  busy,
}: {
  project: Project;
  styles: StyleRecord[];
  onEdit: (fn: (p: Project) => Project) => void;
  onSaveStyle: (name: string) => void;
  onBgm: (f: File) => void;
  onReference: (f: File) => void;
  busy: boolean;
}) {
  const [name, setName] = useState("");
  const s = project.style;
  const patch = (v: Partial<Project["style"]>) =>
    onEdit((p) => ({ ...p, style: { ...p.style, ...v } }));
  return (
    <>
      <Field label="저장한 스타일">
        <select
          value=""
          onChange={(e) => {
            const saved = styles.find((x) => x.id === e.target.value);
            if (saved) patch(saved.style);
          }}
        >
          <option value="">스타일을 선택하세요</option>
          {styles.map((x) => (
            <option value={x.id} key={x.id}>
              {x.name}
            </option>
          ))}
        </select>
      </Field>
      <div className="style-notes">
        {(
          [
            {
              key: "cutNotes",
              label: "컷·편집 리듬",
              placeholder: "예: 반응이 바뀌는 순간에 컷. 긴 설명은 짧게.",
            },
            {
              key: "compositionNotes",
              label: "화면 구도·촬영 스타일",
              placeholder:
                "예: 손과 도구가 보이는 근접 화면, 중요한 변화는 와이드.",
            },
            {
              key: "captionNotes",
              label: "자막 말투·사용 원칙",
              placeholder: "예: 실제 대사를 보존하고 반전 순간만 짧게 강조.",
            },
            {
              key: "referenceNotes",
              label: "참고 예시·기억할 스타일",
              placeholder:
                "좋았던 장면, 따라갈 분위기, 피할 표현을 적어 주세요.",
            },
          ] as const
        ).map((n) => (
          <Field key={n.key} label={n.label}>
            <textarea
              rows={3}
              value={s[n.key] || ""}
              placeholder={n.placeholder}
              onChange={(e) => patch({ [n.key]: e.target.value })}
            />
          </Field>
        ))}
        <div className="section-heading">
          <h3>스타일 참고 이미지</h3>
          <PickFile
            label="참고 이미지 추가"
            kind="image"
            onFile={onReference}
            disabled={busy}
          />
        </div>
        <div className="style-references">
          {(s.referenceImages || []).map((ref) => (
            <div key={ref.id}>
              <img src={ref.url} alt={ref.name} />
              <span title={ref.name}>{ref.name}</span>
              <Button
                icon="close"
                title={`${ref.name} 참고 제거`}
                onClick={() =>
                  patch({
                    referenceImages: (s.referenceImages || []).filter(
                      (r) => r.id !== ref.id,
                    ),
                  })
                }
              />
            </div>
          ))}
        </div>
        <p className="helper">
          생성 버튼을 누르면 선택한 참고 이미지가 AI에 전달됩니다. 저장한
          스타일을 다시 적용하거나 새 이름으로 저장해 재사용할 수 있어요.
        </p>
      </div>
      <div className="timing-grid">
        <Field label="자막 크기">
          <input
            type="number"
            min="10"
            max="150"
            value={s.fontSize}
            onChange={(e) => patch({ fontSize: Number(e.target.value) })}
          />
        </Field>
        <Field label="자막 색">
          <input
            type="color"
            value={s.captionColor}
            onChange={(e) => patch({ captionColor: e.target.value })}
          />
        </Field>
        <Field label="외곽선">
          <input
            type="number"
            min="0"
            max="12"
            value={s.stroke}
            onChange={(e) => patch({ stroke: Number(e.target.value) })}
          />
        </Field>
      </div>
      <Field label="글꼴">
        <input
          value={s.fontFamily}
          onChange={(e) => patch({ fontFamily: e.target.value })}
        />
      </Field>
      <Field label="자막 위치">
        <select
          value={s.captionPosition}
          onChange={(e) => patch({ captionPosition: e.target.value })}
        >
          <option value="bottom">아래</option>
          <option value="center">가운데</option>
          <option value="top">위</option>
        </select>
      </Field>
      {(["voiceVolume", "originalVolume", "bgmVolume"] as const).map((k, i) => (
        <Field
          key={k}
          label={`${["내레이션", "원본 소리", "BGM"][i]} · ${Math.round(s[k] * 100)}%`}
        >
          <input
            type="range"
            min="0"
            max="1"
            step="0.01"
            value={s[k]}
            onChange={(e) => patch({ [k]: Number(e.target.value) })}
          />
        </Field>
      ))}
      <MediaField
        title="배경 음악"
        kind="audio"
        value={project.bgmAssetId}
        project={project}
        busy={busy}
        onChange={(v) => onEdit((p) => ({ ...p, bgmAssetId: v || null }))}
        onFile={onBgm}
      />
      <TrackPicker
        project={project}
        assetId={project.bgmAssetId}
        value={project.bgmAudioStream || 0}
        onChange={(v) => onEdit((p) => ({ ...p, bgmAudioStream: v }))}
        label="BGM 소리 트랙"
      />
      <Field label="스타일 이름">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="예: 나의 기본 자막"
        />
      </Field>
      <Button
        icon="save"
        disabled={busy || !name.trim()}
        onClick={() => onSaveStyle(name.trim())}
      >
        이 스타일 저장
      </Button>
    </>
  );
}
function SettingsPanel({
  initial,
  capabilities,
  busy,
  onSave,
  onClose,
}: {
  initial: Settings;
  capabilities: Record<string, any>;
  busy: boolean;
  onSave: (s: Settings & { apiKey?: string }) => void;
  onClose: () => void;
}) {
  const [settings, setSettings] = useState(initial),
    [key, setKey] = useState("");
  const ai = capabilities.ai || capabilities;
  return (
    <Modal title="작업실 설정" onClose={onClose}>
      <p className="modal-intro">사용할 AI 연결을 직접 선택하세요.</p>
      <div className="provider-grid">
        {(["codex", "api"] as const).map((p) => (
          <button
            key={p}
            className={settings.provider === p ? "active" : ""}
            onClick={() => setSettings((s) => ({ ...s, provider: p }))}
          >
            <Icon name={p === "codex" ? "spark" : "settings"} />
            <strong>{p === "codex" ? "Codex 로그인" : "API 연결"}</strong>
            <small>
              {p === "codex"
                ? "이 PC의 정상 로그인 사용"
                : "직접 입력한 API 키 사용"}
            </small>
          </button>
        ))}
      </div>
      <div className="support-status">
        <span className={`status-dot ${ai.available ? "edited" : "planned"}`}>
          {ai.available ? "현재 연결 사용 가능" : "현재 연결 확인 필요"}
        </span>
        <p>{ai.message || "설정을 저장한 뒤 연결 상태를 확인하세요."}</p>
        <div>
          {Object.entries(ai.capabilities || {}).map(([k, v]) => (
            <span key={k}>
              {(
                {
                  planning: "촬영 계획",
                  image: "이미지 생성",
                  highlights: "하이라이트",
                } as Record<string, string>
              )[k] || k}
              : {v ? "지원" : "지원 안 함"}
            </span>
          ))}
        </div>
      </div>
      {settings.provider === "codex" ? (
        <Field label="Codex 실행 경로 (선택)">
          <input
            value={settings.codexPath || ""}
            onChange={(e) =>
              setSettings((s) => ({ ...s, codexPath: e.target.value }))
            }
            placeholder="자동 감지"
          />
        </Field>
      ) : (
        <Field
          label="API 키"
          hint={
            initial.apiConfigured
              ? "현재 실행에 키가 설정되어 있습니다. 앱을 닫으면 지워집니다."
              : "키는 현재 실행 중에만 보관합니다. 앱을 닫으면 지워집니다."
          }
        >
          <input
            type="password"
            autoComplete="off"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder={
              initial.apiConfigured ? "새 키를 입력하려면 클릭" : "API 키 입력"
            }
          />
        </Field>
      )}
      <Field
        label="모델 (선택)"
        hint="비워 두면 연결의 기본 모델을 사용합니다."
      >
        <input
          value={settings.model || ""}
          onChange={(e) =>
            setSettings((s) => ({ ...s, model: e.target.value }))
          }
          placeholder="기본 모델"
        />
      </Field>
      <p className="helper">
        선택한 연결에서 실패하면 오류를 표시합니다. 다른 연결로 자동 전환하지
        않습니다. API 호출은 선택한 제공자의 요금이 발생할 수 있습니다.
      </p>
      <div className="modal-actions">
        <Button onClick={onClose}>닫기</Button>
        <Button
          primary
          disabled={busy}
          onClick={() =>
            onSave({ ...settings, ...(key ? { apiKey: key } : {}) })
          }
        >
          설정 저장
        </Button>
      </div>
    </Modal>
  );
}
function YouTubePanel({
  initial,
  busy,
  onClose,
  onJob,
  run,
}: {
  initial?: YouTube;
  busy: boolean;
  onClose: () => void;
  onJob: (j: Job) => void;
  run: (fn: () => Promise<void>) => Promise<void>;
}) {
  const [status, setStatus] = useState(initial),
    [inventory, setInventory] = useState<any>(null),
    [path, setPath] = useState("");
  useEffect(() => {
    setStatus(initial);
  }, [initial]);
  useEffect(() => {
    let live = true;
    api<YouTube>("/api/youtube")
      .then((r) => {
        if (live) setStatus(r);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  return (
    <Modal title="YouTube 채널" wide onClose={onClose}>
      <div className="channel-status">
        <span className="youtube-mark">
          <Icon name="youtube" size={30} />
        </span>
        <div>
          <span className="tiny">
            {status?.connected ? "연결된 채널" : "채널 연결"}
          </span>
          <h3>{status?.channel?.title || "YouTube 연결을 확인하세요."}</h3>
          {status?.channel?.id && <small>{status.channel.id}</small>}
          <p>{status?.message}</p>
        </div>
      </div>
      {status?.connected ? (
        <>
          <div className="channel-actions">
            <Button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  setInventory(await api("/api/youtube/inventory"));
                })
              }
            >
              영상·통계 새로고침
            </Button>
            <Button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  setStatus(await api("/api/youtube/disconnect", "POST", {}));
                  setInventory(null);
                })
              }
            >
              이 작업실 연결 해제
            </Button>
          </div>
          {inventory ? (
            <>
              <p className="helper">
                최근 조회:{" "}
                {new Date(inventory.fetchedAt).toLocaleString("ko-KR")}
              </p>
              <div className="inventory-list">
                {inventory.videos.map((v: any) => (
                  <a
                    key={v.id}
                    className="inventory-video"
                    href={`https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {v.thumbnail && <img src={v.thumbnail} alt="" />}
                    <div>
                      <strong>{v.title}</strong>
                      <small>
                        {v.privacyStatus} ·{" "}
                        {new Date(v.publishedAt).toLocaleDateString("ko-KR")}
                      </small>
                      <div className="video-stats">
                        <span>
                          조회{" "}
                          {v.viewCount == null
                            ? "—"
                            : Number(v.viewCount).toLocaleString()}
                        </span>
                        <span>
                          좋아요{" "}
                          {v.likeCount == null
                            ? "—"
                            : Number(v.likeCount).toLocaleString()}
                        </span>
                        <span>
                          댓글{" "}
                          {v.commentCount == null
                            ? "—"
                            : Number(v.commentCount).toLocaleString()}
                        </span>
                      </div>
                    </div>
                    <span>↗</span>
                  </a>
                ))}
              </div>
              {!inventory.videos.length && (
                <p className="empty-note">조회된 영상이 없습니다.</p>
              )}
            </>
          ) : (
            <div className="recent-empty">
              <Icon name="youtube" />
              <p>새로고침하면 실제 채널 영상과 통계를 조회합니다.</p>
            </div>
          )}
        </>
      ) : (
        <>
          <p className="modal-intro">
            OAuth 클라이언트 파일을 선택한 경로로 연결합니다. 버튼을 누르면
            브라우저에서 Google 승인이 진행됩니다.
          </p>
          <Field label="OAuth 클라이언트 파일 경로">
            <input
              value={path}
              onChange={(e) => setPath(e.target.value)}
              placeholder="C:\…\client_secret.json"
            />
          </Field>
          <Button
            primary
            disabled={busy || !path.trim()}
            onClick={() =>
              run(async () => {
                const r = await api<Job | { job: Job }>(
                  "/api/youtube/connect",
                  "POST",
                  { clientPath: path.trim() },
                );
                onJob("job" in r ? r.job : r);
              })
            }
          >
            Google에서 연결 승인
          </Button>
          <p className="helper">Codex 로그인과 YouTube 연결은 별개입니다.</p>
        </>
      )}
    </Modal>
  );
}
function ExportPanel({
  project,
  youtube,
  busy,
  onClose,
  onRender,
  onPrepare,
  onUpload,
  jobs,
  onCancel,
}: {
  jobs: Job[];
  onCancel: (id: string) => void;
  project: Project;
  youtube?: YouTube;
  busy: boolean;
  onClose: () => void;
  onRender: () => void;
  onPrepare: (id: string, m: Metadata) => Promise<Preparation>;
  onUpload: (id: string, m: Metadata, token: string) => void;
}) {
  const [exportId, setExportId] = useState(project.exports.at(-1)?.id || ""),
    [title, setTitle] = useState(project.title),
    [description, setDescription] = useState(""),
    [privacy, setPrivacy] = useState("private"),
    [kids, setKids] = useState(""),
    [synthetic, setSynthetic] = useState(""),
    [preparation, setPreparation] = useState<Preparation | null>(null),
    [error, setError] = useState(""),
    [preparing, setPreparing] = useState(false),
    [submitted, setSubmitted] = useState(false);
  const reset = () => {
    setPreparation(null);
    setSubmitted(false);
  };
  useEffect(() => {
    setExportId(project.exports.at(-1)?.id || "");
  }, [project.exports.length]);
  return (
    <Modal title="영상 만들기 · 내보내기" wide onClose={onClose}>
      <div className="export-overview">
        <div>
          <span className="tiny">FINAL CUT</span>
          <h3>{project.title}</h3>
          <p>
            {project.scenes.filter((s) => s.included).length}개 장면 ·{" "}
            {seconds(
              project.scenes
                .filter((s) => s.included)
                .reduce((n, s) => n + s.duration, 0),
            )}
          </p>
        </div>
        <Button
          primary
          icon="film"
          disabled={busy || !project.scenes.some((s) => s.included)}
          onClick={onRender}
        >
          새 MP4 만들기
        </Button>
      </div>
      <p className="helper">
        저장한 장면, 자막, 소리를 조합해 새 영상 파일을 만듭니다.
      </p>
      <div className="modal-jobs">
        {jobs.map((j) => (
          <div key={j.id} className={`job-card ${j.status}`}>
            <div className="job-top">
              <strong>{jobNames[j.kind] || "작업"}</strong>
              <span>
                {j.status === "succeeded"
                  ? "완료"
                  : j.status === "failed"
                    ? "실패"
                    : j.status === "cancelled"
                      ? "취소됨"
                      : `${Math.round(j.progress * 100)}%`}
              </span>
              {["running", "queued"].includes(j.status) && (
                <Button onClick={() => onCancel(j.id)}>취소</Button>
              )}
            </div>
            <p>{j.error || j.message}</p>
            {typeof j.result?.url === "string" && (
              <a
                className="job-result-link"
                href={j.result.url}
                target="_blank"
                rel="noreferrer"
              >
                YouTube 영상 열기 ↗
              </a>
            )}
            <progress value={j.progress} max="1" />
          </div>
        ))}
      </div>
      {project.exports.length ? (
        <>
          <Field label="완성 영상">
            <select
              value={exportId}
              onChange={(e) => {
                setExportId(e.target.value);
                reset();
              }}
            >
              {project.exports.map((x, i) => (
                <option key={x.id} value={x.id}>
                  {x.name || `완성 영상 ${i + 1}`}{" "}
                  {x.createdAt
                    ? `· ${new Date(x.createdAt).toLocaleString("ko-KR")}`
                    : ""}
                </option>
              ))}
            </select>
          </Field>
          {exportId && (
            <>
              <video
                className="export-player"
                src={exportUrl(project.id, exportId)}
                controls
              />
              <a
                className="btn download-link"
                href={exportUrl(project.id, exportId, true)}
                download
              >
                <Icon name="upload" size={18} />
                MP4 다운로드
              </a>
            </>
          )}
          <details className="advanced upload-details">
            <summary>YouTube에 업로드</summary>
            <p className="helper">
              연결 채널: {youtube?.channel?.title || "연결 확인 필요"} · 최종
              확인 후 업로드됩니다.
            </p>
            <Field label="영상 제목">
              <input
                value={title}
                onChange={(e) => {
                  setTitle(e.target.value);
                  reset();
                }}
                maxLength={100}
              />
            </Field>
            <Field label="설명">
              <textarea
                rows={4}
                value={description}
                onChange={(e) => {
                  setDescription(e.target.value);
                  reset();
                }}
              />
            </Field>
            <Field label="공개 범위">
              <select
                value={privacy}
                onChange={(e) => {
                  setPrivacy(e.target.value);
                  reset();
                }}
              >
                <option value="private">비공개</option>
                <option value="unlisted">일부 공개</option>
                <option value="public">공개</option>
              </select>
            </Field>
            <Field label="아동용 콘텐츠인가요?">
              <select
                value={kids}
                onChange={(e) => {
                  setKids(e.target.value);
                  reset();
                }}
              >
                <option value="">직접 선택하세요</option>
                <option value="no">아니요, 아동용이 아닙니다</option>
                <option value="yes">예, 아동용입니다</option>
              </select>
            </Field>
            <Field label="사실적으로 보이는 합성·변경 콘텐츠를 포함하나요?">
              <select
                value={synthetic}
                onChange={(e) => {
                  setSynthetic(e.target.value);
                  reset();
                }}
              >
                <option value="">직접 선택하세요</option>
                <option value="no">아니요</option>
                <option value="yes">예</option>
              </select>
            </Field>
            {error && (
              <p className="inline-error" role="alert">
                {error}
              </p>
            )}
            {!preparation ? (
              <Button
                icon="check"
                disabled={busy || preparing || !exportId}
                onClick={async () => {
                  setPreparing(true);
                  setError("");
                  try {
                    const m = prepareMetadata(
                      title,
                      description,
                      privacy,
                      kids,
                      synthetic,
                    );
                    setPreparation(await onPrepare(exportId, m));
                  } catch (e) {
                    setError(e instanceof Error ? e.message : String(e));
                  } finally {
                    setPreparing(false);
                  }
                }}
              >
                {preparing ? "업로드 정보 확인 중…" : "업로드 전 확인"}
              </Button>
            ) : (
              <div className="upload-confirm">
                <span className="tiny">마지막 확인</span>
                <h3>{preparation.channel.title} 채널에 업로드합니다.</h3>
                <dl>
                  <dt>제목</dt>
                  <dd>{preparation.metadata.title}</dd>
                  <dt>공개 범위</dt>
                  <dd>
                    {{
                      private: "비공개",
                      unlisted: "일부 공개",
                      public: "공개",
                    }[preparation.metadata.privacyStatus] ||
                      preparation.metadata.privacyStatus}
                  </dd>
                  <dt>아동용</dt>
                  <dd>{preparation.metadata.madeForKids ? "예" : "아니요"}</dd>
                  <dt>합성 콘텐츠</dt>
                  <dd>
                    {preparation.metadata.containsSyntheticMedia
                      ? "포함"
                      : "포함하지 않음"}
                  </dd>
                  <dt>설명</dt>
                  <dd>{preparation.metadata.description || "설명 없음"}</dd>
                </dl>
                <Button
                  primary
                  icon="upload"
                  disabled={busy || submitted}
                  onClick={() => {
                    setSubmitted(true);
                    onUpload(
                      exportId,
                      preparation.metadata,
                      preparation.confirmationToken,
                    );
                  }}
                >
                  {submitted ? "업로드 요청됨" : "확인했고, 실제 업로드"}
                </Button>
                <Button disabled={submitted} onClick={reset}>
                  정보 수정
                </Button>
              </div>
            )}
          </details>
        </>
      ) : (
        <div className="recent-empty">
          <Icon name="film" />
          <p>
            아직 완성 영상이 없습니다. MP4를 만들면 재생하고 다운로드할 수
            있어요.
          </p>
        </div>
      )}
    </Modal>
  );
}

function TrackPicker({
  project,
  assetId,
  value,
  onChange,
  label,
}: {
  project: Project;
  assetId: string | null;
  value: number;
  onChange: (value: number) => void;
  label: string;
}) {
  const streams = project.assets.find((a) => a.id === assetId)?.audioStreams;
  if (!Array.isArray(streams) || streams.length < 2) return null;
  return (
    <Field
      label={label}
      hint="내보내기·받아쓰기에 적용합니다. 브라우저 미리보기는 기본 오디오 트랙을 재생합니다."
    >
      <select value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {streams.map((s, i) => (
          <option key={i} value={i}>
            트랙 {i + 1}
            {s.title || s.tags?.title
              ? ` · ${s.title || s.tags?.title}`
              : s.language || s.tags?.language
                ? ` · ${s.language || s.tags?.language}`
                : ""}
            {s.channels ? ` · ${s.channels}채널` : ""}
          </option>
        ))}
      </select>
    </Field>
  );
}
