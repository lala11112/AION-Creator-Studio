import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import {
  AI_LABEL, AIS, EFFORT_LABEL, PART_LABEL, PARTS, UNCHECKED, chosenNeedsHelp, effortChoices, effortInUse, foldHint, gameNote, hasOverrides, isHelper,
  pickCard, resetParts, resolvePart, rowSummary, statusWord, summaryLines, withPart,
  type AiBlock, type AiId, type AiState, type Connection, type PartId,
} from "./aiRules";
import { aiHelp, itemOf } from "./setupRules";
import { SetupProgress } from "./SetupSheet";
import Disclosure from "./ui/Disclosure";
import { useSetup } from "./useSetup";

type Row = "main" | PartId;

/** Settings › 🤖 AI: three cards to pick the one AI that does everything, and folded away, per job an AI, a model
 *  and an effort. Opening it reads the recorded state at once, then checks the logins once (no AI is called).
 *  A card that is not connected gets one button that installs it and opens its sign-in (useSetup). */
export default function AiSettings({ ai, onChange }: { ai: AiBlock; onChange: (ai: AiBlock) => void }) {
  const [connections, setConnections] = useState<Record<AiId, Connection> | null>(null);
  const [help, setHelp] = useState<AiId | null>(null);
  const [checking, setChecking] = useState(false);
  const [open, setOpen] = useState<Row | null>(null);
  const asked = useRef(false);
  const setup = useSetup();
  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    api<AiState>("/api/ai").then((s) => setConnections(s.connections)).catch(() => undefined)
      .finally(() => api<AiState>("/api/ai/check", "POST", {}).then((s) => setConnections(s.connections)).catch(() => undefined)
        .finally(() => void setup.read().catch(() => undefined)));
    // Asked once when the settings open.
  }, []);
  const conn = (id: AiId | "") => (id && connections?.[id]) || UNCHECKED;

  function press(id: AiId) {
    const picked = pickCard(ai, id, conn(id));
    if ("help" in picked) return setHelp(id);
    setHelp(null);
    onChange(picked.ai);
  }
  async function recheck(id: AiId) {
    setChecking(true);
    try {
      const state = await api<AiState>("/api/ai/check", "POST", { ai: id });
      setConnections(state.connections);
      void setup.read().catch(() => undefined);
      if ("ai" in pickCard(ai, id, state.connections[id])) setHelp(null);
    } catch {
      // The line stays; the user can press again.
    } finally {
      setChecking(false);
    }
  }
  /** One press: install it if it is missing, open its sign-in, wait until it is in, then choose it. */
  async function connect(id: AiId) {
    const ok = await setup.start([id]);
    try {
      const state = await api<AiState>("/api/ai");
      setConnections(state.connections);
      const picked = pickCard(ai, id, state.connections[id]);
      if (ok && "ai" in picked) {
        setHelp(null);
        onChange(picked.ai);
      }
    } catch {
      // The card keeps its word; [다시 확인] reads it again.
    }
  }
  // The chosen card not connected: its help line takes the summary's place, as if it had been pressed.
  const mainHelp = chosenNeedsHelp(ai, conn(ai.main));
  const shown = help ?? (mainHelp && ai.main ? ai.main : null);
  const helped = shown ? pickCard(ai, shown, conn(shown)) : null;
  const tool = shown ? itemOf(setup.state, shown) : null;
  const offer = aiHelp(tool);
  const running = shown && setup.run?.tool === shown ? setup.run : null;
  const failed = shown && setup.error?.tool === shown ? setup.error.text : "";

  return (
    <div className="ep-dialog-sect">
      <h3>🤖 AI</h3>
      <div className="ep-ai-cards" role="radiogroup" aria-label="AI">
        {AIS.map((id) => (
          <button key={id} type="button" role="radio" aria-checked={ai.main === id} className={`ep-ai-card${ai.main === id ? " on" : ""}`}
            onClick={() => press(id)}>
            <strong>{ai.main === id ? "✓ " : ""}{AI_LABEL[id]}</strong>
            <small>{statusWord(conn(id))}</small>
          </button>
        ))}
      </div>
      {shown && helped && "help" in helped && (
        <div className="ep-ai-help">
          <span>{offer?.line ?? helped.help}</span>
          {offer && !running && <button className="ep-btn" type="button" disabled={checking || !!setup.run} onClick={() => void connect(shown)}>{offer.button}</button>}
          {!running && <button className="ep-btn ghost" type="button" disabled={checking || !!setup.run} onClick={() => recheck(shown)}>다시 확인</button>}
          {running && <SetupProgress run={running} item={tool} onStop={setup.stop} />}
          {failed && <small className="ep-warn" role="alert">{failed}</small>}
          {!running && !failed && conn(shown).message && <small className="ep-muted">{conn(shown).message}</small>}
        </div>
      )}
      {!mainHelp && summaryLines(ai).map((line) => <p key={line} className="ep-muted">{line}</p>)}

      <Disclosure title="고급 설정" hint={foldHint(ai)}>
        <div className="ep-ai-rows">
          {(["main", ...PARTS] as Row[]).map((row) => (
            <AiRow key={row} row={row} ai={ai} open={open === row} conn={conn}
              onToggle={() => setOpen(open === row ? null : row)} onChange={onChange} />
          ))}
        </div>
        {hasOverrides(ai) && (
          <button className="ep-link ep-ai-reset" type="button" onClick={() => onChange(resetParts(ai))}>모두 메인 AI로 되돌리기</button>
        )}
      </Disclosure>
    </div>
  );
}

/** One row of the advanced part: its name and what it is set to; opened, its AI, model and effort. */
function AiRow({ row, ai, open, conn, onToggle, onChange }: {
  row: Row; ai: AiBlock; open: boolean; conn: (id: AiId | "") => Connection; onToggle: () => void; onChange: (ai: AiBlock) => void;
}) {
  const part = row === "main" ? null : row;
  const own = part ? ai.parts[part] : { ai: ai.main, model: ai.model, effort: ai.effort };
  const chosen = part ? resolvePart(ai, part).ai : ai.main;
  const c = conn(chosen);
  const set = (patch: { ai?: AiId | ""; model?: string; effort?: string }) =>
    onChange(part ? withPart(ai, part, patch, conn(patch.ai || ai.main)) : { ...ai, model: patch.model ?? ai.model, effort: patch.effort ?? ai.effort });
  const listed = c.models.some((m) => m.id === own.model);
  const note = part === "game" ? gameNote(ai) : null;
  const inUse = effortInUse(ai, row);
  return (
    <div className={`ep-ai-row${open ? " open" : ""}`}>
      <button type="button" className="ep-ai-row-head" aria-expanded={open} onClick={onToggle}>
        <strong>{row === "main" ? "메인 AI" : PART_LABEL[row]}</strong>
        <span className="ep-muted">{rowSummary(ai, row)}</span>
        {part && isHelper(ai, part) && <span className="ep-chip quiet">보조</span>}
        <span className="ep-board-caret" aria-hidden>›</span>
      </button>
      {open && (
        <div className="ep-ai-row-body">
          {part && (
            <div className="ep-ai-pick" role="group" aria-label="AI">
              <span className="ep-ai-name">AI</span>
              <button type="button" className={`ep-chip${!own.ai ? " on" : ""}`} aria-pressed={!own.ai} onClick={() => set({ ai: "" })}>메인 따름</button>
              {AIS.map((id) => {
                const word = statusWord(conn(id));
                const off = ["login", "install", "error"].includes(conn(id).status) && own.ai !== id;
                return (
                  <button key={id} type="button" className={`ep-chip${own.ai === id ? " on" : ""}${off ? " dim" : ""}`} aria-pressed={own.ai === id}
                    disabled={off} title={off ? word : undefined} onClick={() => set({ ai: id })}>
                    {AI_LABEL[id]}{off && word ? ` · ${word}` : ""}
                  </button>
                );
              })}
            </div>
          )}
          {chosen && (
            <>
              <label className="ep-ai-pick">
                <span className="ep-ai-name">모델</span>
                <select value={own.model} onChange={(e) => set({ model: e.target.value })}>
                  <option value="">자동</option>
                  {c.models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
                  {!listed && own.model && <option value={own.model}>{own.model}</option>}
                </select>
                {c.freeModel && (
                  <input aria-label="모델 직접 입력" placeholder="직접 입력" value={listed ? "" : own.model} maxLength={100}
                    onChange={(e) => set({ model: e.target.value.trim() })} />
                )}
              </label>
              <div className="ep-ai-pick" role="group" aria-label="추론 강도">
                <span className="ep-ai-name">추론 강도</span>
                {effortChoices(c).map((e) => (
                  <button key={e} type="button" className={`ep-chip${inUse === e ? " on" : ""}`} aria-pressed={inUse === e}
                    onClick={() => set({ effort: e })}>{EFFORT_LABEL[e] ?? e}</button>
                ))}
                <small className="ep-muted">높을수록 오래 생각해요.</small>
              </div>
            </>
          )}
          {note && <small className="ep-warn">{note}</small>}
        </div>
      )}
    </div>
  );
}
