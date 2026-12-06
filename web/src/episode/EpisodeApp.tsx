import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Bootstrap } from "../types";
import AdvancedSettings, { type EpisodeSettings } from "./AdvancedSettings";
import { canEnter, episodeOf, firstOpenStep } from "./episodeSteps";
import type { EpisodeProject, Series, SeriesOverview, SeriesState, Step } from "./episodeTypes";
import { HOME_COPY } from "./homeRules";
import HomeStep, { GamePathForm } from "./HomeStep";
import ManualSheet from "./ManualSheet";
import { MANUAL_COPY } from "./manualRules";
import Mascot, { Face } from "./Mascot";
import SeriesSection from "./SeriesSection";
import SeriesSettings from "./SeriesSettings";
import { activeSeries, isGameSeries, seriesIcon, seriesOf } from "./seriesRules";
import SetupWizard from "./SetupWizard";
import Stepper from "./Stepper";
import StepView from "./StepView";
import Backdrop from "./ui/Backdrop";
import Confetti, { celebrate } from "./ui/Confetti";
import { useHome } from "./useHome";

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
  switchSeries: (id: string) => Promise<void>;
  /** Open a series' own settings. */
  editSeries: (series: Series) => void;
  /** Changes whenever a series may have changed, so screens read /api/series again. */
  seriesVersion: number;
  /** Detail folds start open (advanced settings › 세부 조정 항상 펼치기). */
  expert: boolean;
  /** What the mascot says on the home screen right after something good happened (a new series). */
  flash: string | null;
  /** [이대로 만들기] arms it and the production screen takes it once: only that press starts the build by itself. */
  autoBuild: { arm: () => void; take: () => boolean };
};

const NO_SERIES: SeriesState = { activeId: null, defaultId: null, items: [] };
/** The colour of each step: its hero, the blobs behind it and its sparkles. */
const TONE: Record<Step, string> = { series: "sun", topic: "teal", outline: "mint", recipe: "pink", script: "mint", lines: "mint", board: "sky", voice: "violet", final: "sun" };

export default function EpisodeApp() {
  const [boot, setBoot] = useState<Bootstrap | null>(null);
  const [project, setProject] = useState<EpisodeProject | null>(null);
  const [step, setStep] = useState<Step>("series");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [seriesState, setSeriesState] = useState<SeriesState>(NO_SERIES);
  const [seriesVersion, setSeriesVersion] = useState(0);
  const [editing, setEditing] = useState<Series | null>(null);
  /** The series wizard, if open: a plain series, or a simple Python game series. */
  const [wizard, setWizard] = useState<"" | "plain" | "python">("");
  const [flash, setFlash] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [manual, setManual] = useState(false);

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

  // The home screen comes first and alone (GET /api/home). It is read again when a series changed and on every
  // return to it, and each answer carries the series as the engine has them now.
  const onHome = !wizard && step === "series";
  const { h, error: homeError } = useHome(`${seriesVersion}:${onHome}`, (next) => {
    keep(next.series);
    // The connected game's series is the one in use: an episode of another series is put away.
    if (project && seriesOf(next.series, project.seriesId)?.id !== next.series.activeId) setProject(null);
    setFlash(null);
    setStep("series");
  });
  const snapshot = h?.home.series ?? null;
  const [synced, setSynced] = useState<SeriesState | null>(null);
  if (snapshot && snapshot !== synced) {
    setSynced(snapshot);
    setSeriesState(snapshot);
  }

  // Settings and the AI's status take seconds (GET /api/bootstrap), so they arrive behind the home screen.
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
  // The app always starts on home. The episode worked on last is opened behind it, once, while its series is the
  // one in use: the home of a series without a game continues it.
  const reopened = useRef(false);
  useEffect(() => {
    if (reopened.current || !boot || !snapshot) return;
    reopened.current = true;
    const last = boot.projects.find((p) => p.id === boot.settings.lastProjectId);
    if (!last || seriesOf(snapshot, last.seriesId)?.id !== activeSeries(snapshot)?.id) return;
    api<EpisodeProject>(`/api/projects/${encodeURIComponent(last.id)}`)
      .then((loaded) => setProject((now) => now ?? loaded))
      .catch(() => undefined);
  }, [boot, snapshot]);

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
    if (!ok) return;
    try {
      keep(await api<SeriesOverview>(`/api/series/${encodeURIComponent(id)}/activate`, "POST", {}));
      if (project && seriesOf(seriesState, project.seriesId)?.id !== id) setProject(null);
      setFlash(null);
      setError("");
      setStep("series");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (!h) {
    return (
      <div className="ep-splash">
        <Mascot mood={homeError ? "sorry" : "run"} size={130} />
        <div className="ep-logo">딸깍 PD</div>
        {homeError ? <div className="ep-error" role="alert">{homeError}</div> : <span className="ep-dots3" aria-hidden><i /><i /><i /></span>}
        {!homeError && <p className="ep-muted">작업실을 여는 중이에요…</p>}
      </div>
    );
  }
  // Until bootstrap arrives only the home screen is up, and it reads no settings.
  const settings = (boot?.settings ?? {}) as EpisodeSettings;
  const currentSeries = project ? seriesOf(seriesState, project.seriesId) : activeSeries(seriesState);
  const gameMode = isGameSeries(currentSeries);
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
    project, settings, setProject, reload, createProject, openProject, go, openSettings, saveSettings,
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
  // A game is connected from home, where the answer shows: the TV, or why it failed.
  const connectGame = () => leaving(() => {
    setWizard("");
    enter("series");
    void h.connect();
  });
  // The old screens are a full page load: unsaved edits get the same question first.
  const openLegacy = () => {
    closeSettings();
    void (leaveGuard.current ? leaveGuard.current() : Promise.resolve(true)).then((ok) => {
      if (ok) window.location.href = "?legacy=1";
    });
  };
  const hasSeries = seriesState.items.length > 0;
  const inEpisode = !wizard && step !== "series" && !!project;
  const topic = episodeOf(project).topic;
  // Which home it is follows the series in use: one without a game keeps the earlier home screen, at once. The TV
  // home is drawn from an answer of GET /api/home, so right after another series was chosen it waits for the answer
  // about that series instead of showing the one before.
  const inUse = activeSeries(seriesState);
  const plainHome = onHome && !!inUse && !isGameSeries(inUse);
  const tvHome = onHome && !plainHome && activeSeries(h.home.series)?.id === inUse?.id;
  // On the earlier home nothing else shows why connecting a game failed.
  const notice = error || homeError || (plainHome ? h.connectError : "");
  const home = () => {
    if (wizard) return setWizard("");
    go("series");
  };
  return (
    <div className="ep-app" data-tone={wizard ? "sun" : TONE[step]}>
      <Backdrop calm={inEpisode} />
      <Confetti />
      <header className="ep-header">
        <button className="ep-logo" aria-label="딸깍 PD 홈" title="홈으로" onClick={home}><Face size={26} />딸깍 PD</button>
        {tvHome && <span className="ep-tagline">{HOME_COPY.tagline}</span>}
        {inEpisode && (
          <div className="ep-title">
            <small>{currentSeries ? `${seriesIcon(currentSeries)} ${currentSeries.name}` : ""}</small>
            <strong>{topic?.title ?? project?.title}</strong>
          </div>
        )}
        {inEpisode ? <Stepper step={step} project={project} gameMode={gameMode} go={go} /> : <span className="ep-spacer" />}
        <button className="ep-chip quiet" onClick={() => setManual(true)}>{MANUAL_COPY.chip}</button>
        <button className={`ep-icon-btn${h.warnings.length ? " dot" : ""}`} aria-label="설정"
          title={h.warnings.length ? "설정 · 확인할 것이 있어요" : "설정"} onClick={() => openSettings()}>⚙</button>
      </header>
      <div className="ep-stage" key={wizard ? "wizard" : step}>
        {notice && <div className="ep-page"><div className="ep-error" role="alert">{notice}</div></div>}
        {wizard ? (
          <SetupWizard key={wizard} first={!hasSeries} defaultCreator={currentSeries?.creatorName}
            kind={wizard === "python" ? "python" : undefined} onClose={() => setWizard("")}
            onCreated={(overview, name) => {
              keep(overview);
              setWizard("");
              // A new series is the one in use: an episode of another series is put away.
              if (project && seriesOf(overview, project.seriesId)?.id !== overview.activeId) setProject(null);
              setStep("series");
              setFlash(`«${name}» 시리즈가 생겼어요! 첫 편을 만들어 볼까요?`);
              celebrate("tada");
            }} />
        ) : tvHome ? <HomeStep context={context} h={h} onPython={() => setWizard("python")} /> : (!onHome || plainHome) && (
          <>
            {plainHome && h.askPath && <div className="ep-page"><GamePathForm h={h} /></div>}
            <StepView step={step} context={context} />
          </>
        )}
      </div>
      {settingsOpen && (
        <AdvancedSettings settings={settings} projectId={project?.id} onClose={closeSettings} onOpenLegacy={openLegacy}
          onSaved={(s) => { saveSettings(s); closeSettings(); }}
          top={<SeriesSection series={seriesState} current={currentSeries} warnings={h.warnings}
            onSwitch={(id) => { closeSettings(); void switchSeries(id); }}
            onEdit={(s) => { closeSettings(); setEditing(s); }}
            onConnectGame={connectGame} onNewPlain={() => leaving(() => setWizard("plain"))}
            onNewPython={() => leaving(() => setWizard("python"))} />} />
      )}
      {manual && <ManualSheet step={wizard ? "series" : step} onClose={() => setManual(false)} />}
      {editing && (
        <SeriesSettings series={editing} onClose={() => setEditing(null)}
          onSaved={(overview) => {
            keep(overview);
            setEditing(null);
          }} />
      )}
    </div>
  );
}
