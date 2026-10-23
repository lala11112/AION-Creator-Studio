import { useEffect, useState } from "react";
import { api } from "./api";
import { FontSelect, type FontOption } from "./FontSelect";
import type { Settings } from "./types";

export type Provider = "codex" | "claude" | "gemini";
export type Connection = {
  id: Provider;
  label: string;
  model: string;
  installed: boolean;
  status: string;
  message: string;
  lastResponse?: string;
  lastResponseAt?: string;
};
declare global {
  interface Window {
    aionDesktop?: {
      isDesktop: boolean;
      login: (provider: Provider) => Promise<string>;
      setDirty: (dirty: boolean) => void;
    };
  }
}

export default function SettingsPanel({
  settings,
  fonts,
  onSettings,
  onClose,
}: {
  settings: Settings;
  fonts: FontOption[];
  onSettings: (settings: Settings) => void;
  onClose: () => void;
}) {
  const [connections, setConnections] = useState<Connection[]>([]),
    [busy, setBusy] = useState<string>("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    api<{ connections: Connection[] }>("/api/connections")
      .then((r) => setConnections(r.connections))
      .catch((e) => setNotice(e.message));
  }, []);
  async function check(id: Provider) {
    setBusy(id);
    setNotice("");
    try {
      const result = await api<Connection>(
        `/api/connections/${id}/check`,
        "POST",
        {},
      );
      setConnections((v) => v.map((c) => (c.id === id ? result : c)));
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  async function fontChanged(family: string) {
    setBusy("font");
    try {
      onSettings(
        await api<Settings>("/api/settings", "PUT", { uiFontFamily: family }),
      );
      setNotice("화면 글꼴을 저장했어요.");
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  return (
    <div className="settings-backdrop">
      <section
        className="settings-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="앱 설정"
      >
        <div className="panel-heading">
          <div>
            <span className="eyebrow">PREFERENCES</span>
            <h2>내 작업 환경</h2>
          </div>
          <button onClick={onClose}>설정 닫기</button>
        </div>
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
        <div className="settings-columns">
          <section>
            <h3>화면 글꼴</h3>
            <p className="muted">
              영상 자막은 각 프로젝트에서 따로 지정합니다.
            </p>
            <fieldset disabled={!!busy}>
              <FontSelect
                label="앱 화면 글꼴"
                value={settings.uiFontFamily || "Pretendard"}
                fonts={fonts}
                onChange={fontChanged}
              />
            </fieldset>
          </section>
          <section>
            <h3>내 AI 구독 연결</h3>
            <p className="muted">
              이 PC의 공식 앱에 로그인한 계정으로 기획 대화를 합니다.
            </p>
            <div className="connections">
              {connections.map((c) => (
                <article className="connection" key={c.id}>
                  <div className="panel-heading">
                    <strong>{c.label}</strong>
                    <span className={`tag ${c.status === "ready" ? "ok" : ""}`}>
                      {(
                        {
                          ready: "로그인 확인",
                          unchecked: "확인 전",
                          unavailable: "연결 도구 필요",
                          login_required: "로그인 필요",
                          error: "확인 실패",
                        } as Record<string, string>
                      )[c.status] || c.status}
                    </span>
                  </div>
                  <small>{c.model}</small>
                  <p>{c.message}</p>
                  {c.lastResponse && (
                    <small>
                      최근 대화:{" "}
                      {c.lastResponse === "success"
                        ? "실제 응답 완료"
                        : c.lastResponse === "cancelled"
                          ? "취소됨"
                          : "응답 실패"}
                      {c.lastResponseAt
                        ? ` · ${new Date(c.lastResponseAt).toLocaleString("ko-KR")}`
                        : ""}
                    </small>
                  )}
                  <div className="button-row">
                    <button disabled={!!busy} onClick={() => check(c.id)}>
                      {busy === c.id ? "확인 중…" : "연결 확인"}
                    </button>
                    <button
                      disabled={!!busy || !window.aionDesktop}
                      onClick={async () => {
                        try {
                          setNotice(await window.aionDesktop!.login(c.id));
                        } catch (e) {
                          setNotice((e as Error).message);
                        }
                      }}
                    >
                      공식 로그인 열기
                    </button>
                  </div>
                </article>
              ))}
            </div>
            <small>
              연결 확인은 사용 가능한 모델 목록·로그인 상태를 검사합니다. 실제
              응답 여부는 대화를 보낸 후 표시합니다. 구독 사용량이 소비됩니다.
            </small>
          </section>
        </div>
      </section>
    </div>
  );
}
