import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Settings } from "../types";

type Paths = { gameProjectPath: string; styleDocPath: string; mediaRoot: string; obsScene: string };
export type EpisodeSettings = Settings & Partial<Paths> & { previewCheck?: boolean; ttsModel?: string; ttsVoices?: Record<string, string> };

const TTS_MODELS = [
  { id: "fal-ai/minimax/speech-2.8-hd", label: "MiniMax Speech 2.8 HD · 1000자당 $0.10", hint: "예: Patient_Man, Calm_Woman" },
  { id: "elevenlabs/tts/eleven-v4", label: "ElevenLabs v4 · 1000자당 $0.08", hint: "예: Brian, Liam, Charlotte" },
];

const FIELDS: { key: keyof Paths; label: string; hint: string; example: string }[] = [
  { key: "gameProjectPath", label: "게임 프로젝트 폴더", hint: "Docs/PROJECT_STATUS.md가 있는 시리즈 게임 폴더", example: "C:\\Users\\a0102\\Documents\\Haijak\\Projects\\HaijakSoulslikeHome" },
  { key: "styleDocPath", label: "채널 스타일 문서", hint: "AI가 대본을 쓸 때 지키는 채널 기준", example: "C:\\Users\\a0102\\Documents\\Haijak\\Projects\\HaijakYoutube\\docs\\HAIJAK_VIDEO_STYLE_LEARNING.md" },
  { key: "mediaRoot", label: "미디어 폴더", hint: "녹화·녹음·완성 영상을 두는 곳", example: "D:\\HaijakMedia\\Projects\\HaijakSoulslikeHome" },
  { key: "obsScene", label: "개발 과정 녹화용 OBS 장면", hint: "AI가 게임을 고칠 때 이 장면으로 바꿔 녹화하고 끝나면 원래 장면으로 돌려요. 개발 과정 컷이 있으면 꼭 정해야 해요", example: "AION 개발 녹화" },
];

/** Advanced settings: connection paths and the way back to the previous screens. Hidden from the main flow. */
export default function AdvancedSettings({ settings, onClose, onSaved }: { settings: EpisodeSettings; onClose: () => void; onSaved: (s: EpisodeSettings) => void }) {
  const [paths, setPaths] = useState<Paths>({
    gameProjectPath: settings.gameProjectPath ?? "",
    styleDocPath: settings.styleDocPath ?? "",
    mediaRoot: settings.mediaRoot ?? "",
    obsScene: settings.obsScene ?? "",
  });
  const [previewCheck, setPreviewCheck] = useState(settings.previewCheck !== false);
  const [ttsModel, setTtsModel] = useState(settings.ttsModel ?? TTS_MODELS[0].id);
  const [claudeVoice, setClaudeVoice] = useState(settings.ttsVoices?.Claude ?? "");
  const [error, setError] = useState("");
  const first = useRef<HTMLInputElement>(null);
  // The parent passes a new onClose on every render; keyed on it, a background reload would pull focus back here.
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
  async function save() {
    try {
      const ttsVoices = { ...(settings.ttsVoices ?? {}) };
      if (claudeVoice.trim()) ttsVoices.Claude = claudeVoice.trim();
      else delete ttsVoices.Claude;
      onSaved(await api<EpisodeSettings>("/api/settings", "PUT", { provider: settings.provider, ...paths, previewCheck, ttsModel, ttsVoices }));
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <div className="ep-dialog" role="dialog" aria-modal="true" aria-label="고급 설정">
      <div className="ep-card">
        <h2 style={{ margin: 0 }}>고급 설정</h2>
        <p className="ep-muted" style={{ margin: 0 }}>처음 한 번만 정하면 돼요. 비워 두면 그 기능만 쉬어요.</p>
        {FIELDS.map((f, i) => (
          <label className="ep-field" key={f.key}>
            {f.label}
            <input ref={i === 0 ? first : undefined} value={paths[f.key]} placeholder={f.example} onChange={(e) => setPaths({ ...paths, [f.key]: e.target.value })} />
            <small>{f.hint}</small>
          </label>
        ))}
        <label className="ep-toggle">
          <input type="checkbox" checked={previewCheck} onChange={(e) => setPreviewCheck(e.target.checked)} />
          장면마다 6초 미리보기를 보고 정하기
        </label>
        <div className="ep-row">
          <label className="ep-field" style={{ flex: 1 }}>
            캐릭터 TTS 모델
            <select value={ttsModel} onChange={(e) => setTtsModel(e.target.value)}>
              {TTS_MODELS.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
          </label>
          <label className="ep-field" style={{ flex: 1 }}>
            Claude 목소리
            <input value={claudeVoice} placeholder={TTS_MODELS.find((m) => m.id === ttsModel)?.hint} onChange={(e) => setClaudeVoice(e.target.value)} />
          </label>
        </div>
        {error && <div className="ep-error" role="alert">{error}</div>}
        <div className="ep-row">
          <a href="?legacy=1" className="ep-muted">이전 화면 열기(AI 연결·기획 문서·세부 수치)</a>
          <span className="ep-spacer" />
          <button className="ep-btn ghost" onClick={onClose}>닫기</button>
          <button className="ep-btn" onClick={save}>저장</button>
        </div>
      </div>
    </div>
  );
}
