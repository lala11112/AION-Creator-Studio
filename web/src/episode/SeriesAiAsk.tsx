import { useState } from "react";
import { api } from "../api";
import type { Series, SeriesOverview } from "./episodeTypes";
import { AI_ASKS, aiDefaultsOf, gameKindOf, type AiDefaults, type GameKind } from "./seriesRules";
import Dialog from "./ui/Dialog";
import "./prep.css";

/** What the AI may do by default in one series: asked when the series is made, changed later in its settings.
 *  Nothing here spends money or connects anything; a fal.ai key is typed by the user in the app's settings. */
export default function SeriesAiAsk({ value, onChange, kind }: { value: AiDefaults; onChange: (next: AiDefaults) => void; kind: GameKind }) {
  return (
    <div className="ep-aiask" role="group" aria-label="AI 기본 설정">
      {AI_ASKS.filter((ask) => !ask.only || ask.only.includes(kind)).map((ask) => (
        <label key={ask.key} className="ep-toggle ep-switch">
          <input type="checkbox" role="switch" checked={value[ask.key]} onChange={(e) => onChange({ ...value, [ask.key]: e.target.checked })} />
          <span>{ask.icon} {ask.label}<small>{value[ask.key] ? ask.on : ask.off}</small></span>
        </label>
      ))}
    </div>
  );
}

/** The same question for a series that was never asked: one made from the lobby (a connected or new Unity game). */
export function SeriesAiDialog({ series, settings, onClose, onSaved }: {
  series: Series; settings: Parameters<typeof aiDefaultsOf>[1]; onClose: () => void; onSaved: (overview: SeriesOverview) => void;
}) {
  const [value, setValue] = useState<AiDefaults>(() => aiDefaultsOf(series, settings));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setSaving(true);
    setError("");
    try {
      onSaved(await api<SeriesOverview>(`/api/series/${encodeURIComponent(series.id)}`, "PUT", value));
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }
  return (
    <Dialog label="AI 기본 설정" mood="pointing" onClose={onClose}>
      <h2>«{series.name}»에서 AI를 어떻게 쓸까요?</h2>
      <p className="ep-muted">이 시리즈의 기본 설정이 돼요. 시리즈 설정에서 언제든 바꿀 수 있어요.</p>
      <SeriesAiAsk value={value} onChange={setValue} kind={gameKindOf(series)} />
      {value.useFal && gameKindOf(series) === "unity" && <p className="ep-kit-note">fal.ai 키는 설정에서 직접 넣어요. 키가 없으면 기본 도형과 무료 소리로 만들어요.</p>}
      {error && <div className="ep-error" role="alert">{error}</div>}
      <div className="ep-row ep-dialog-actions">
        <span className="ep-spacer" />
        <button className="ep-btn ghost" onClick={onClose}>나중에</button>
        <button className="ep-btn" disabled={saving} onClick={() => void save()}>{saving ? "저장 중…" : "이대로 시작하기"}</button>
      </div>
    </Dialog>
  );
}
