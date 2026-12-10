import { useState, type ReactNode } from "react";
import { mediaUrl } from "../api";
import type { EpisodeProject } from "./episodeTypes";
import {
  LINE_LIMIT, acceptedClip, canRemove, keyAction, nextSpeaker, speakerLabel, speakersOf, textProblem, voiceWarning,
  type LineOp, type ScriptLine,
} from "./lineRules";
import type { LineEdits } from "./useLineEdits";

export type CardMode = "view" | "edit" | "insert";

/** One spoken line at a time: the same card on the lines view and the voice screen. Reading shows the scene, its
 *  accepted clip, the line said just before (dim) and this line. Pressing the line turns it into an input right
 *  there; taking a line out or putting one in shows up only then. The dark button never moves. */
export default function LineCard({ project, lines, line, dim, me, position, mode, setMode, edits, allowInsert, locked = false, primary, links, screen, children }: {
  project: EpisodeProject;
  lines: ScriptLine[];
  line: ScriptLine;
  /** The line shown dim above this one, if any. */
  dim: ScriptLine | null;
  me: string;
  /** "4 / 12" */
  position: string;
  mode: CardMode;
  setMode: (mode: CardMode) => void;
  edits: LineEdits;
  allowInsert: boolean;
  /** The line cannot be opened right now (a take is being recorded). */
  locked?: boolean;
  /** Reading: the one dark button and the text buttons under it. */
  primary: ReactNode;
  links: ReactNode;
  /** The lines view: the screen that goes with this line (LineScreen), in place of the bare clip. */
  screen?: ReactNode;
  children?: ReactNode;
}) {
  const [draft, setDraft] = useState("");
  const [speaker, setSpeaker] = useState(me);
  const [problem, setProblem] = useState<string | null>(null);
  const scene = project.scenes[line.sceneIndex];
  const clip = acceptedClip(project, line.sceneId);
  const limit = mode === "edit" ? Math.max(LINE_LIMIT, line.text.length) : LINE_LIMIT;

  function open(next: CardMode) {
    setDraft(next === "edit" ? line.text : "");
    setSpeaker(me);
    setProblem(null);
    edits.settle();
    setMode(next);
  }
  function close() {
    setProblem(null);
    setMode("view");
  }
  async function save() {
    const text = draft.trim();
    if (mode === "edit" && text === line.text) return close();
    const wrong = textProblem(text, limit);
    if (wrong) return setProblem(wrong);
    const op: LineOp = mode === "edit" ? { op: "change", key: line.key, text } : { op: "insert", sceneId: line.sceneId, after: line.key, speaker, text };
    if (await edits.send(op)) close();
  }
  async function remove() {
    if (await edits.send({ op: "remove", key: line.key })) close();
  }
  const input = (label: string, placeholder?: string) => (
    // A text area only so that a long line wraps like the line it replaces; it still holds one line.
    <textarea className="ep-line-input" autoFocus rows={1} aria-label={label} placeholder={placeholder} value={draft} maxLength={limit}
      onFocus={(e) => e.currentTarget.setSelectionRange(e.currentTarget.value.length, e.currentTarget.value.length)}
      onChange={(e) => { setDraft(e.target.value.replace(/\s*[\r\n]+\s*/g, " ")); setProblem(null); }}
      onKeyDown={(e) => {
        const action = keyAction("edit", { key: e.key, isComposing: e.nativeEvent.isComposing, repeat: e.repeat });
        if (e.key === "Enter" && !e.nativeEvent.isComposing) e.preventDefault();
        if (action === "save") void save();
        if (action === "cancel") close();
      }} />
  );
  // One line of words between the line and the button, so the button stays where it is.
  const message = edits.error || problem;
  const warning = mode === "edit" ? voiceWarning(line) : null;

  return (
    <section className="ep-card ep-line-card">
      <header className="ep-line-head">
        <span className="ep-line-scene"><span className="ep-num">{line.sceneIndex + 1}</span><span>{scene?.title}</span></span>
        <span className="ep-chip quiet">{position}</span>
      </header>
      {screen ?? (clip && <video key={clip} className="ep-preview ep-line-clip" src={mediaUrl(project.id, clip)} autoPlay muted loop playsInline />)}
      {dim && <p className="ep-line-dim"><b>{speakerLabel(dim.speaker, me)}</b>{dim.text}</p>}
      <div className="ep-line-now">
        <span className={`ep-line-who${line.mine ? " me" : ""}`}>{speakerLabel(line.speaker, me)}</span>
        {mode === "edit" ? input("대사") : (
          <button className="ep-line-say" disabled={locked || edits.busy || mode !== "view"} title="눌러서 고치기" onClick={() => open("edit")}>
            <span>{line.text}</span><span className="ep-line-pen" aria-hidden>✎</span>
          </button>
        )}
      </div>
      {mode === "insert" && (
        <div className="ep-line-now ep-line-new">
          <button className={`ep-line-who pick${speaker === me ? " me" : ""}`} title="말하는 사람 바꾸기"
            onClick={() => setSpeaker(nextSpeaker(speakersOf(lines, me), speaker))}>{speakerLabel(speaker, me)} ⇄</button>
          {input("새 대사", "새 대사 한 줄")}
        </div>
      )}
      <p className={`ep-line-msg${message ? " bad" : ""}`} role={message ? "alert" : "status"}>
        {message || warning || (mode === "view" && edits.notice && (
          <>{edits.notice.text}{edits.notice.undo && <> · <button className="ep-link" disabled={edits.busy} onClick={() => void edits.undo()}>되돌리기</button></>}</>
        ))}
      </p>
      <div className="ep-go">
        {mode === "view" ? primary : <button className="ep-btn big cta" disabled={edits.busy} onClick={() => void save()}>저장</button>}
      </div>
      {mode === "view" && children}
      <div className="ep-links ep-line-links">
        {mode === "view" ? links : (
          <>
            <button className="ep-link" onClick={close}>취소</button>
            {mode === "edit" && canRemove(lines, line) && <button className="ep-link" disabled={edits.busy} onClick={() => void remove()}>이 줄 빼기</button>}
            {mode === "edit" && allowInsert && <button className="ep-link" disabled={edits.busy} onClick={() => open("insert")}>아래에 줄 넣기</button>}
          </>
        )}
      </div>
    </section>
  );
}
