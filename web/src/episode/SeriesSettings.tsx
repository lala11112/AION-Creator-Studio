import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Series, SeriesOverview } from "./episodeTypes";
import Dialog from "./ui/Dialog";
import GameKit from "./GameKit";
import { kitOf, kitSaveBody, type KitFields } from "./gameKitRules";
import SeriesAiAsk from "./SeriesAiAsk";
import { KIND_LABELS, PYTHON_LINE, aiAsked, aiDefaultsOf, gameKindOf, seriesSaveBody, type AiDefaults, type GameKind } from "./seriesRules";
import Disclosure from "./ui/Disclosure";

type Fields = Pick<Series, "name" | "description" | "creatorName" | "materialsPath" | "styleDocPath" | "mediaRoot" | "gameProjectPath" | "obsScene">;

/** Settings of one series. What most people need comes first (name, what it is about, the materials folder);
 *  the speaker name, style guide, media folder and game connection wait in a fold, and under a Unity game what the
 *  series brings into it (GameKit). A new series is made in SetupWizard, one question at a time. */
export default function SeriesSettings({ series, settings, onClose, onSaved }: {
  series: Series; settings?: Parameters<typeof aiDefaultsOf>[1]; onClose: () => void; onSaved: (overview: SeriesOverview) => void;
}) {
  const [fields, setFields] = useState<Fields>({ ...series });
  const [kind, setKind] = useState<GameKind>(gameKindOf(series));
  // The filming switch and the chosen Asset Store packages (GameKit); the series' 3D models are saved as they change.
  const [kit, setKit] = useState<KitFields>(() => kitOf(series));
  // What the AI may do by default here. A series never asked keeps following the app's settings until a switch is touched.
  const [ai, setAi] = useState<AiDefaults>(() => aiDefaultsOf(series, settings));
  const [aiTouched, setAiTouched] = useState(aiAsked(series));
  const gameOpen = kind !== "";
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => {
    first.current?.focus();
  }, []);
  const set = (key: keyof Fields) => (e: { target: { value: string } }) => setFields({ ...fields, [key]: e.target.value });
  const desktop = window.aionDesktop;
  async function pickFolder(key: keyof Fields, title: string) {
    const chosen = await desktop?.chooseFolder?.(title);
    if (chosen) setFields((f) => ({ ...f, [key]: chosen }));
  }
  async function pickDocument() {
    const chosen = await desktop?.chooseFile?.("document");
    if (chosen) setFields((f) => ({ ...f, styleDocPath: chosen }));
  }
  async function save() {
    setSaving(true);
    setError("");
    try {
      onSaved(await api<SeriesOverview>(`/api/series/${encodeURIComponent(series.id)}`, "PUT", { ...seriesSaveBody(fields, kind), ...kitSaveBody(kind, kit), ...(aiTouched ? ai : {}) }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  const pathField = (key: keyof Fields, label: string, hint: string, placeholder: string, pick?: () => void) => (
    <div className="ep-field">
      <label htmlFor={`ep-series-${key}`}>{label}</label>
      <div className="ep-row">
        <input id={`ep-series-${key}`} style={{ flex: 1 }} value={fields[key]} placeholder={placeholder} onChange={set(key)} />
        {pick && desktop && <button className="ep-btn ghost" type="button" onClick={pick}>고르기</button>}
      </div>
      <small>{hint}</small>
    </div>
  );
  const extras = [fields.styleDocPath && "스타일 문서", fields.mediaRoot && "미디어 폴더", gameOpen && KIND_LABELS[kind]].filter(Boolean).join(" · ");
  return (
    <Dialog label="시리즈 설정" mood="artist" onClose={onClose}>
      <h2>시리즈 설정</h2>
      <label className="ep-field">
        시리즈 이름
        <input ref={first} value={fields.name} maxLength={40} placeholder="예: 우리 반 코딩 수업" onChange={set("name")} />
      </label>
      <label className="ep-field">
        어떤 내용을 담나요?
        <textarea value={fields.description} maxLength={600} rows={3}
          placeholder="예: 노트북으로 녹화한 수업 화면과 휴대폰으로 찍은 교실 모습으로 매주 한 편씩 정리해요."
          onChange={set("description")} />
        <small>AI가 주제와 대본을 쓸 때 읽어요.</small>
      </label>
      {pathField("materialsPath", "자료 폴더", "다른 컴퓨터·휴대폰에서 찍은 파일이 들어오는 곳이에요. 구글 드라이브·OneDrive 동기화 폴더나 USB를 골라요.",
        "예: C:\\Users\\나\\Google Drive\\AION 자료", () => void pickFolder("materialsPath", "자료 폴더 선택"))}
      <div className="ep-field">
        <span>AI 기본 설정</span>
        <SeriesAiAsk value={ai} kind={kind} onChange={(next) => { setAi(next); setAiTouched(true); }} />
        <small>{aiTouched ? "이 시리즈는 앱 설정보다 여기서 정한 대로 해요." : "아직 정하지 않아서 앱 설정을 따라요. 스위치를 누르면 이 시리즈만의 설정이 돼요."}</small>
      </div>
      <Disclosure title="자세한 설정" hint={extras || "내 이름 · 스타일 문서 · 게임 연결"} open={gameOpen}>
        <label className="ep-field">
          내 이름 (대본 화자)
          <input value={fields.creatorName} maxLength={20} placeholder="하이작" onChange={set("creatorName")} />
          <small>대본에서 [{fields.creatorName || "하이작"}] 아래 줄은 내가 말하고, 다른 이름은 AI 목소리가 읽어요.</small>
        </label>
        {pathField("styleDocPath", "채널 스타일 문서", "AI가 대본을 쓸 때 지키는 말투와 규칙이에요. .md나 .txt 파일.", "예: D:\\채널\\스타일.md",
          () => void pickDocument())}
        {pathField("mediaRoot", "미디어 폴더", "자동 촬영한 파일을 두는 곳이에요. 비우면 앱 데이터 폴더를 써요.", "예: D:\\AION 미디어",
          () => void pickFolder("mediaRoot", "미디어 폴더 선택"))}
        <div className="ep-row" role="radiogroup" aria-label="게임 종류">
          {(["", "python", "unity"] as const).map((k) => (
            <button key={k} type="button" role="radio" aria-checked={kind === k} className={`ep-chip${kind === k ? " on" : ""}`}
              onClick={() => setKind(k)}>{KIND_LABELS[k]}</button>
          ))}
        </div>
        {kind === "python" && <p className="ep-muted">{PYTHON_LINE}</p>}
        {kind === "unity" && (
          <>
            {pathField("gameProjectPath", "게임 프로젝트 폴더", "Docs/PROJECT_STATUS.md가 있는 게임 폴더예요.",
              "예: C:\\Haijak\\Projects\\HaijakSoulslikeHome", () => void pickFolder("gameProjectPath", "게임 프로젝트 폴더 선택"))}
            <label className="ep-field">
              개발 과정 녹화용 OBS 장면
              <input value={fields.obsScene} maxLength={120} placeholder="AION 개발 녹화" onChange={set("obsScene")} />
              <small>AI가 게임을 고칠 때 이 장면으로 바꿔 녹화해요. 비워 두면 OBS 없이 유니티 창만 빨리 감기로 찍어요.</small>
            </label>
            <GameKit seriesId={series.id} kit={kit} onChange={setKit} />
          </>
        )}
      </Disclosure>
      {error && <div className="ep-error" role="alert">{error}</div>}
      <div className="ep-row ep-dialog-actions">
        <span className="ep-spacer" />
        <button className="ep-btn ghost" onClick={onClose}>닫기</button>
        <button className="ep-btn" disabled={saving || !fields.name.trim()} onClick={save}>{saving ? "저장 중…" : "저장"}</button>
      </div>
    </Dialog>
  );
}
