import type { Series, SeriesState } from "./episodeTypes";
import { BUTTON, PY_COPY } from "./homeRules";
import { seriesIcon } from "./seriesRules";

/** Everything about series, at the top of the settings dialog: what needs a look, which series is in use, and the
 *  three things one can do about series. The caller closes the dialog before it acts. */
export default function SeriesSection({ series, current, warnings, onSwitch, onEdit, onConnectGame, onNewPlain, onNewPython }: {
  series: SeriesState; current: Series | null; warnings: string[];
  onSwitch: (id: string) => void; onEdit: (series: Series) => void; onConnectGame: () => void; onNewPlain: () => void;
  onNewPython: () => void;
}) {
  return (
    <section className="ep-series-sect" aria-label="시리즈">
      {current && warnings.length > 0 && (
        <ul className="ep-warnlist" aria-label="확인할 것">
          {warnings.map((w) => (
            <li key={w}><span>{w}</span><button className="ep-link" onClick={() => onEdit(current)}>이 시리즈 설정</button></li>
          ))}
        </ul>
      )}
      <h3>시리즈</h3>
      {series.items.length > 0 && (
        <div className="ep-row" role="group" aria-label="시리즈 바꾸기">
          {series.items.map((s) => (
            <button key={s.id} className={`ep-chip${s.id === current?.id ? " on" : ""}`} aria-pressed={s.id === current?.id}
              onClick={() => s.id !== current?.id && onSwitch(s.id)}>{seriesIcon(s)} {s.name}{s.id === current?.id && " ✓"}</button>
          ))}
        </div>
      )}
      <div className="ep-row">
        {current && <button className="ep-btn ghost" onClick={() => onEdit(current)}>이 시리즈 설정</button>}
        {/* With no game connected yet this is the home button's own action, so it carries the same name. */}
        <button className="ep-btn ghost" onClick={onConnectGame}>{series.items.some((s) => s.gameProjectPath) ? "다른 게임 연결하기" : BUTTON.connect}</button>
        <button className="ep-btn ghost" onClick={onNewPlain}>게임 없이 시리즈 만들기</button>
        <button className="ep-btn ghost" onClick={onNewPython}>{PY_COPY.settings}</button>
      </div>
    </section>
  );
}
