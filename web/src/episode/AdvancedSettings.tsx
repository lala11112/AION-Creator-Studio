import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import type { Settings } from "../types";
import { aiChanged, NO_AI, type AiBlock } from "./aiRules";
import AiSettings from "./AiSettings";
import type { ImageModel, VoiceLine } from "./episodeTypes";
import { usdText } from "./gameKitRules";
import { pictureModel } from "./screenRules";
import Dialog from "./ui/Dialog";
import Disclosure from "./ui/Disclosure";
import { asksVoiceNames, PC_VOICE } from "./voiceRules";

// Folders, the style guide and the OBS scene belong to each series (SeriesSettings); these are app-wide.
export type EpisodeSettings = Settings & {
  previewCheck?: boolean; ttsModel?: string; ttsVoices?: Record<string, string>; obsPasswordSet?: boolean;
  /** Detail folds on every screen start open. */
  expertMode?: boolean;
  /** The AI choice in force (an earlier user's settings without one read as Codex + Claude Code for the game). */
  ai?: AiBlock;
  aiLegacy?: boolean;
  /** AI 꾸미기: an AI picks places for sound effects / screen effects when the MP4 is made. Missing means off. */
  fxSound?: boolean;
  fxScreen?: boolean;
  /** 영상 다듬기 (the YouTube finish): bigger captions, loudness and a thumbnail; under it music, the opening that
   *  shows the result first, the vertical video for Shorts, and the long video's cards (a chapter card before each
   *  scene, the 3D models, a closing card). Missing means on. */
  videoFinish?: boolean;
  videoBgm?: boolean;
  videoHook?: boolean;
  videoShorts?: boolean;
  videoLongform?: boolean;
  /** The picture model that draws a cut's sketch and a 3D model's concept picture; the engine's default
   *  (Nano Banana 3) when none was saved. `imageModels` is what the engine offers (studio/images.py). */
  imageModel?: string;
  imageModels?: ImageModel[];
};

const TTS_MODELS = [
  { id: "fal-ai/minimax/speech-2.8-hd", label: "MiniMax Speech 2.8 HD · 1000자당 $0.10", hint: "예: Patient_Man, Calm_Woman" },
  { id: "elevenlabs/tts/eleven-v4", label: "ElevenLabs v4 · 1000자당 $0.08", hint: "예: Brian, Liam, Charlotte" },
  { id: PC_VOICE, label: "PC 목소리 (무료)", hint: "" },
];

type FalKey = { connected: boolean; last4?: string };

/** Settings for the whole app, kept out of the main flow: how much detail the screens show, the AI voices, and
 *  (folded away) what only a game series needs and the way back to the previous screens. `top` is drawn first
 *  (the series part, SeriesSection). */
export default function AdvancedSettings({ settings, projectId, onClose, onSaved, onOpenLegacy, onOpenSetup, top }: {
  settings: EpisodeSettings; projectId?: string | null; onClose: () => void; onSaved: (s: EpisodeSettings) => void;
  onOpenLegacy?: () => void;
  /** 준비물 챙기기: every program the app needs, with one button to install each. */
  onOpenSetup?: () => void; top?: ReactNode;
}) {
  const [expertMode, setExpertMode] = useState(!!settings.expertMode);
  const [previewCheck, setPreviewCheck] = useState(settings.previewCheck !== false);
  const [fxSound, setFxSound] = useState(settings.fxSound === true);
  const [fxScreen, setFxScreen] = useState(settings.fxScreen === true);
  const [videoFinish, setVideoFinish] = useState(settings.videoFinish !== false);
  const [videoBgm, setVideoBgm] = useState(settings.videoBgm !== false);
  const [videoHook, setVideoHook] = useState(settings.videoHook !== false);
  const [videoShorts, setVideoShorts] = useState(settings.videoShorts !== false);
  const [videoLongform, setVideoLongform] = useState(settings.videoLongform !== false);
  const [ttsModel, setTtsModel] = useState(settings.ttsModel ?? TTS_MODELS[0].id);
  const imageModels = settings.imageModels ?? [];
  const [imageModel, setImageModel] = useState(pictureModel(settings)?.id ?? "");
  const drawer = imageModels.find((m) => m.id === imageModel);
  // One voice per speaker: the open episode's speakers plus any saved before. Mine comes last and is used only
  // when I ask for TTS instead of recording.
  const [voices, setVoices] = useState<Record<string, string>>({ ...(settings.ttsVoices ?? {}) });
  const [speakers, setSpeakers] = useState<string[]>(Object.keys(settings.ttsVoices ?? {}));
  const [me, setMe] = useState("");
  const [falKey, setFalKey] = useState("");
  const [fal, setFal] = useState<FalKey | null>(null);
  const [obsPassword, setObsPassword] = useState("");
  const [obsSet, setObsSet] = useState(!!settings.obsPasswordSet);
  const [error, setError] = useState("");
  const [ai, setAi] = useState<AiBlock>(settings.ai ?? NO_AI);
  useEffect(() => {
    api<FalKey>("/api/fal").then(setFal).catch(() => undefined);
    if (!projectId) return;
    api<{ lines: VoiceLine[] }>(`/api/projects/${encodeURIComponent(projectId)}/voice`)
      .then((v) => {
        const by = (mine: boolean) => v.lines.filter((l) => l.mine === mine).map((l) => l.speaker);
        setMe(by(true)[0] ?? "");
        setSpeakers((known) => [...new Set([...by(false), ...known, ...by(true)])]);
      })
      .catch(() => undefined);
  }, [projectId]);
  // The PC voice uses no voice names, so switching to it needs no warning about them.
  const modelChanged = ttsModel !== PC_VOICE && ttsModel !== (settings.ttsModel ?? TTS_MODELS[0].id) && Object.values(voices).some((v) => v.trim());
  async function save() {
    try {
      const ttsVoices = Object.fromEntries(Object.entries(voices).map(([s, v]) => [s, v.trim()]).filter(([, v]) => v));
      // The AI block is sent only when changed, so an earlier user who never touches it keeps today's AIs.
      const changed = aiChanged(settings.ai ?? NO_AI, ai) ? { ai } : {};
      const picture = imageModel ? { imageModel } : {};
      onSaved(await api<EpisodeSettings>("/api/settings", "PUT", { provider: settings.provider, expertMode, previewCheck, fxSound, fxScreen, videoFinish, videoBgm, videoHook, videoShorts, videoLongform, ttsModel, ttsVoices, ...picture, ...changed }));
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function saveObsPassword() {
    setError("");
    try {
      setObsSet((await api<{ obsPasswordSet: boolean }>("/api/obs/password", "PUT", { password: obsPassword })).obsPasswordSet);
      setObsPassword("");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function saveKey() {
    setError("");
    try {
      setFal(await api<FalKey>("/api/fal/key", "PUT", { key: falKey.trim() }));
      setFalKey("");
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <Dialog label="설정" mood="fixing" onClose={onClose}>
      <h2>설정</h2>
      {top}
      <AiSettings ai={ai} onChange={setAi} />
      {onOpenSetup && (
        <p className="ep-muted">
          필요한 프로그램이 다 있는지 궁금하면 <button className="ep-link" type="button" onClick={onOpenSetup}>준비물 챙기기</button>를 눌러 봐요.
        </p>
      )}
      <p className="ep-muted">앱 전체에 쓰는 설정이에요. 시리즈 설정에서 AI 기본 설정을 정한 시리즈는 아래 꾸미기·다듬기 스위치보다 그쪽을 따라요.</p>

      <label className="ep-toggle">
        <input type="checkbox" autoFocus checked={expertMode} onChange={(e) => setExpertMode(e.target.checked)} />
        <span>세부 조정 항상 펼치기<small>재미 비율, 예상 길이 같은 자세한 항목을 처음부터 보여 줘요. 꺼 두면 필요할 때만 펼쳐요.</small></span>
      </label>

      <div className="ep-fx-panel">
        <h3>AI 꾸미기</h3>
        <p className="ep-muted">처음엔 꺼져 있어요. 켜면 영상을 만들 때 AI가 골라 넣어요.</p>
        <label className="ep-toggle ep-switch">
          <input type="checkbox" role="switch" checked={fxSound} onChange={(e) => setFxSound(e.target.checked)} />
          <span>효과음 넣기<small>알맞은 자리에 저작권 없는 효과음을 넣어요.</small></span>
        </label>
        <label className="ep-toggle ep-switch">
          <input type="checkbox" role="switch" checked={fxScreen} onChange={(e) => setFxScreen(e.target.checked)} />
          <span>화면 효과 넣기<small>페이드, 장면 전환, 줌, 튀어나오는 글자를 넣어요.</small></span>
        </label>
      </div>

      <div className="ep-fx-panel mint">
        <h3>영상 다듬기</h3>
        <p className="ep-muted">처음부터 켜져 있어요. 유튜브에 바로 올릴 수 있게 영상을 만들 때 같이 해 줘요.</p>
        <label className="ep-toggle ep-switch">
          <input type="checkbox" role="switch" checked={videoFinish} onChange={(e) => setVideoFinish(e.target.checked)} />
          <span>유튜브용으로 다듬기<small>자막을 크고 굵게, 소리를 유튜브 크기에 맞추고, 썸네일을 만들어요.</small></span>
        </label>
        {videoFinish && (
          <>
            <label className="ep-toggle ep-switch">
              <input type="checkbox" role="switch" checked={videoBgm} onChange={(e) => setVideoBgm(e.target.checked)} />
              <span>배경 음악 넣기<small>앱에 들어 있는 음악을 분위기에 맞춰 골라, 목소리보다 작게 깔아요.</small></span>
            </label>
            <label className="ep-toggle ep-switch">
              <input type="checkbox" role="switch" checked={videoHook} onChange={(e) => setVideoHook(e.target.checked)} />
              <span>결과 먼저 보여 주기<small>완성된 장면 2초와 큰 글자로 영상을 시작해요.</small></span>
            </label>
            <label className="ep-toggle ep-switch">
              <input type="checkbox" role="switch" checked={videoShorts} onChange={(e) => setVideoShorts(e.target.checked)} />
              <span>쇼츠용 세로 영상도 만들기<small>같은 내용을 세로 화면으로 한 편 더 만들어요. 그만큼 시간이 더 걸려요.</small></span>
            </label>
            <label className="ep-toggle ep-switch">
              <input type="checkbox" role="switch" checked={videoLongform} onChange={(e) => setVideoLongform(e.target.checked)} />
              <span>긴 영상답게 꾸미기<small>장면이 3개 이상이면 첫머리에 예고 컷을, 장면마다 표지를 넣고 3D 모델 소개와 마무리 카드를 붙여요. 음악을 알아서 고르게 두면 흐름에 맞춰 바뀌고, 유튜브 챕터도 써 줘요.</small></span>
            </label>
          </>
        )}
      </div>

      {imageModels.length > 0 && (
        <div className="ep-dialog-sect">
          <h3>🎨 그림 모델</h3>
          <label className="ep-field">
            그림을 그리는 AI
            <select value={imageModel} onChange={(e) => setImageModel(e.target.value)}>
              {imageModels.map((m) => (
                <option key={m.id} value={m.id}>{m.name} ({m.maker}) · 한 장 {usdText(m.usd)}{m.default ? " · 기본" : ""}</option>
              ))}
            </select>
            {drawer && <small className="ep-muted">{drawer.note}</small>}
          </label>
          <small className="ep-muted">대사 옆 화면 그림과 3D 모델의 컨셉 그림을 이 모델로 그려요. fal.ai 키가 있어야 하고, 누를 때마다 값을 먼저 보여 줘요.</small>
        </div>
      )}

      <div className="ep-dialog-sect">
        <h3>🤖 AI 목소리 (TTS)</h3>
        <label className="ep-field">
          목소리 모델
          <select value={ttsModel} onChange={(e) => setTtsModel(e.target.value)}>
            {TTS_MODELS.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
          {modelChanged && <small className="ep-warn">목소리 이름은 모델마다 달라요. 아래 이름이 바꾼 모델의 목소리인지 확인해 주세요.</small>}
        </label>
        {!asksVoiceNames(ttsModel) ? null : speakers.length ? (
          <div className="ep-voices">
            {speakers.map((s) => (
              <label className="ep-field" key={s}>
                {s} 목소리
                <input value={voices[s] ?? ""} placeholder={TTS_MODELS.find((m) => m.id === ttsModel)?.hint}
                  onChange={(e) => setVoices({ ...voices, [s]: e.target.value })} />
                {s === me && <small className="ep-muted">내 대사를 녹음 대신 TTS로 만들 때만 써요</small>}
              </label>
            ))}
          </div>
        ) : <small className="ep-muted">대본에 내가 아닌 이름([해설] 같은)이 나오면 여기서 그 목소리를 골라요.</small>}
        <div className="ep-field">
          <label htmlFor="ep-fal-key">fal.ai 키</label>
          <div className="ep-row">
            <input id="ep-fal-key" type="password" autoComplete="off" style={{ flex: 1 }} value={falKey}
              placeholder={fal?.connected ? `연결됨 · 끝자리 ${fal.last4 ?? ""}` : "fal.ai 대시보드에서 만든 API 키"}
              onChange={(e) => setFalKey(e.target.value)} />
            <button className="ep-btn ghost" disabled={!falKey.trim()} onClick={saveKey}>키 저장</button>
          </div>
          <small>AI 목소리, 그림, 글로 만드는 3D 모델에 필요해요. 키는 이 PC의 Windows 보안 저장소에만 보관돼요.</small>
        </div>
      </div>

      <Disclosure title="게임 시리즈 전용" hint="OBS 비밀번호 · 미리보기 확인" open={obsSet}>
        <div className="ep-field">
          <label htmlFor="ep-obs-password">OBS 웹소켓 비밀번호</label>
          <div className="ep-row">
            <input id="ep-obs-password" type="password" autoComplete="off" style={{ flex: 1 }} value={obsPassword}
              placeholder={obsSet ? "저장됨 · 바꾸려면 새로 입력" : "OBS › 도구 › WebSocket 서버 설정의 서버 비밀번호"}
              onChange={(e) => setObsPassword(e.target.value)} />
            <button className="ep-btn ghost" disabled={!obsPassword} onClick={saveObsPassword}>비밀번호 저장</button>
          </div>
          <small>OBS의 웹소켓 인증은 켜 둔 채로 쓰세요. 비밀번호는 이 PC의 Windows 보안 저장소에만 보관돼요.</small>
        </div>
        <label className="ep-toggle">
          <input type="checkbox" checked={previewCheck} onChange={(e) => setPreviewCheck(e.target.checked)} />
          <span>장면마다 6초 미리보기를 보고 정하기</span>
        </label>
      </Disclosure>

      {error && <div className="ep-error" role="alert">{error}</div>}
      <div className="ep-row ep-dialog-actions">
        <a href="?legacy=1" className="ep-link" onClick={(e) => {
          if (!onOpenLegacy) return;
          e.preventDefault();
          onOpenLegacy();
        }}>이전 화면 열기</a>
        <span className="ep-spacer" />
        <button className="ep-btn ghost" onClick={onClose}>닫기</button>
        <button className="ep-btn" onClick={save}>저장</button>
      </div>
    </Dialog>
  );
}
