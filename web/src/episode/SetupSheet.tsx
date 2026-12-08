import { useEffect, useRef } from "react";
import { openExternal } from "../connectionRules";
import { play } from "../stage/kit";
import {
  SETUP_COPY, allReady, extraHint, groups, itemOf, rowAction, runLine, statusWord, todo,
  type SetupItem, type SetupRun, type SetupState,
} from "./setupRules";
import { celebrate } from "./ui/Confetti";
import Dialog from "./ui/Dialog";
import Disclosure from "./ui/Disclosure";
import { useSetup, type Setup } from "./useSetup";

/** What is running now for one tool: the install's bar, or the wait for a sign-in. */
export function SetupProgress({ run, item, onStop }: { run: SetupRun; item: SetupItem | null; onStop: () => void }) {
  const percent = Math.round(Math.max(0, Math.min(1, run.fraction)) * 100);
  return (
    <div className={`ep-setup-run ${run.phase}`} role="status">
      {run.phase === "install" ? (
        <span className="ep-setup-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
          <span style={{ width: `${Math.max(6, percent)}%` }} />
        </span>
      ) : <span className="ep-setup-wait" aria-hidden><i /><i /><i /></span>}
      <span className="ep-setup-line">{runLine(run, item)}</span>
      <button className="ep-link" type="button" onClick={onStop}>{run.phase === "install" ? "설치 멈추기" : "그만 기다리기"}</button>
    </div>
  );
}

function Row({ item, setup }: { item: SetupItem; setup: Setup }) {
  const running = setup.run?.tool === item.id ? setup.run : null;
  const action = rowAction(item);
  const failed = setup.error?.tool === item.id ? setup.error.text : "";
  return (
    <li className={`ep-setup-row ${running ? "running" : item.status}`}>
      <span className="ep-setup-mark" aria-hidden>{item.status === "ready" ? "✓" : running ? "…" : "!"}</span>
      <span className="ep-setup-name">
        <strong>{item.label}</strong>
        <small>{item.why}</small>
      </span>
      {!running && <span className={`ep-chip ${item.status === "ready" ? "status-done" : item.status === "unchecked" ? "quiet" : "bad"}`}>{statusWord(item)}</span>}
      {!running && action && (
        <button className="ep-btn ghost" type="button" disabled={!!setup.run || setup.looking} onClick={() => void setup.start([item.id])}>{action.label}</button>
      )}
      {running && <SetupProgress run={running} item={item} onStop={setup.stop} />}
      {failed && (
        <p className="ep-setup-fail" role="alert">
          <span>{failed}</span>
          <button className="ep-link" type="button" onClick={() => void openExternal(item.page).catch(() => undefined)}>{SETUP_COPY.byHand}</button>
        </p>
      )}
    </li>
  );
}

/** 준비물 챙기기: every program this app needs with one button each, and one strong button that does all that is
 *  missing in a row. Opening it looks again at everything. `onState` hears each answer (the lobby's line follows). */
export default function SetupSheet({ onClose, onState }: { onClose: () => void; onState?: (state: SetupState) => void }) {
  const setup = useSetup(onState);
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current) return;
    opened.current = true;
    void setup.look();
    // Asked once when the screen opens (`look` is a new function on every render).
  }, []);
  const { state, run } = setup;
  const rows = groups(state);
  const left = todo(state);
  const done = allReady(state);
  const adopted = setup.adopted ? itemOf(state, setup.adopted) : null;
  /** The strong button: everything that is missing, one after another; confetti when all of it is there. */
  async function all() {
    play("click");
    if (await setup.start(left)) {
      play("success");
      celebrate("tada");
    }
  }
  return (
    <Dialog label={SETUP_COPY.title} mood={done ? "tada" : run ? "fixing" : "check"} onClose={onClose}>
      <h2>{SETUP_COPY.title}</h2>
      <p className="ep-muted">{SETUP_COPY.lead}</p>
      {!state && <p className="ep-muted" role="status">{setup.error?.text || "준비물을 살펴보는 중…"}</p>}
      {state && done && <p className="ep-setup-done" role="status">{SETUP_COPY.done}</p>}
      {adopted && <p className="ep-muted" role="status">쓸 AI를 {adopted.label}로 정했어요. 설정에서 언제든 바꿀 수 있어요.</p>}
      {state && left.length > 0 && (
        <button className="ep-btn big cta" type="button" autoFocus disabled={!!run || setup.looking} onClick={() => void all()}>{SETUP_COPY.all}</button>
      )}
      {setup.error && !setup.error.tool && state && <div className="ep-error" role="alert">{setup.error.text}</div>}
      <ul className="ep-setup-list">
        {rows.needed.map((item) => <Row key={item.id} item={item} setup={setup} />)}
      </ul>
      {rows.extra.length > 0 && (
        <Disclosure title={SETUP_COPY.extra} hint={extraHint(state)}>
          <ul className="ep-setup-list">
            {rows.extra.map((item) => <Row key={item.id} item={item} setup={setup} />)}
          </ul>
        </Disclosure>
      )}
      <small className="ep-muted">{SETUP_COPY.terms}</small>
      <div className="ep-row ep-dialog-actions">
        <button className="ep-link" type="button" disabled={!!run || setup.looking} onClick={() => void setup.look()}>{setup.looking ? "확인하는 중…" : "다시 확인"}</button>
        <span className="ep-spacer" />
        <button className={`ep-btn${done ? "" : " ghost"}`} type="button" onClick={onClose}>{done ? "좋아요" : "닫기"}</button>
      </div>
    </Dialog>
  );
}
