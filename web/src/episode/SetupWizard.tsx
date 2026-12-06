import { useState, type CSSProperties } from "react";
import { api } from "../api";
import type { SeriesOverview } from "./episodeTypes";
import type { Mood } from "./Mascot";
import Bubble from "./ui/Bubble";
import { Arrow, MascotScene } from "./ui/StepHero";

/** Starting points: a name and a first description to edit, so nobody faces an empty box. */
const KINDS = [
  { icon: "📚", label: "수업·강의", name: "수업 기록", description: "수업 화면과 교실 모습을 담아 한 편씩 정리해요." },
  { icon: "🧳", label: "브이로그", name: "브이로그", description: "일상과 여행에서 찍은 영상으로 이야기를 만들어요." },
  { icon: "💻", label: "따라 하기", name: "따라 하기 튜토리얼", description: "화면 녹화로 프로그램 쓰는 법을 차근차근 알려 줘요." },
  { icon: "🛍", label: "제품 소개", name: "제품 소개", description: "제품을 쓰는 모습과 화면으로 좋은 점을 보여 줘요." },
  { icon: "🎮", label: "게임 개발", name: "게임 개발 일지", description: "게임을 만드는 과정을 화면 녹화로 기록해요." },
];

const ASKS: { mood: Mood; title: string; say: string; tone: [string, string] }[] = [
  { mood: "hello", title: "어떤 영상을 만들까요?", say: "시리즈 이름을 지어 주세요. 아래에서 골라도 돼요.", tone: ["var(--sun)", "var(--sun-soft)"] },
  { mood: "writing", title: "어떤 내용을 담나요?", say: "한두 문장이면 돼요. AI가 이걸 읽고 주제를 골라요.", tone: ["var(--pink)", "var(--pink-soft)"] },
  { mood: "folder", title: "찍은 파일은 어디에 모으나요?", say: "다른 컴퓨터나 휴대폰에서 찍은 파일이 들어오는 폴더예요. 나중에 정해도 돼요.", tone: ["var(--sky)", "var(--sky-soft)"] },
];

/** A simple Python game series: its name and what the game is. Nothing is filmed elsewhere, so no folder question. */
const PY_ASKS: typeof ASKS = [
  { ...ASKS[0], title: "어떤 게임을 만들까요?", say: "게임 이름을 지어 주세요." },
  { ...ASKS[1], title: "어떤 게임인가요?", say: "한두 문장이면 돼요. AI가 이걸 읽고 게임을 만들어요." },
];

/** Making a series, one question per screen: its name, what it is about, where recorded files arrive.
 *  Everything else (speaker name, style guide, game connection) waits in the series settings. With
 *  kind="python" it makes a simple Python game series instead; the examples, which would pick another kind, hide. */
export default function SetupWizard({ first, defaultCreator, kind, onClose, onCreated }: {
  first: boolean; defaultCreator?: string; kind?: "python"; onClose: () => void; onCreated: (overview: SeriesOverview, name: string) => void;
}) {
  const [step, setStep] = useState(0);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [materialsPath, setMaterialsPath] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const desktop = window.aionDesktop;
  const python = kind === "python";
  const asks = python ? PY_ASKS : ASKS;
  const ask = asks[step];
  const last = step === asks.length - 1;

  async function pickFolder() {
    const chosen = await desktop?.chooseFolder?.("자료 폴더 선택");
    if (chosen) setMaterialsPath(chosen);
  }
  async function create() {
    setSaving(true);
    setError("");
    try {
      const body = { name, description, materialsPath: materialsPath.trim(), ...(defaultCreator ? { creatorName: defaultCreator } : {}),
        ...(python ? { gameKind: "python" } : {}) };
      onCreated(await api<SeriesOverview>("/api/series", "POST", body), name.trim());
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }
  const next = () => {
    setError("");
    if (last) void create();
    else setStep(step + 1);
  };
  const label = saving ? "만드는 중…" : step === 0 ? "다음" : python ? "시작하기" : step === 1 ? (description.trim() ? "다음" : "건너뛰기")
    : materialsPath.trim() ? "이 폴더로 시작하기" : "폴더는 나중에 · 시작하기";
  return (
    <main className="ep-wizard" style={{ "--tone": ask.tone[0], "--tone-soft": ask.tone[1] } as CSSProperties}>
      <form className="ep-card ep-wizard-card" aria-label="시리즈 만들기" onSubmit={(e) => {
        e.preventDefault();
        if (!saving && (step > 0 || name.trim())) next();
      }}>
        <div className="ep-wizard-top">
          <ol className="ep-pips" aria-label={`${asks.length}단계 중 ${step + 1}단계`}>
            {asks.map((a, i) => <li key={a.title} className={i === step ? "on" : i < step ? "done" : ""} />)}
          </ol>
          <span className="ep-spacer" />
          <button type="button" className="ep-btn soft" onClick={onClose}>{first ? "처음으로" : "닫기"}</button>
        </div>
        <div className="ep-wizard-ask" key={`ask-${step}`}>
          <MascotScene mood={ask.mood} size={104} />
          <div>
            <h1>{ask.title}</h1>
            <Bubble text={ask.say} />
          </div>
        </div>
        <div className="ep-wizard-body" key={`body-${step}`}>
          {step === 0 && (
            <>
              <input className="ep-wizard-input" autoFocus aria-label="시리즈 이름" value={name} maxLength={40}
                placeholder={python ? "예: 별 모으기 점프 게임" : "예: 우리 반 코딩 수업"} onChange={(e) => setName(e.target.value)} />
              {!python && <div className="ep-kinds" role="group" aria-label="예시에서 고르기">
                {KINDS.map((k) => (
                  <button type="button" key={k.label} className={`ep-chip${name === k.name ? " on" : ""}`} aria-pressed={name === k.name}
                    onClick={() => {
                      setName(k.name);
                      setDescription(k.description);
                    }}>
                    {k.icon} {k.label}
                  </button>
                ))}
              </div>}
            </>
          )}
          {step === 1 && (
            <textarea className="ep-wizard-input" autoFocus aria-label="시리즈 소개" value={description} maxLength={600}
              placeholder={python ? "예: 방향키로 움직이고 스페이스로 점프해서 별을 모아요."
                : "예: 노트북으로 녹화한 수업 화면과 휴대폰으로 찍은 교실 모습으로 매주 한 편씩 정리해요."}
              onChange={(e) => setDescription(e.target.value)} />
          )}
          {step === 2 && (
            <>
              {desktop?.chooseFolder && (
                <button type="button" className={`ep-folder${materialsPath ? " picked" : ""}`} onClick={() => void pickFolder()}>
                  <span className="ep-tile" aria-hidden>{materialsPath ? "✅" : "📁"}</span>
                  <strong>{materialsPath ? "이 폴더를 쓸게요" : "폴더 고르기"}</strong>
                  <small>{materialsPath || "구글 드라이브·OneDrive 같은 동기화 폴더나 USB 폴더를 골라요."}</small>
                </button>
              )}
              {!desktop?.chooseFolder && (
                <input className="ep-wizard-input" autoFocus aria-label="자료 폴더 경로" value={materialsPath}
                  placeholder="폴더 경로를 붙여 넣어요 (예: D:\자료)" onChange={(e) => setMaterialsPath(e.target.value)} />
              )}
            </>
          )}
          {error && <div className="ep-error" role="alert">{error}</div>}
        </div>
        <div className="ep-wizard-foot">
          {step > 0 && <button type="button" className="ep-btn ghost" disabled={saving} onClick={() => setStep(step - 1)}>← 이전</button>}
          <span className="ep-spacer" />
          <button className="ep-btn big cta" disabled={saving || (step === 0 && !name.trim())}>{label} <Arrow /></button>
        </div>
      </form>
    </main>
  );
}
