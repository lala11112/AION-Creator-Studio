import type { ReactNode } from "react";
import Mascot, { type Mood } from "../Mascot";
import { Twinkles } from "./Art";
import Bubble from "./Bubble";

/** The top of every step: the mascot in the step's mood, one headline, one sentence it says, then the main button.
 *  Everything else on the screen sits below it. */
export default function StepHero({ mood, title, say, children, compact = false, size, flip = false }: {
  mood: Mood; title: ReactNode; say?: string; children?: ReactNode; compact?: boolean; size?: number; flip?: boolean;
}) {
  return (
    <section className={`ep-card ep-stephero${compact ? " compact" : ""}`}>
      <MascotScene mood={mood} size={size ?? (compact ? 116 : 160)} flip={flip} />
      <div className="ep-stephero-body">
        <h1>{title}</h1>
        {say && <Bubble text={say} />}
        {children}
      </div>
    </section>
  );
}

/** The mascot on a slowly turning dashed ring with sparkles; it pops in again whenever its mood changes. */
export function MascotScene({ mood, size = 150, flip = false }: { mood: Mood; size?: number; flip?: boolean }) {
  return (
    <div className="ep-mascot-wrap">
      <span className="ep-halo" aria-hidden />
      <Twinkles />
      <Mascot key={mood} mood={mood} size={size} flip={flip} />
    </div>
  );
}

/** A small sticker for cards, tips and lists. */
export function Mini({ mood, height = 56, flip = false }: { mood: Mood; height?: number; flip?: boolean }) {
  return <Mascot mood={mood} height={height} flip={flip} className="mini" />;
}

export const Arrow = () => <span className="ep-arrow" aria-hidden>→</span>;
