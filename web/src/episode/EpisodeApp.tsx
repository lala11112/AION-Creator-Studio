import "./theme.css";
import "../stage/stage.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { mountCut, type Cut } from "../stage/cut";
import { startKit } from "../stage/kit";
import Lobby from "../stage/Lobby";
import type { LobbyApi, LobbyState } from "../stage/lobbyScene";
import WorkStage, { type Scene } from "../stage/WorkStage";
import type { Bootstrap } from "../types";
import AdvancedSettings, { type EpisodeSettings } from "./AdvancedSettings";
import { NO_AI, type AiId } from "./aiRules";
import EpisodeShelf from "./EpisodeShelf";
import { STEPS, canEnter, episodeOf, firstOpenStep, litStep, stepLabel } from "./episodeSteps";
import type { EpisodeProject, Series, SeriesOverview, SeriesState, Step, TvPhase } from "./episodeTypes";
import GamePathForm from "./GamePathForm";
import { HOME_COPY, lobbyAction, lobbyPrimary, tvView, type LobbyAction } from "./homeRules";
import ManualSheet from "./ManualSheet";
import SeriesSection from "./SeriesSection";
import SeriesSettings from "./SeriesSettings";
import { setupNote, type SetupState } from "./setupRules";
import SetupSheet from "./SetupSheet";
import { activeSeries, aiAsked, episodesOf, isGameSeries, seriesOf, settingsFor } from "./seriesRules";
import { SeriesAiDialog } from "./SeriesAiAsk";
import SetupWizard from "./SetupWizard";
import { seriesSlots } from "./slotRules";
import StepView from "./StepView";
import Confetti, { celebrate } from "./ui/Confetti";
import Dialog from "./ui/Dialog";
import { Mini } from "./ui/StepHero";
import { useHome } from "./useHome";
import { useUnityMake } from "./useUnityMake";

startKit();

export type EpisodeContext = {
  project: EpisodeProject | null;
  settings: EpisodeSettings;
  setProject: (p: EpisodeProject) => void;
  /** Reload the open project; with an id, only while that project is still the open one. */
  reload: (id?: string) => Promise<EpisodeProject | null>;
  createProject: () => Promise<void>;
  /** Reopen an earlier episode and remember it as the one to continue. */
  openProject: (id: string) => Promise<void>;
  /** Move to a step; pass the project an action just returned, since React state updates later. */
  go: (step: Step, latest?: EpisodeProject | null) => void;
  /** Open advanced settings; `then` runs when the dialog closes (e.g. to re-read a quote after a key was saved). */
  openSettings: (then?: () => void) => void;
  /** Hand settings a screen just saved (PUT /api/settings) back to the app, so every screen reads them. */
  saveSettings: (settings: EpisodeSettings) => void;
  /** A step with unsaved edits asks before the user leaves it; the guard resolves true to go on. */
  setLeaveGuard: (guard: (() => Promise<boolean>) | null) => void;
  /** Every series and the one in use. */
  series: SeriesState;
  /** The open episode's series, or the series in use when no episode is open. */
  currentSeries: Series | null;
  /** Use another series; an open episode of a different series is put away (it stays in its own list). */
  /** Resolves to whether the series is now the one in use. */
  switchSeries: (id: string) => Promise<boolean>;
  /** Open a series' own settings. */
  editSeries: (series: Series) => void;
  /** Changes whenever a series may have changed, so screens read /api/series again. */
  seriesVersion: number;
  /** Detail folds start open (advanced settings › 세부 조정 항상 펼치기). */
  expert: boolean;
  /** What 별바람 says in the lobby right after something good happened (a new series, a connected game). */
  flash: string | null;
  /** [이대로 만들기] arms it and the production screen takes it once: only that press starts the build by itself. */
  autoBuild: { arm: () => void; take: () => boolean };
};

const NO_SERIES: SeriesState = { activeId: null, defaultId: null, items: [] };
const IDLE: TvPhase = { kind: "idle" };
/** The colour of each step: its headline marks and its sparkles. */
const TONE: Record<Step, string> = { series: "sun", topic: "teal", outline: "mint", recipe: "pink", script: "mint", lines: "mint", prep: "mint", board: "sky", voice: "violet", final: "sun" };
/** The screens opened from the outline, named after it on the paper. */
const UNDER: Partial<Record<Step, string>> = { recipe: "분위기", script: "대본", lines: "대사", prep: "재료" };
/** The one line along the bottom of each work screen. */
const TIPS: Record<Scene, string> = {
  wizard: "시리즈는 로비 위쪽의 시리즈 이름을 누르면 언제든 바꿀 수 있어요.",
  topic: "한 줄만 쓰면 나머지는 AI와 별바람이 도와줘요.",
  outline: "줄거리가 마음에 안 들면 몇 번이든 다시 받을 수 있어요.",
  recipe: "어떤 분위기든 좋아요. 마음 가는 대로 골라 봐요.",
  script: "대본은 한 장면씩 편하게 고칠 수 있어요.",
  lines: "대사는 한 줄씩 넘기면서 볼 수 있어요.",
  prep: "지금 기본 도형으로 가도, 나중에 시리즈 설정에서 3D 모델을 만들어 넣을 수 있어요.",
  board: "AI가 게임을 만드는 과정이 그대로 영상 소재가 돼요.",
  voice: "녹음이 부담스러우면 TTS 목소리로 채워도 돼요.",
  final: "한 편씩 쌓인 영상이 그대로 개발 포트폴리오가 돼요.",
};
const BOARD_TIP_PLAIN = "찍은 파일은 자료 폴더에 넣기만 하면 돼요.";

/** What is on screen: the questions that make a series, a step of an episode, or (step "series") the lobby. */
type Seen = { wizard: "" | "plain" | "python"; step: Step };
const sideOf = (v: Seen) => (v.wizard || v.step !== "series" ? "work" : "lobby");

export default function EpisodeApp() {
  const [boot, setBoot] = useState<Bootstrap | null>(null);
  const [project, setProject] = useState<EpisodeProject | null>(null);
  const [step, setStep] = useState<Step>("series");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [seriesState, setSeriesState] = useState<SeriesState>(NO_SERIES);
  const [seriesVersion, setSeriesVersion] = useState(0);
  const [editing, setEditing] = useState<Series | null>(null);
  // A series made from the lobby (a connected or new Unity game) is asked once what the AI may do in it.
  const [aiAsk, setAiAsk] = useState<Series | null>(null);
  /** The series wizard, if open: a plain series, or a simple Python game series. */
  const [wizard, setWizard] = useState<"" | "plain" | "python">("");
  const [flash, setFlash] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [manual, setManual] = useState(false);
  /** The lobby's strong button is at work. */
  const [working, setWorking] = useState(false);
  /** "지난 편", opened from the lobby. */
  const [past, setPast] = useState(false);
  /** 준비물: what the PC still lacks (the lobby says so), and the screen that sets it up. */
  const [setupState, setSetupState] = useState<SetupState | null>(null);
  const [setupOpen, setSetupOpen] = useState(false);

  const open = useCallback(async (id: string) => {
    const loaded = await api<EpisodeProject>(`/api/projects/${encodeURIComponent(id)}`);
    setProject(loaded);
    return loaded;
  }, []);

  const keep = (overview: SeriesState) => {
    setSeriesState({ activeId: overview.activeId, defaultId: overview.defaultId, items: overview.items });
    setSeriesVersion((v) => v + 1);
  };
  /** The series in use follows the episode being worked on, so new episodes land in the same series. */
  const follow = useCallback(async (state: SeriesState, loaded: EpisodeProject) => {
    const own = seriesOf(state, loaded.seriesId);
    if (own && own.id !== activeSeries(state)?.id)
      keep(await api<SeriesOverview>(`/api/series/${encodeURIComponent(own.id)}/activate`, "POST", {}));
  }, []);

  // The lobby comes first and alone (GET /api/home). Home is read again when a series changed and on every return to
  // the lobby, and each answer carries the series as the engine has them now.
  const onHome = !wizard && step === "series";
  const { h, error: homeError } = useHome(`${seriesVersion}:${onHome}`, (next) => {
    keep(next.series);
    // The connected game's series is the one in use: an episode of another series is put away.
    if (project && seriesOf(next.series, project.seriesId)?.id !== next.series.activeId) setProject(null);
    const made = activeSeries(next.series);
    if (made && !aiAsked(made)) setAiAsk(made);
    const name = made?.name;
    setFlash(name ? `«${name}» 게임이 연결됐어요! 이제 첫 편을 만들어 볼까요?` : null);
    setStep("series");
  });
  // "새 유니티 프로젝트": the Unity CLI on this PC makes it, and the lobby's form asks for it.
  const unity = useUnityMake();
  const snapshot = h?.home.series ?? null;
  const [synced, setSynced] = useState<SeriesState | null>(null);
  if (snapshot && snapshot !== synced) {
    setSynced(snapshot);
    setSeriesState(snapshot);
  }

  // Settings and the AI's status take seconds (GET /api/bootstrap), so they arrive behind the lobby.
  // What needs them waits in `ready`; no button is locked meanwhile.
  const bootNow = useRef<Bootstrap | null>(null);
  const booting = useRef<Promise<Bootstrap> | null>(null);
  const keepBoot = (b: Bootstrap) => {
    bootNow.current = b;
    setBoot(b);
  };
  const ready = async () => bootNow.current ?? (await booting.current!);
  const saveSettings = (settings: EpisodeSettings) => {
    if (bootNow.current) keepBoot({ ...bootNow.current, settings });
  };
  useEffect(() => {
    const loading = api<Bootstrap>("/api/bootstrap");
    booting.current = loading;
    loading.then(keepBoot).catch((e) => setError((e as Error).message));
  }, []);
  // 준비물. With no AI chosen yet the engine makes the first connected one the main AI and says so in `adopted`:
  // the settings every screen reads follow.
  const onSetup = (next: SetupState) => {
    setSetupState(next);
    const adopted = next.adopted;
    if (adopted)
      void ready().then((b) => {
        const settings = b.settings as EpisodeSettings;
        saveSettings({ ...settings, ai: { ...(settings.ai ?? NO_AI), main: adopted as AiId }, aiLegacy: false });
      }, () => undefined);
  };
  // The questions go out one after another, so an older answer never lands on top of a newer one.
  const setupAsks = useRef<Promise<unknown>>(Promise.resolve());
  const askSetup = (ask: () => Promise<SetupState>) => {
    setupAsks.current = setupAsks.current.then(() => ask().then(onSetup)).catch(() => undefined);
  };
  // One quiet look when the app starts: only the AIs in use are asked for their login (no AI is called).
  useEffect(() => {
    askSetup(() => api<SetupState>("/api/setup/check", "POST", { scope: "used" }));
  }, []);
  // Read again (no process is started) when the settings or 준비물 close and when the series change: an AI may have
  // been connected there, and a Unity series needs more than the others. The first time is the quiet look's.
  const setupRead = useRef(false);
  useEffect(() => {
    if (!setupRead.current) {
      setupRead.current = true;
      return;
    }
    if (settingsOpen || setupOpen) return;
    askSetup(() => api<SetupState>("/api/setup"));
  }, [settingsOpen, setupOpen, seriesVersion]);

  const leaveGuard = useRef<(() => Promise<boolean>) | null>(null);
  const armed = useRef(false);
  const afterSettings = useRef<(() => void) | null>(null);
  const closeSettings = () => {
    setSettingsOpen(false);
    afterSettings.current?.();
    afterSettings.current = null;
  };
  const current = useRef<string | null>(null);
  useEffect(() => {
    current.current = project?.id ?? null;
  }, [project]);
  // A job that finishes after the user switched episodes must not pull the old episode back.
  const reload = useCallback(async (id?: string) => {
    const target = id ?? current.current;
    return target && target === current.current ? open(target) : null;
  }, [open]);
  const enter = (next: Step) => {
    if (next !== "series") setFlash(null);
    setStep(next);
  };

  async function createProject() {
    const series = activeSeries(seriesState);
    if (!series) return setWizard("plain");
    const { provider } = (await ready()).settings;
    const made = await api<EpisodeProject>("/api/projects", "POST", { title: "새 편", mode: "script", seriesId: series.id });
    saveSettings(await api<EpisodeSettings>("/api/settings", "PUT", { provider, lastProjectId: made.id }));
    setProject(made);
    enter("topic");
  }

  async function openProject(id: string) {
    const { provider } = (await ready()).settings;
    const loaded = await open(id);
    saveSettings(await api<EpisodeSettings>("/api/settings", "PUT", { provider, lastProjectId: id }));
    await follow(seriesState, loaded);
    enter(firstOpenStep(loaded));
  }

  async function switchSeries(id: string) {
    const ok = leaveGuard.current ? await leaveGuard.current() : true;
    if (!ok) return false;
    try {
      keep(await api<SeriesOverview>(`/api/series/${encodeURIComponent(id)}/activate`, "POST", {}));
      if (project && seriesOf(seriesState, project.seriesId)?.id !== id) setProject(null);
      setFlash(null);
      setError("");
      setStep("series");
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    }
  }

  // ---- what is on screen ----
  // `wizard` and `step` say where the user is going; `seen` is what is drawn. Between the lobby and the work screen the
  // "딸깍!" cut passes first, and the screen is swapped while it covers the window.
  const [seen, setSeen] = useState<Seen>({ wizard: "", step: "series" });
  const fitEl = useRef<HTMLDivElement>(null);
  const clackEl = useRef<HTMLDivElement>(null);
  const cut = useRef<Cut | null>(null);
  const getCut = useCallback(() => cut.current, []);
  useEffect(() => {
    const made = mountCut(clackEl.current!, fitEl.current!);
    cut.current = made;
    return () => {
      cut.current = null;
      made.destroy();
    };
  }, []);
  const want = useRef<Seen>(seen);
  want.current = { wizard, step };
  const have = useRef<Seen>(seen);
  const slate = useRef("");
  const moving = useRef(false);
  const settle = useCallback(() => {
    if (moving.current) return;
    const to = want.current, from = have.current;
    if (to.wizard === from.wizard && to.step === from.step) return;
    const show = () => {
      have.current = want.current;
      setSeen(want.current);
    };
    const made = cut.current;
    if (sideOf(to) === sideOf(from) || !made) return show();
    if (made.busy) return void window.setTimeout(settle, 200);
    moving.current = true;
    const done = () => {
      moving.current = false;
      settle();
    };
    // A new episode opens with the long "딸깍!"; going back, reopening and the series questions take the short one.
    if (sideOf(to) === "work" && to.step === "topic") made.long({ at: "work", title: slate.current, mid: show, done });
    else made.quick(show, done);
  }, []);
  useEffect(settle, [wizard, step, settle]);

  // Until bootstrap arrives only the lobby is up, and it reads no settings.
  const settings = (boot?.settings ?? {}) as EpisodeSettings;
  const currentSeries = project ? seriesOf(seriesState, project.seriesId) : activeSeries(seriesState);
  const gameMode = isGameSeries(currentSeries);
  slate.current = currentSeries?.name ?? "나의 게임 개발 기록";
  const go = (s: Step, latest?: EpisodeProject | null) => {
    if (!canEnter(s, latest === undefined ? project : latest)) return;
    const guard = leaveGuard.current;
    if (!guard || s === step) return enter(s);
    void guard().then((ok) => ok && enter(s));
  };
  const openSettings = (then?: () => void) =>
    void ready().then(() => {
      afterSettings.current = then ?? null;
      setSettingsOpen(true);
    }, () => undefined);
  const context: EpisodeContext = {
    project, settings: settingsFor(settings, currentSeries), setProject, reload, createProject, openProject, go, openSettings, saveSettings,
    setLeaveGuard: (guard) => {
      leaveGuard.current = guard;
    },
    series: seriesState, currentSeries, switchSeries, seriesVersion, editSeries: setEditing,
    expert: !!settings.expertMode, flash,
    autoBuild: {
      arm: () => {
        armed.current = true;
      },
      take: () => {
        const was = armed.current;
        armed.current = false;
        return was;
      },
    },
  };
  // Everything about series is done from the settings dialog. Each choice closes it; one that takes the stage
  // away from a step asks about unsaved edits first.
  const leaving = (work: () => void) => {
    closeSettings();
    void (leaveGuard.current ? leaveGuard.current() : Promise.resolve(true)).then((ok) => ok && work());
  };
  // A game is connected from the lobby, where the answer shows: the monitor, or why it failed.
  const connectGame = () => leaving(() => {
    setWizard("");
    enter("series");
    void h?.connect();
  });
  // The old screens are a full page load: unsaved edits get the same question first.
  const openLegacy = () => {
    closeSettings();
    void (leaveGuard.current ? leaveGuard.current() : Promise.resolve(true)).then((ok) => {
      if (ok) window.location.href = "?legacy=1";
    });
  };
  const hasSeries = seriesState.items.length > 0;
  const toLobby = () => {
    if (wizard) return setWizard("");
    go("series");
  };

  // ---- the lobby: what its strong button does and what the monitor shows ----
  // Right after another series was chosen the answer of GET /api/home is still about the one before: the button waits.
  const inUse = activeSeries(seriesState);
  const home = h && activeSeries(h.home.series)?.id === inUse?.id ? h.home : null;
  const own = home && inUse ? episodesOf(home.projects, home.series, inUse.id) : [];
  const action: LobbyAction = home ? lobbyAction(home.series, home.projects) : inUse ? { kind: "new" } : { kind: "connect" };
  const game = home?.game ?? null;
  const shooting = h?.phase.kind === "shooting";
  const tv = tvView(action, game, h?.phase ?? IDLE);
  async function run(work: () => Promise<void>) {
    setWorking(true);
    setError("");
    try {
      await work();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setWorking(false);
    }
  }
  // The save files after the title: the series as the app has them now, with the episodes home last read.
  const projects = h?.home.projects;
  const slots = useMemo(() => (projects ? seriesSlots(seriesState, projects) : []), [seriesState, projects]);
  const lobbyState: LobbyState = {
    ready: !!h,
    error: error || homeError || h?.connectError || "",
    note: game && !game.folderOk ? { text: HOME_COPY.folder, button: "설정 열기" } : (() => {
      const missing = setupNote(setupState);
      return missing && { ...missing, setup: true };
    })(),
    primary: { kind: action.kind === "connect" || action.kind === "resume" ? action.kind : "new", ...lobbyPrimary(action, inUse?.name ?? null, own.length) },
    busy: working || (!!h && !home),
    series: inUse?.name ?? null,
    slots,
    warn: !!h?.warnings.length,
    flash,
    game: game && {
      clip: game.clip?.url ?? null, fresh: !!h?.fresh, text: tv.text, shooting, shoot: shooting ? null : tv.button,
      again: !!game.clip && game.kind !== "python" && game.folderOk && !shooting, play: tv.play,
    },
    unity: { available: unity.available, picker: !!window.aionDesktop?.chooseFolder, job: unity.job },
  };
  const lobbyApi: LobbyApi = {
    primary: () => void run(async () => {
      if (action.kind === "connect") await h?.connect();
      else if (action.kind === "new") await createProject();
      else await openProject(action.id);
    }),
    // Choosing the series already in use changes nothing, and its studio opens just the same.
    pick: async (id) => {
      if (inUse?.id !== id) return switchSeries(id);
      setError("");
      return true;
    },
    connect: () => void h?.connect(),
    plain: () => setWizard("plain"),
    simple: () => setWizard("python"),
    past: () => setPast(true),
    settings: () => openSettings(),
    setup: () => setSetupOpen(true),
    book: () => setManual(true),
    play: async () => {
      await h?.play();
    },
    shoot: (next) => void h?.shoot(next),
    unityOptions: unity.options,
    // The engine has connected the new game already; connecting its folder once more reads home and opens its studio.
    unityCreate: async (ask) => {
      const path = await unity.create(ask);
      await h?.connect(path);
    },
    unityStop: unity.stop,
    unityFolder: async () => (await window.aionDesktop?.chooseFolder?.("프로젝트를 만들 폴더 선택")) ?? null,
  };
  function another() {
    const title = action.kind === "resume" ? action.title : "";
    if (title && !window.confirm(`새 편을 만들어요. 지금 편 «${title}»은 '지난 편'에서 언제든 다시 열 수 있어요.`)) return;
    setPast(false);
    void run(createProject);
  }

  // ---- the work screen: the paper holds the step, the stage around it says which one ----
  const inLobby = sideOf(seen) === "lobby";
  const scene: Scene = seen.wizard ? "wizard" : seen.step === "series" ? "topic" : seen.step;
  const lit = litStep(seen.step);
  const frames = seen.wizard ? null : STEPS.filter((s) => s.id !== "series").map((s) => ({ id: s.id, label: stepLabel(s, gameMode), enabled: canEnter(s.id, project) }));
  const at = frames?.findIndex((f) => f.id === lit) ?? -1;
  const under = UNDER[seen.step];
  const kicker = frames ? `${at + 1} ${frames[at]?.label ?? ""}${under ? ` · ${under}` : ""}` : "새 시리즈";
  const topic = episodeOf(project).topic;
  const title = seen.wizard ? (seen.wizard === "python" ? "간단한 게임 시리즈 만들기" : "새 시리즈 만들기")
    : [currentSeries?.name, topic?.title ?? project?.title].filter(Boolean).join(" · ");
  const rec = seen.wizard || !gameMode ? null : seen.step === "voice" || seen.step === "final" ? "촬영 끝" : "자동 촬영 대기";
  return (
    <div className="ep-app" data-tone={seen.wizard ? "sun" : TONE[seen.step]}>
      <div className="fit" ref={fitEl}>
        {inLobby ? <Lobby state={lobbyState} api={lobbyApi} cut={getCut} /> : (
          <WorkStage scene={scene} at={lit} frames={frames} title={title} kicker={kicker} wide={seen.step === "script" || seen.step === "recipe"} rec={rec}
            tip={scene === "board" && !gameMode ? BOARD_TIP_PLAIN : TIPS[scene]} warn={!!h?.warnings.length}
            onHome={toLobby} onGo={(id) => go(id as Step)} onManual={() => setManual(true)} onSettings={() => openSettings()}>
            {error && <div className="ep-error" role="alert">{error}</div>}
            {seen.wizard ? (
              <SetupWizard key={seen.wizard} first={!hasSeries} defaultCreator={currentSeries?.creatorName} settings={settings}
                kind={seen.wizard === "python" ? "python" : undefined} onClose={() => setWizard("")}
                onCreated={(overview, name) => {
                  keep(overview);
                  setWizard("");
                  // A new series is the one in use: an episode of another series is put away.
                  if (project && seriesOf(overview, project.seriesId)?.id !== overview.activeId) setProject(null);
                  setStep("series");
                  setFlash(`«${name}» 시리즈가 생겼어요! 첫 편을 만들어 볼까요?`);
                  celebrate("tada");
                }} />
            ) : project && <StepView step={seen.step} context={context} />}
          </WorkStage>
        )}
        {manual && <ManualSheet step={seen.wizard ? "series" : seen.step} onClose={() => setManual(false)} />}
        <div id="stage-layer" />
        <div className="clack" ref={clackEl} aria-hidden />
        {settingsOpen && (
          <AdvancedSettings settings={settings} projectId={project?.id} onClose={closeSettings} onOpenLegacy={openLegacy}
            onSaved={(s) => { saveSettings(s); closeSettings(); }}
            onOpenSetup={() => { closeSettings(); setSetupOpen(true); }}
            top={<SeriesSection series={seriesState} current={currentSeries} warnings={h?.warnings ?? []}
              onSwitch={(id) => { closeSettings(); void switchSeries(id); }}
              onEdit={(s) => { closeSettings(); setEditing(s); }}
              onConnectGame={connectGame} onNewPlain={() => leaving(() => setWizard("plain"))}
              onNewPython={() => leaving(() => setWizard("python"))} />} />
        )}
        {setupOpen && <SetupSheet onClose={() => setSetupOpen(false)} onState={onSetup} />}
        {editing && (
          <SeriesSettings series={editing} settings={settings} onClose={() => setEditing(null)}
            onSaved={(overview) => {
              keep(overview);
              setEditing(null);
            }} />
        )}
        {aiAsk && !editing && (
          <SeriesAiDialog series={aiAsk} settings={settings} onClose={() => setAiAsk(null)}
            onSaved={(overview) => {
              keep(overview);
              setAiAsk(null);
            }} />
        )}
        {past && inLobby && (
          <Dialog label="지난 편" mood="reel" wide onClose={() => setPast(false)}>
            <div className="ep-row">
              <h2>{inUse ? `«${inUse.name}» 지난 편` : "지난 편"}</h2>
              <span className="ep-spacer" />
              <button className="ep-btn ghost" onClick={() => setPast(false)}>닫기</button>
            </div>
            {!own.length && <p className="ep-muted">{inUse ? "아직 만든 편이 없어요. [기록 시작하기]로 첫 편을 만들어 봐요." : "아직 시리즈가 없어요. 먼저 내 게임을 연결해 봐요."}</p>}
            <EpisodeShelf episodes={own} currentId={null} busy={working}
              onOpen={(p) => {
                setPast(false);
                void run(() => openProject(p.id));
              }}
              lead={(
                <button className="ep-epcard new" disabled={working} onClick={another}>
                  <Mini mood="idea" height={72} />
                  <span className="ep-epcard-body"><strong>새 편 만들기</strong></span>
                </button>
              )} />
          </Dialog>
        )}
        {h?.askPath && inLobby && (
          <Dialog label="게임 폴더 연결" mood="folder" onClose={h.closePath}>
            <h2>게임 폴더 연결</h2>
            <p className="ep-muted">내 게임이 들어 있는 폴더의 경로를 붙여 넣어요.</p>
            <GamePathForm h={h} />
            {h.connectError && <div className="ep-error" role="alert">{h.connectError}</div>}
            <div className="ep-row"><span className="ep-spacer" /><button className="ep-btn ghost" onClick={h.closePath}>닫기</button></div>
          </Dialog>
        )}
      </div>
      <Confetti />
    </div>
  );
}
