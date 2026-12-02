import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Bootstrap } from "../types";
import AdvancedSettings, { type EpisodeSettings } from "./AdvancedSettings";
import { canEnter, episodeOf, firstOpenStep } from "./episodeSteps";
import type { EpisodeProject, Series, SeriesOverview, SeriesState, Step } from "./episodeTypes";
import Mascot, { Face } from "./Mascot";
import SeriesMenu, { seriesIcon } from "./SeriesMenu";
import SeriesSettings from "./SeriesSettings";
import { activeSeries, seriesOf } from "./seriesRules";
import SetupWizard from "./SetupWizard";
import Stepper from "./Stepper";
import StepView from "./StepView";
import Backdrop from "./ui/Backdrop";
import Confetti, { celebrate } from "./ui/Confetti";
import Welcome from "./Welcome";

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

  useEffect(() => {
    api<Bootstrap>("/api/bootstrap")
      .then(async (b) => {
        setBoot(b);
        const state = b.series ?? NO_SERIES;
        setSeriesState(state);
        const last = b.settings.lastProjectId && b.projects.find((p) => p.id === b.settings.lastProjectId);
        if (last) {
          const loaded = await open(last.id);
          await follow(state, loaded);
          setStep(firstOpenStep(loaded));
        }
      })
      .catch((e) => setError((e as Error).message));
  }, [open, follow]);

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
    if (!boot) return;
    const series = activeSeries(seriesState);
    if (!series) return setWizard(true);
    const made = await api<EpisodeProject>("/api/projects", "POST", { title: "새 편", mode: "script", seriesId: series.id });
    const settings = await api<EpisodeSettings>("/api/settings", "PUT", { provider: boot.settings.provider, lastProjectId: made.id });
    setBoot({ ...boot, settings });
    setProject(made);
    enter("topic");
  }

  async function openProject(id: string) {
    if (!boot) return;
    const loaded = await open(id);
    const settings = await api<EpisodeSettings>("/api/settings", "PUT", { provider: boot.settings.provider, lastProjectId: id });
    setBoot({ ...boot, settings });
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

  if (!boot) {
    return (
      <div className="ep-splash">
        <Mascot mood={error ? "sorry" : "run"} size={130} />
        <div className="ep-logo">AION</div>
        {error ? <div className="ep-error" role="alert">{error}</div> : <span className="ep-dots3" aria-hidden><i /><i /><i /></span>}
        {!error && <p className="ep-muted">작업실을 여는 중이에요…</p>}
      </div>
    );
  }
  const settings = boot.settings as EpisodeSettings;
  const currentSeries = project ? seriesOf(seriesState, project.seriesId) : activeSeries(seriesState);
  const gameMode = !!currentSeries?.gameProjectPath;
  const go = (s: Step, latest?: EpisodeProject | null) => {
    if (!canEnter(s, latest === undefined ? project : latest)) return;
    const guard = leaveGuard.current;
    if (!guard || s === step) return enter(s);
    void guard().then((ok) => ok && enter(s));
  };
  const context: EpisodeContext = {
    project, settings, setProject, reload, createProject, openProject, go,
    openSettings: (then) => {
      afterSettings.current = then ?? null;
      setSettingsOpen(true);
    },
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
  const setup = wizard || !hasSeries;
  const inEpisode = !setup && step !== "series" && !!project;
  const topic = episodeOf(project).topic;
  const home = () => {
    if (wizard) return setWizard(false);
    go("series");
  };
  return (
    <div className="ep-app" data-tone={setup ? "sun" : TONE[step]}>
      <Backdrop calm={inEpisode} />
      <Confetti />
      <header className="ep-header">
        <button className="ep-logo" aria-label="AION 홈" title="홈으로" onClick={home}><Face size={26} />AION</button>
        {inEpisode ? (
          <div className="ep-title">
            <small>{currentSeries ? `${seriesIcon(currentSeries)} ${currentSeries.name}` : ""}</small>
            <strong>{topic?.title ?? project?.title}</strong>
          </div>
        ) : !setup && <SeriesMenu context={context} />}
        {inEpisode ? <Stepper step={step} project={project} gameMode={gameMode} go={go} /> : <span className="ep-spacer" />}
        <button className="ep-btn ghost" onClick={() => setSettingsOpen(true)}><span aria-hidden>⚙</span> 설정</button>
      </header>
      <div className="ep-stage" key={wizard ? "wizard" : !hasSeries ? "welcome" : step}>
        {error && <div className="ep-page"><div className="ep-error" role="alert">{error}</div></div>}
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
        ) : !hasSeries ? <Welcome onStart={() => setWizard(true)} /> : <StepView step={step} context={context} />}
      </div>
      {settingsOpen && (
        <AdvancedSettings settings={settings} projectId={project?.id} onClose={closeSettings} onOpenLegacy={openLegacy}
          onSaved={(s) => { setBoot({ ...boot, settings: s }); closeSettings(); }} />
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
