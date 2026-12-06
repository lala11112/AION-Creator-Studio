import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Step } from "./episodeTypes";
import "./manual.css";
import { chapterAt, isLast, MANUAL_COPY, pageLabel, pageUrl, parseIndex, startPage, turn, type ManualIndex } from "./manualRules";

/** The usage guide, one page picture at a time, over the whole window. The screen under it stays as it is. */
export default function ManualSheet({ step, onClose }: { step: Step; onClose: () => void }) {
  const [index, setIndex] = useState<ManualIndex | null>(null);
  const [missing, setMissing] = useState(false);
  const [page, setPage] = useState(1);
  const [broken, setBroken] = useState<number | null>(null);
  const [pdfFailed, setPdfFailed] = useState(false);
  const primary = useRef<HTMLButtonElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  // Read when it opens; the props stay current for the keys without listening again.
  const live = useRef({ index, page, onClose });
  live.current = { index, page, onClose };

  useEffect(() => {
    let gone = false;
    fetch("/guide/index.json")
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
      .then((raw) => {
        if (gone) return;
        const parsed = parseIndex(raw);
        if (!parsed) return setMissing(true);
        setIndex(parsed);
        setPage(startPage(parsed, step));
      });
    return () => {
      gone = true;
    };
  }, []);   // each opening starts at the step it was opened from

  // While open, ← → Esc are the guide's alone: stopped at the window before the screen behind sees them.
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => {
      // Tab stays inside the sheet: the screen under it must not get a press while it is covered.
      if (e.key === "Tab") {
        const own = [...(sheet.current?.querySelectorAll<HTMLElement>("button:not(:disabled), a[href]") ?? [])];
        if (!own.length) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        const at = own.indexOf(document.activeElement as HTMLElement);
        const next = at < 0 ? 0 : (at + (e.shiftKey ? -1 : 1) + own.length) % own.length;
        own[next].focus();
        return;
      }
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight" && e.key !== "Escape") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      const { index: ix, page: now, onClose: close } = live.current;
      if (e.key === "Escape") return close();
      if (ix && !e.isComposing) setPage(turn(ix, now, e.key === "ArrowRight" ? 1 : -1));
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      back?.focus();
    };
  }, []);

  const ready = !!index || missing;
  useEffect(() => {
    if (ready) primary.current?.focus();
  }, [ready]);

  useEffect(() => {
    if (index && !isLast(index, page)) new Image().src = pageUrl(index, page + 1);
  }, [index, page]);

  const openPdf = () => {
    setPdfFailed(false);
    api("/api/manual/open", "POST", {}).catch(() => setPdfFailed(true));
  };
  const pdfLine = pdfFailed && <span className="ep-manual-pdf-failed" role="alert">{MANUAL_COPY.pdfFailed}</span>;
  const pageBroken = !!index && broken === page;
  const failed = missing || pageBroken;
  const last = !!index && isLast(index, page);
  const here = index ? chapterAt(index, page) : "";

  return (
    <div ref={sheet} className="ep-manual" role="dialog" aria-modal="true" aria-label={MANUAL_COPY.title}>
      <div className="ep-manual-top">
        <strong className="ep-manual-title">{MANUAL_COPY.title}</strong>
        <nav className="ep-manual-chapters">
          {index?.chapters.map((c) => (
            <button key={c.key} className={`ep-chip${c.key === here ? " on" : ""}`} aria-current={c.key === here ? "true" : undefined}
              onClick={() => setPage(c.page)}>{c.label}</button>
          ))}
        </nav>
        {!failed && <button className="ep-link" onClick={openPdf}>{MANUAL_COPY.pdf}</button>}
        {!failed && pdfLine}
        <button className="ep-btn ghost" onClick={onClose}>{MANUAL_COPY.close}</button>
      </div>
      <div className="ep-manual-page">
        {failed ? (
          <div className="ep-manual-failed">
            <p>{MANUAL_COPY.failed}</p>
            <button ref={missing ? primary : undefined} className={missing ? "ep-btn" : "ep-btn ghost"} onClick={openPdf}>{MANUAL_COPY.pdf}</button>
            {pdfLine}
          </div>
        ) : index && (
          <img key={page} src={pageUrl(index, page)} alt={index.pages[page - 1].title} onError={() => setBroken(page)} />
        )}
      </div>
      {index && (
        <div className="ep-manual-bottom">
          <button className="ep-btn ghost" disabled={page <= 1} onClick={() => setPage(turn(index, page, -1))}>{MANUAL_COPY.prev}</button>
          <span className="ep-manual-count">{pageLabel(index, page)}</span>
          <button ref={primary} className="ep-btn" onClick={last ? onClose : () => setPage(turn(index, page, 1))}>
            {last ? MANUAL_COPY.close : MANUAL_COPY.next}
          </button>
        </div>
      )}
    </div>
  );
}
