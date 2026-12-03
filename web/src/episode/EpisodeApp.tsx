import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Bootstrap } from "../types";
import AdvancedSettings, { type EpisodeSettings } from "./AdvancedSettings";
import { canEnter, episodeOf, firstOpenStep } from "./episodeSteps";
import type { EpisodeProject, Series, SeriesOverview, SeriesState, Step } from "./episodeTypes";
import { HOME_COPY, homeAction } from "./homeRules";
import HomeStep from "./HomeStep";
import Mascot, { Face } from "./Mascot";
import SeriesMenu, { seriesIcon } from "./SeriesMenu";
import SeriesSettings from "./SeriesSettings";
import { activeSeries, seriesOf } from "./seriesRules";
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
  /** A step with unsaved edits asks before the user leaves it; the guard resolves true to go on. */
  setLeaveGuard: (guard: (() => Promise<boolean>) | null) => void;
  /** Every series and the one in use. */
  series: SeriesState;
  /** The open episode's series, or the series in use when no episode is open. */
  currentSeries: Series | null;
  /** Use another series; an open episode of a different series is put away (it stays in its own list). */
  switchSeries: (id: string) => Promise<void>;
  /** A series opens its settings; null starts the guided setup of a new one. */
  editSeries: (series: Series | null) => void;
  /** Changes whenever a series may have changed, so screens read /api/series again. */
  seriesVersion: number;
  /** Detail folds start open (advanced settings › 세부 조정 항상 펼치기). */
  expert: boolean;
  /** What the mascot says on the home screen right after something good happened (a new series). */
  flash: string | null;
};

const NO_SERIES: SeriesState = { activeId: null, defaultId: null, items: [] };
/** The colour of each step: its hero, the blobs behind it and its sparkles. */
const TONE: Record<Step, string> = { series: "sun", topic: "teal", recipe: "pink", script: "mint", board: "sky", voice: "violet", final: "sun" };

export default function EpisodeApp() {
  const [boot, setBoot] = useState<Bootstrap | null>(null);
  const [project, setProject] = useState<EpisodeProject | null>(null);
  const [step, setStep] = useState<Step>("series");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [seriesState, setSeriesState] = useState<SeriesState>(NO_SERIES);
  const [seriesVersion, setSeriesVersion] = useState(0);
  const [editing, setEditing] = useState<Series | null>(null);
  const [wizard, setWizard] = useState(false);
  const [flash, setFlash] = useState<string | null>(null);
  const [error, setError] = useState("");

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
    if (!series) return setWizard(true);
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
  const gameMode = !!currentSeries?.gameProjectPath;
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
    project, settings, setProject, reload, createProject, openProject, go, openSettings,
    setLeaveGuard: (guard) => {
      leaveGuard.current = guard;
    },
    series: seriesState, currentSeries, switchSeries, seriesVersion,
    editSeries: (series) => (series ? setEditing(series) : setWizard(true)),
    expert: !!settings.expertMode, flash,
  };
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
  // Home is drawn from one answer of GET /api/home. Right after another series was chosen, `seriesState` is a moment
  // ahead of that answer: a game series then waits for its own home instead of flashing the earlier home screen.
  const tvHome = onHome && homeAction(h.home.series, h.home.projects).kind !== "plain";
  const arriving = onHome && !tvHome && !!activeSeries(seriesState)?.gameProjectPath;
  const home = () => {
    if (wizard) return setWizard(false);
    go("series");
  };
  return (
    <div className="ep-app" data-tone={wizard ? "sun" : TONE[step]}>
      <Backdrop calm={inEpisode} />
      <Confetti />
      <header className="ep-header">
        <button className="ep-logo" aria-label="딸깍 PD 홈" title="홈으로" onClick={home}><Face size={26} />딸깍 PD</button>
        {tvHome && <span className="ep-tagline">{HOME_COPY.tagline}</span>}
        {inEpisode ? (
          <div className="ep-title">
            <small>{currentSeries ? `${seriesIcon(currentSeries)} ${currentSeries.name}` : ""}</small>
            <strong>{topic?.title ?? project?.title}</strong>
          </div>
        ) : !wizard && <SeriesMenu context={context} />}
        {inEpisode ? <Stepper step={step} project={project} gameMode={gameMode} go={go} /> : <span className="ep-spacer" />}
        <button className="ep-icon-btn" aria-label="설정" title="설정" onClick={() => openSettings()}>⚙</button>
      </header>
      <div className="ep-stage" key={wizard ? "wizard" : step}>
        {(error || homeError) && <div className="ep-page"><div className="ep-error" role="alert">{error || homeError}</div></div>}
        {wizard ? (
          <SetupWizard first={!hasSeries} defaultCreator={currentSeries?.creatorName} onClose={() => setWizard(false)}
            onCreated={(overview, name) => {
              keep(overview);
              setWizard(false);
              // A new series is the one in use: an episode of another series is put away.
              if (project && seriesOf(overview, project.seriesId)?.id !== overview.activeId) setProject(null);
              setStep("series");
              setFlash(`«${name}» 시리즈가 생겼어요! 첫 편을 만들어 볼까요?`);
              celebrate("tada");
            }} />
        ) : tvHome ? <HomeStep context={context} h={h} /> : !arriving && <StepView step={step} context={context} />}
      </div>
      {settingsOpen && (
        <AdvancedSettings settings={settings} projectId={project?.id} onClose={closeSettings} onOpenLegacy={openLegacy}
          onSaved={(s) => { saveSettings(s); closeSettings(); }} />
      )}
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
