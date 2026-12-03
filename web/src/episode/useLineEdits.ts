import { useRef, useState } from "react";
import { api } from "../api";
import type { EpisodeContext } from "./EpisodeApp";
import type { EpisodeProject, VoiceLine } from "./episodeTypes";
import { allLines, inverse, oneAtATime, type LineOp, type ScriptLine } from "./lineRules";

const DONE = { change: "고쳤어요", remove: "한 줄 뺐어요", insert: "한 줄 넣었어요" } as const;
type Answer = { project: EpisodeProject; key: string | null; lines: VoiceLine[] };
/** What an edit left behind: the engine's new line list, the key of the changed or new line, and whether it was an undo. */
export type Applied = { lines: ScriptLine[]; voice: VoiceLine[]; key: string | null; op: LineOp; undone: boolean };

/** Line edits for the lines view and the voice screen. Each one is written at once (there is no "save all"),
 *  nothing asks first, and the last one can be undone until the user moves to another line. */
export function useLineEdits(context: EpisodeContext, lines: ScriptLine[], applied: (answer: Applied) => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<{ text: string; undo: LineOp | null } | null>(null);

  const flight = useRef(false);

  /** A second Enter before the answer would insert the line twice, or edit with a key that is gone. */
  const send = (op: LineOp, undone = false) => oneAtATime(flight, async () => {
    setBusy(true);
    setError("");
    try {
      const answer = await api<Answer>(`/api/projects/${encodeURIComponent(context.project!.id)}/line-edit`, "POST", op);
      context.setProject(answer.project);
      applied({ lines: allLines(answer.project, answer.lines), voice: answer.lines, key: answer.key, op, undone });
      setNotice(undone ? null : { text: DONE[op.op], undo: inverse(op, lines, answer.key) });
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }, false);

  return {
    busy, error, notice, send,
    undo: () => (notice?.undo ? send(notice.undo, true) : Promise.resolve(false)),
    /** Moving to another line puts the last edit beyond undo. */
    settle: () => { setNotice(null); setError(""); },
  };
}
export type LineEdits = ReturnType<typeof useLineEdits>;
