import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Material, MaterialKind } from "./episodeTypes";
import Dialog from "./ui/Dialog";

const ICON: Record<MaterialKind, string> = { video: "🎬", image: "📷", audio: "🎙" };
const KIND_NAME: Record<MaterialKind, string> = { video: "영상", image: "사진", audio: "녹음" };

export const seconds = (s: number | null) => (s == null ? "" : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`);
const when = (iso: string) => new Date(iso).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });

/** Pick one file from the series' materials folder (newest first), filtered to the kinds this spot accepts. */
export default function MaterialPicker({ seriesId, kinds, title, note, onPick, onClose, onOpenSeries }: {
  seriesId: string; kinds: MaterialKind[]; title: string; note?: string;
  onPick: (m: Material) => void; onClose: () => void; onOpenSeries?: () => void;
}) {
  const [items, setItems] = useState<Material[] | null>(null);
  const [folder, setFolder] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const search = useRef<HTMLInputElement>(null);
  const load = () => {
    setError("");
    api<{ path: string; items: Material[] }>(`/api/series/${encodeURIComponent(seriesId)}/materials`)
      .then((r) => {
        setItems(r.items);
        setFolder(r.path);
      })
      .catch((e) => {
        setItems([]);
        setError((e as Error).message);
      });
  };
  useEffect(load, [seriesId]);
  useEffect(() => {
    search.current?.focus();
  }, []);
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = (items ?? []).filter((m) => kinds.includes(m.kind) && words.every((w) => m.relative.toLowerCase().includes(w)));
  return (
    <Dialog label={title} mood="search" wide onClose={onClose}>
      <div className="ep-row">
        <h2>{title}</h2>
        <span className="ep-spacer" />
        <button className="ep-btn soft" onClick={load}>↻ 새로 고침</button>
      </div>
      {folder && <p className="ep-muted" style={{ overflowWrap: "anywhere" }}>📁 {folder} · {kinds.map((k) => KIND_NAME[k]).join("·")}만 보여요</p>}
      <input ref={search} className="ep-note" placeholder="파일 이름으로 찾기 (예: S2-C1, 엑셀)" value={query} onChange={(e) => setQuery(e.target.value)} />
      {error && (
        <div className="ep-error" role="alert">
          {error} {onOpenSeries && <button className="ep-link" onClick={onOpenSeries}>시리즈 설정 열기</button>}
        </div>
      )}
      <div className="ep-picker-list" role="listbox" aria-label="자료 파일">
        {items === null ? <p className="ep-muted">자료 폴더를 살펴보는 중이에요…</p>
          : !shown.length ? <p className="ep-muted">{items.length ? "맞는 파일이 없어요." : "자료 폴더에 파일이 없어요. 다른 컴퓨터에서 찍은 파일을 넣고 새로 고침을 눌러 주세요."}</p>
          : shown.map((m) => (
            <button key={m.path} role="option" aria-selected={false} className="ep-picker-row" onClick={() => onPick(m)} title={m.path}>
              <span aria-hidden>{ICON[m.kind]}</span>
              <span className="ep-line-text">{m.relative}</span>
              <small className="ep-muted">{seconds(m.duration)}</small>
              <small className="ep-muted">{when(m.modified)}</small>
            </button>
          ))}
      </div>
      <div className="ep-row">
        <span className="ep-muted">{note ?? "파일은 자료 폴더에 그대로 두고 연결만 해요."}</span>
        <span className="ep-spacer" />
        <button className="ep-btn ghost" onClick={onClose}>닫기</button>
      </div>
    </Dialog>
  );
}
