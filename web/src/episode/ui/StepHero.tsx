import type { ReactNode } from "react";
import { useStageSay } from "../../stage/WorkStage";
import { firstSentence } from "../homeRules";
import Mascot, { type Mood } from "../Mascot";

/** What 별바람 says when something went wrong; the screen shows what it was. */
export const SORRY = "앗, 잘 안 됐어요. 아래 안내를 같이 봐요.";

/** The top of every step: one headline, then the main button. The mood and the one sentence go to 별바람, who stands on
 *  the stage beside the paper and says it; of a long explanation 별바람 says the first sentence and the paper keeps it
 *  whole. Everything else on the screen sits below. */
export default function StepHero({ mood, title, say, children, compact = false }: {
  mood: Mood; title: ReactNode; say?: string; children?: ReactNode; compact?: boolean;
}) {
  const short = say && say.length > 60 ? firstSentence(say) : say;
  useStageSay(mood, short);
  return (
    <section className={`ep-stephero${compact ? " compact" : ""}`}>
      <h1>{title}</h1>
      {say && short !== say && <p className="ep-say-more">{say}</p>}
      {children}
    </section>
  );
}

/** A small sticker for cards, tips and lists. */
export function Mini({ mood, height = 56, flip = false }: { mood: Mood; height?: number; flip?: boolean }) {
  return <Mascot mood={mood} height={height} flip={flip} className="mini" />;
}

export const Arrow = () => <span className="ep-arrow" aria-hidden>→</span>;
