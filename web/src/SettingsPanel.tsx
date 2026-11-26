import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "./api";
import { FontSelect, type FontOption } from "./FontSelect";
import { AiConnectionsBody } from "./AiConnections";
import { nextTabIndex } from "./dialogRules";
import type {
  ChannelSummary,
  FalStatus,
  Settings,
  YouTube,
} from "./types";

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
export type SettingsTab = "ai" | "channel" | "font";

const FOCUSABLE = "button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), a[href], [tabindex]:not([tabindex='-1'])";

export default function SettingsPanel({
  settings,
  fonts,
  channel,
  fal,
  youtube,
  planningReady,
  initialTab = "ai",
  focusCard,
  modelError,
  onSettings,
  onOpenChannelSetup,
  onRefresh,
  onClose,
}: {
  settings: Settings;
  fonts: FontOption[];
  channel?: ChannelSummary | null;
  fal?: FalStatus;
  youtube: YouTube;
  planningReady: boolean;
  initialTab?: SettingsTab;
  focusCard?: string;
  modelError?: string;
  onSettings: (settings: Settings) => void;
  onOpenChannelSetup: () => void;
  onRefresh: () => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<SettingsTab>(initialTab),
    [connections, setConnections] = useState<Connection[]>([]),
    [busy, setBusy] = useState<string>(""),
    [notice, setNotice] = useState(""),
    [focused, setFocused] = useState(focusCard || "");
  const dialogRef = useRef<HTMLElement>(null);
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  // Focus moves into the dialog on open and goes back to the opening button on close (review U-10).
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    tabRefs.current[(["ai", "channel", "font"] as SettingsTab[]).indexOf(initialTab)]?.focus();
    return () => {
      opener?.focus?.();
    };
  }, []);
  function onDialogKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
      return;
    }
    const dialog = dialogRef.current;
    if (event.key !== "Tab" || !dialog) return;
    const items = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE));
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1];
    const active = document.activeElement as HTMLElement | null;
    const inside = !!active && dialog.contains(active);
    if (event.shiftKey && (!inside || active === first)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && (!inside || active === last)) {
      event.preventDefault();
      first.focus();
    }
  }
  useEffect(() => {
    if (tab !== "ai") return;
    api<{ connections: Connection[] }>("/api/connections")
      .then((r) => setConnections(r.connections))
      .catch((e) => setNotice(e.message));
  }, [tab]);
  useEffect(() => {
    if (!focusCard || tab !== "ai") return;
    const timer = setTimeout(() => {
      document.getElementById(focusCard)?.scrollIntoView({ block: "center", behavior: "smooth" });
      setFocused(focusCard);
    }, 60);
    const clear = setTimeout(() => setFocused(""), 2200);
    return () => {
      clearTimeout(timer);
      clearTimeout(clear);
    };
  }, [focusCard, tab]);
  async function saveChannelSetting(values: Partial<Settings>, message: string) {
    setBusy("channel");
    try {
      onSettings(await api<Settings>("/api/settings", "PUT", values));
      setNotice(message);
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  async function check(id: Provider) {
    setBusy(id);
    setNotice("");
    try {
      const result = await api<Connection>(`/api/connections/${id}/check`, "POST", {});
      setConnections((v) => v.map((c) => (c.id === id ? result : c)));
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  async function login(id: Provider) {
    try {
      setNotice(await window.aionDesktop!.login(id));
    } catch (e) {
      setNotice((e as Error).message);
    }
  }
  async function fontChanged(family: string) {
    setBusy("font");
    try {
      onSettings(await api<Settings>("/api/settings", "PUT", { uiFontFamily: family }));
      setNotice("화면 글꼴을 저장했어요.");
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy("");
    }
  }
  const tabs: [SettingsTab, string][] = [
    ["ai", "AI 연결"],
    ["channel", "내 채널 기획"],
    ["font", "화면 글꼴"],
  ];
  return (
    <div className="settings-backdrop">
      <section
        ref={dialogRef}
        className="settings-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="설정"
        onKeyDown={onDialogKeyDown}
      >
        <div className="panel-heading">
          <div>
            <span className="eyebrow">SETTINGS</span>
            <h2>설정</h2>
          </div>
          <button onClick={onClose}>설정 닫기</button>
        </div>
        <div className="settings-tabs" role="tablist" aria-label="설정 탭">
          {tabs.map(([id, label], index) => (
            <button
              key={id}
              ref={(element) => {
                tabRefs.current[index] = element;
              }}
              id={`settings-tab-${id}`}
              role="tab"
              aria-selected={tab === id}
              aria-controls={`settings-panel-${id}`}
              tabIndex={tab === id ? 0 : -1}
              className={tab === id ? "selected" : ""}
              onClick={() => {
                setTab(id);
                setNotice("");
              }}
              onKeyDown={(event) => {
                const next = nextTabIndex(index, event.key, tabs.length);
                if (next === null) return;
                event.preventDefault();
                setTab(tabs[next][0]);
                setNotice("");
                tabRefs.current[next]?.focus();
              }}
            >
              {label}
            </button>
          ))}
        </div>
        {notice && (
          <p role="status" className="notice">
            {notice}
          </p>
        )}
        <div role="tabpanel" id={`settings-panel-${tab}`} aria-labelledby={`settings-tab-${tab}`}>
        {tab === "ai" && (
          <AiConnectionsBody
            settings={settings}
            connections={connections}
            fal={fal}
            youtube={youtube}
            planningReady={planningReady}
            busy={busy}
            focused={focused}
            modelError={modelError}
            onSettings={onSettings}
            onCheck={check}
            onLogin={login}
            onNotice={setNotice}
            onRefresh={onRefresh}
          />
        )}
        {tab === "channel" && (
          <section className="settings-tab-body">
            <h3>내 채널 기획 불러오기</h3>
            <p className="muted">
              이미 쓴 기획 폴더에서 채널 기준을 찾아 앱 세팅에 적용합니다. 원본 폴더는 바꾸지 않아요.
            </p>
            {channel ? (
              <p>
                현재 채널: <strong>{channel.name}</strong>{" "}
                <small>v{channel.version} · 구조 {channel.structureCount}단계</small>
              </p>
            ) : (
              <p className="muted">아직 연결된 채널이 없어요.</p>
            )}
            <div className="button-row">
              <button className="primary" disabled={!!busy} onClick={onOpenChannelSetup}>
                기획 폴더 불러오기
              </button>
              {channel && (
                <button
                  disabled={!!busy}
                  onClick={() =>
                    void saveChannelSetting(
                      { activeChannelProfileId: "" },
                      "채널 연결을 해제했어요. 기존 스타일과 프로젝트는 그대로입니다.",
                    )
                  }
                >
                  채널 연결 해제
                </button>
              )}
            </div>
            <label className="checkbox-row">
              <input
                type="checkbox"
                aria-label="새 영상에 채널 구조 템플릿 사용"
                checked={settings.channelTemplateEnabled !== false}
                disabled={!!busy}
                onChange={(e) =>
                  void saveChannelSetting(
                    { channelTemplateEnabled: e.target.checked },
                    e.target.checked
                      ? "새 영상은 채널 구조로 시작합니다."
                      : "새 영상은 빈 장면 하나로 시작합니다.",
                  )
                }
              />
              새 영상에 채널 구조 템플릿 사용
            </label>
          </section>
        )}
        {tab === "font" && (
          <section className="settings-tab-body">
            <h3>화면 글꼴</h3>
            <p className="muted">영상 자막은 각 프로젝트에서 따로 지정합니다.</p>
            <fieldset disabled={!!busy}>
              <FontSelect
                label="앱 화면 글꼴"
                value={settings.uiFontFamily || "Pretendard"}
                fonts={fonts}
                onChange={fontChanged}
              />
            </fieldset>
          </section>
        )}
        </div>
      </section>
    </div>
  );
}
