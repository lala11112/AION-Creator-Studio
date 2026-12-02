import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Bootstrap } from "../types";
import AdvancedSettings, { type EpisodeSettings } from "./AdvancedSettings";
import { STEPS, canEnter, episodeOf, firstOpenStep, stepLabel } from "./episodeSteps";
import type { EpisodeProject, Series, SeriesOverview, SeriesState, Step } from "./episodeTypes";
import SeriesSettings from "./SeriesSettings";
import { activeSeries, seriesOf } from "./seriesRules";
import StepView from "./StepView";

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
  /** Open the series dialog: null makes a new series, a series edits it. */
  editSeries: (series: Series | null) => void;
  /** Changes whenever a series may have changed, so screens read /api/series again. */
  seriesVersion: number;
};

const NO_SERIES: SeriesState = { activeId: null, defaultId: null, items: [] };

export default function EpisodeApp() {
  const [boot, setBoot] = useState<Bootstrap | null>(null);
  const [project, setProject] = useState<EpisodeProject | null>(null);
  const [step, setStep] = useState<Step>("series");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [seriesState, setSeriesState] = useState<SeriesState>(NO_SERIES);
  const [seriesVersion, setSeriesVersion] = useState(0);
  const [seriesDialog, setSeriesDialog] = useState<{ series: Series | null } | null>(null);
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

  async function createProject() {
    if (!boot) return;
    const series = activeSeries(seriesState);
    if (!series) return setSeriesDialog({ series: null });
    const made = await api<EpisodeProject>("/api/projects", "POST", { title: "새 편", mode: "script", seriesId: series.id });
    const settings = await api<EpisodeSettings>("/api/settings", "PUT", { provider: boot.settings.provider, lastProjectId: made.id });
    setBoot({ ...boot, settings });
    setProject(made);
    setStep("topic");
  }

  async function openProject(id: string) {
    if (!boot) return;
    const loaded = await open(id);
    const settings = await api<EpisodeSettings>("/api/settings", "PUT", { provider: boot.settings.provider, lastProjectId: id });
    setBoot({ ...boot, settings });
    await follow(seriesState, loaded);
    setStep(firstOpenStep(loaded));
  }

  async function switchSeries(id: string) {
    const ok = leaveGuard.current ? await leaveGuard.current() : true;
    if (!ok) return;
    keep(await api<SeriesOverview>(`/api/series/${encodeURIComponent(id)}/activate`, "POST", {}));
    if (project && seriesOf(seriesState, project.seriesId)?.id !== id) setProject(null);
    setStep("series");
  }

  if (!boot) return <div className="ep-app"><p className="ep-muted">{error || "불러오는 중이에요…"}</p></div>;
  const settings = boot.settings as EpisodeSettings;
  const currentSeries = project ? seriesOf(seriesState, project.seriesId) : activeSeries(seriesState);
  const gameMode = !!currentSeries?.gameProjectPath;
  const context: EpisodeContext = {
    project, settings, setProject, reload, createProject, openProject,
    go: (s, latest) => {
      if (!canEnter(s, latest === undefined ? project : latest)) return;
      const guard = leaveGuard.current;
      if (!guard || s === step) return setStep(s);
      void guard().then((ok) => ok && setStep(s));
    },
    openSettings: (then) => {
      afterSettings.current = then ?? null;
      setSettingsOpen(true);
    },
    setLeaveGuard: (guard) => {
      leaveGuard.current = guard;
    },
    series: seriesState, currentSeries, switchSeries, seriesVersion,
    editSeries: (series) => setSeriesDialog({ series }),
  };
  // The old screens are a full page load: unsaved edits get the same question first.
  const openLegacy = () => {
    closeSettings();
    void (leaveGuard.current ? leaveGuard.current() : Promise.resolve(true)).then((ok) => {
      if (ok) window.location.href = "?legacy=1";
    });
  };
  const topic = episodeOf(project).topic;
  return (
    <div className="ep-app">
      <header className="ep-header">
        <div className="ep-logo">AION</div>
        <div className="ep-title">
          <small>{currentSeries ? `${gameMode ? "🎮" : "🎬"} ${currentSeries.name}` : "시리즈를 만들어 주세요"}</small>
          <strong>{topic?.title ?? project?.title ?? "다음 편 준비"}</strong>
        </div>
        <nav className="ep-steps" aria-label="제작 단계">
          {STEPS.map((s) => {
            const here = s.id === step;
            const passed = STEPS.findIndex((x) => x.id === s.id) < STEPS.findIndex((x) => x.id === step);
            return (
              <button key={s.id} className={`ep-step${here ? " now" : passed ? " ok" : ""}`} disabled={!canEnter(s.id, project)}
                aria-current={here ? "step" : undefined} onClick={() => context.go(s.id)}>
                {here ? "● " : passed ? "✓ " : ""}{stepLabel(s, gameMode)}
              </button>
            );
          })}
        </nav>
        <button className="ep-btn ghost" onClick={() => setSettingsOpen(true)}>고급 설정</button>
      </header>
      {error && <div className="ep-error" role="alert">{error}</div>}
      <StepView step={step} context={context} />
      {settingsOpen && (
        <AdvancedSettings settings={settings} projectId={project?.id} onClose={closeSettings} onOpenLegacy={openLegacy}
          onSaved={(s) => { setBoot({ ...boot, settings: s }); closeSettings(); }} />
      )}
      {seriesDialog && (
        <SeriesSettings series={seriesDialog.series} defaultCreator={currentSeries?.creatorName}
          onClose={() => setSeriesDialog(null)}
          onSaved={(overview) => {
            keep(overview);
            setSeriesDialog(null);
            // A new series is the one in use: an episode of another series is put away.
            if (!seriesDialog.series && project && seriesOf(overview, project.seriesId)?.id !== overview.activeId) {
              setProject(null);
              setStep("series");
            }
          }} />
      )}
    </div>
  );
}
