import { STEPS, canEnter, litStep, stepLabel } from "./episodeSteps";
import type { EpisodeProject, Step } from "./episodeTypes";
import { Face } from "./Mascot";

/** The journey of one episode, in the header: steps behind turn green, the current one is lit, and a step that
 *  cannot be entered yet stays faint. The series screen is home (the logo), so it is not a step here. */
export default function Stepper({ step, project, gameMode, go }: {
  step: Step; project: EpisodeProject | null; gameMode: boolean; go: (step: Step) => void;
}) {
  const steps = STEPS.filter((s) => s.id !== "series");
  const at = steps.findIndex((s) => s.id === litStep(step));
  return (
    <nav className="ep-steps" aria-label="제작 단계">
      <ol className="ep-stepper">
        {steps.map((s, i) => {
          const here = i === at;
          const passed = i < at;
          return (
            <li key={s.id} className={here ? "now" : passed ? "done" : ""}>
              <button className="ep-node" disabled={!canEnter(s.id, project)} aria-current={here ? "step" : undefined}
                title={stepLabel(s, gameMode)} onClick={() => go(s.id)}>
                {here ? <Face size={30} /> : <i aria-hidden>{passed ? "✓" : i + 1}</i>}
                <span>{stepLabel(s, gameMode)}</span>
              </button>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
