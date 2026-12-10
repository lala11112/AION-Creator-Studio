import BoardStep from "./BoardStep";
import type { EpisodeContext } from "./EpisodeApp";
import FinalStep from "./FinalStep";
import LinesStep from "./LinesStep";
import OutlineStep from "./OutlineStep";
import PrepStep from "./PrepStep";
import type { Step } from "./episodeTypes";
import RecipeStep from "./RecipeStep";
import ScriptStep from "./ScriptStep";
import TopicStep from "./TopicStep";
import VoiceStep from "./VoiceStep";

export default function StepView({ step, context }: { step: Step; context: EpisodeContext }) {
  if (step === "topic") return <TopicStep context={context} />;
  if (step === "recipe") return <RecipeStep context={context} />;
  if (step === "outline") return <OutlineStep context={context} />;
  if (step === "script") return <ScriptStep context={context} />;
  if (step === "lines") return <LinesStep context={context} />;
  if (step === "prep") return <PrepStep context={context} />;
  if (step === "board") return <BoardStep context={context} />;
  if (step === "voice") return <VoiceStep context={context} />;
  if (step === "final") return <FinalStep context={context} />;
  return null;   // "series" is the lobby, which the app draws itself
}
