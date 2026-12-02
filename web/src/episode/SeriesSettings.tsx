import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Series, SeriesOverview } from "./episodeTypes";

type Fields = Pick<Series, "name" | "description" | "creatorName" | "materialsPath" | "styleDocPath" | "mediaRoot" | "gameProjectPath" | "obsScene">;
const EMPTY: Fields = { name: "", description: "", creatorName: "하이작", materialsPath: "", styleDocPath: "", mediaRoot: "", gameProjectPath: "", obsScene: "" };

/** Create or edit one series: what it is about, whose lines I record, the materials folder and, optionally, a game. */
export default function SeriesSettings({ series, defaultCreator, onClose, onSaved }: {
  series: Series | null; defaultCreator?: string; onClose: () => void; onSaved: (overview: SeriesOverview) => void;
}) {
  const [fields, setFields] = useState<Fields>(series ? { ...EMPTY, ...series } : { ...EMPTY, creatorName: defaultCreator || EMPTY.creatorName });
  const [gameOpen, setGameOpen] = useState(!!series?.gameProjectPath);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const first = useRef<HTMLInputElement>(null);
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);
  useEffect(() => {
    first.current?.focus();
    const close = (e: KeyboardEvent) => e.key === "Escape" && onCloseRef.current();
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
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
      const body = { ...fields, gameProjectPath: gameOpen ? fields.gameProjectPath : "", obsScene: gameOpen ? fields.obsScene : "" };
      onSaved(series
        ? await api<SeriesOverview>(`/api/series/${encodeURIComponent(series.id)}`, "PUT", body)
        : await api<SeriesOverview>("/api/series", "POST", body));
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
  return (
    <div className="ep-dialog" role="dialog" aria-modal="true" aria-label={series ? "시리즈 설정" : "새 시리즈"}>
      <div className="ep-card">
        <h2 style={{ margin: 0 }}>{series ? "시리즈 설정" : "새 시리즈 만들기"}</h2>
        <p className="ep-muted" style={{ margin: 0 }}>시리즈마다 주제·자료 폴더·말투를 따로 가져요. 게임 연결은 게임을 만드는 시리즈에서만 정해요.</p>
        <label className="ep-field">
          시리즈 이름
          <input ref={first} value={fields.name} maxLength={40} placeholder="예: 중학생 코딩 수업 기록" onChange={set("name")} />
        </label>
        <label className="ep-field">
          무엇을 찍는 시리즈인가요?
          <textarea value={fields.description} maxLength={600} rows={3}
            placeholder="예: 노트북으로 녹화한 수업 화면과 휴대폰으로 찍은 교실 모습으로 매주 한 편씩 수업을 정리해요."
            onChange={set("description")} />
          <small>AI가 주제와 대본을 쓸 때 읽어요.</small>
        </label>
        <label className="ep-field">
          내 이름 (대본 화자)
          <input value={fields.creatorName} maxLength={20} placeholder="하이작" onChange={set("creatorName")} />
          <small>대본에서 [{fields.creatorName || "하이작"}] 아래 줄은 내가 녹음하고, 다른 화자는 TTS로 만들어요.</small>
        </label>
        {pathField("materialsPath", "자료 폴더", "다른 컴퓨터·휴대폰에서 찍은 파일이 들어오는 곳이에요. 구글 드라이브·OneDrive 동기화 폴더나 USB를 골라요. "
          + "파일 이름을 촬영 목록 번호(S2-C1, S2-L3)로 시작하면 한 번에 붙일 수 있어요.", "예: C:\\Users\\나\\Google Drive\\AION 자료",
          () => void pickFolder("materialsPath", "자료 폴더 선택"))}
        {pathField("styleDocPath", "채널 스타일 문서 (선택)", "AI가 대본을 쓸 때 지키는 채널 말투·규칙이에요. .md나 .txt 파일.", "예: D:\\채널\\스타일.md",
          () => void pickDocument())}
        {pathField("mediaRoot", "미디어 폴더 (선택)", "녹화·자동 촬영 파일을 두는 곳이에요. 비우면 앱 데이터 폴더를 써요.", "예: D:\\AION 미디어",
          () => void pickFolder("mediaRoot", "미디어 폴더 선택"))}
        <label className="ep-toggle">
          <input type="checkbox" checked={gameOpen} onChange={(e) => setGameOpen(e.target.checked)} />
          이 시리즈는 유니티 게임을 만들어요 (게임 연결)
        </label>
        {gameOpen && (
          <>
            {pathField("gameProjectPath", "게임 프로젝트 폴더", "Docs/PROJECT_STATUS.md가 있는 게임 폴더예요. 정하면 AI가 게임을 고치고 자동 촬영해요.",
              "예: C:\\Haijak\\Projects\\HaijakSoulslikeHome", () => void pickFolder("gameProjectPath", "게임 프로젝트 폴더 선택"))}
            <label className="ep-field">
              개발 과정 녹화용 OBS 장면
              <input value={fields.obsScene} maxLength={120} placeholder="AION 개발 녹화" onChange={set("obsScene")} />
              <small>AI가 게임을 고칠 때 이 장면으로 바꿔 녹화해요. 개발 과정 컷이 있으면 꼭 정해야 해요.</small>
            </label>
          </>
        )}
        {error && <div className="ep-error" role="alert">{error}</div>}
        <div className="ep-row">
          <span className="ep-spacer" />
          <button className="ep-btn ghost" onClick={onClose}>닫기</button>
          <button className="ep-btn" disabled={saving || !fields.name.trim()} onClick={save}>{saving ? "저장 중…" : series ? "저장" : "만들기"}</button>
        </div>
      </div>
    </div>
  );
}
