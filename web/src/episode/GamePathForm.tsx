import { useState } from "react";
import type { HomeHook } from "./episodeTypes";

/** Without the desktop's folder picker (a browser) the game folder is typed in. */
export default function GamePathForm({ h }: { h: HomeHook }) {
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form className="ep-tvhome-path" onSubmit={(e) => {
      e.preventDefault();
      if (busy || !path.trim()) return;
      setBusy(true);
      void h.connect(path.trim()).finally(() => setBusy(false));
    }}>
      <input className="ep-wizard-input" autoFocus aria-label="게임 폴더 경로" value={path}
        placeholder="게임 폴더 경로를 붙여 넣어요 (예: D:\게임\내게임)" onChange={(e) => setPath(e.target.value)} />
      <button className="ep-btn ghost" disabled={busy || !path.trim()}>연결</button>
    </form>
  );
}
