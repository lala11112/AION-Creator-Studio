import { useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { codexBadge, modelOptionLabel, openExternal } from "./connectionRules";
import type {
  CodexModels,
  FalStatus,
  Job,
  Settings,
  YouTube,
} from "./types";
import type { Connection, Provider } from "./SettingsPanel";

export function CardFrame({
  id,
  title,
  status,
  tone,
  focused,
  children,
}: {
  id: string;
  title: string;
  status: string;
  tone: "ok" | "warn" | "error" | "";
  focused: boolean;
  children: ReactNode;
}) {
  return (
    <article
      id={id}
      className={`connection-card${focused ? " card-focus" : ""}`}
      aria-label={title}
    >
      <div className="connection-head">
        <strong>{title}</strong>
        <span className={`tag connection-tag ${tone}`}>{status}</span>
      </div>
      {children}
    </article>
  );
}

export function CodexCard({
  settings,
  connection,
  planningReady,
  busy,
  focused,
  onSettings,
  onCheck,
  onLogin,
  onNotice,
  onModelError,
}: {
  settings: Settings;
  connection?: Connection;
  planningReady: boolean;
  busy: string;
  focused: boolean;
  onSettings: (s: Settings) => void;
  onCheck: (id: Provider) => void;
  onLogin: (id: Provider) => void;
  onNotice: (message: string) => void;
  onModelError: string;
}) {
  const [models, setModels] = useState<CodexModels | null>(null),
    [loading, setLoading] = useState(false),
    [error, setError] = useState("");
  const apiMode = settings.provider !== "codex";
  const saved = settings.model || "";
  async function loadModels() {
    setLoading(true);
    setError("");
    try {
      setModels(await api<CodexModels>("/api/codex/models"));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }
  // The model list is free to read, so the card fills itself when it opens (review U9 · U-02).
  useEffect(() => {
    if (!apiMode) void loadModels();
  }, [apiMode]);
  async function choose(value: string) {
    try {
      onSettings(await api<Settings>("/api/settings", "PUT", { model: value }));
      onNotice(
        value
          ? `Codex 모델을 ${value}로 저장했어요. 모든 기획·콘티 요청에 이 모델을 명시해 보냅니다.`
          : "Codex 모델을 계정 기본값으로 저장했어요. 요청할 때마다 현재 기본 모델을 골라 보냅니다.",
      );
    } catch (e) {
      onNotice((e as Error).message);
    }
  }
  const options = models
    ? modelOptionLabel(models.models, models.defaultId, saved)
    : [
        { value: "", label: "계정 기본값 (목록을 불러오면 현재 모델이 보여요)" },
        ...(saved ? [{ value: saved, label: saved }] : []),
      ];
  const badge = codexBadge(connection?.status, planningReady, apiMode);
  return (
    <CardFrame
      id="card-codex"
      title="Codex"
      status={badge.text}
      tone={badge.tone}
      focused={focused}
    >
      <p>기획 대화 · 장면 설계 · 콘티 이미지 · 채널 분석에 씁니다.</p>
      {apiMode && (
        <p className="chat-error">
          지금은 API 모드입니다. 구독 연결을 쓰려면 Codex 구독 모드로 바꿔 주세요.
        </p>
      )}
      {onModelError && <p className="chat-error" role="alert">{onModelError}</p>}
      <label className="connection-field">
        Codex 모델
        <select
          aria-label="Codex 모델"
          value={saved}
          disabled={!!busy || apiMode}
          onChange={(e) => void choose(e.target.value)}
        >
          {options.map((o) => (
            <option key={o.value || "default"} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </label>
      <div className="button-row">
        <button disabled={loading || apiMode} onClick={loadModels}>
          {loading ? "목록 불러오는 중…" : models ? "모델 목록 새로고침" : "모델 목록 불러오기"}
        </button>
        <button disabled={!!busy} onClick={() => onCheck("codex")}>
          {busy === "codex" ? "확인 중…" : "연결 확인"}
        </button>
        <button disabled={!!busy || !window.aionDesktop} onClick={() => onLogin("codex")}>
          공식 로그인 열기
        </button>
      </div>
      {error && <p className="chat-error">{error}</p>}
      <small className="hint">
        모델 목록은 사용량을 쓰지 않아요. 저장한 모델이 계정에서 거부되면 자동으로 바꾸지 않고 알려 드립니다.
      </small>
      <details>
        <summary>연결 단계</summary>
        <ol className="connection-steps">
          <li>Codex 앱에서 ChatGPT 계정으로 로그인합니다.</li>
          <li>위 &apos;공식 로그인 열기&apos; 또는 Codex 앱에서 로그인을 마칩니다.</li>
          <li>&apos;연결 확인&apos;을 누르고, 모델 목록에서 쓸 모델을 고릅니다.</li>
        </ol>
      </details>
    </CardFrame>
  );
}

export function ChatCard({
  connections,
  busy,
  focused,
  onCheck,
  onLogin,
}: {
  connections: Connection[];
  busy: string;
  focused: boolean;
  onCheck: (id: Provider) => void;
  onLogin: (id: Provider) => void;
}) {
  const others = connections.filter((c) => c.id !== "codex");
  const worst = others.some((c) => c.status === "error")
    ? "error"
    : others.every((c) => c.status === "ready")
      ? "ok"
      : "warn";
  return (
    <CardFrame
      id="card-chat"
      title="Claude · Antigravity"
      status={worst === "ok" ? "연결됨" : others.some((c) => c.status === "ready") ? "일부 연결됨" : "미연결"}
      tone={worst}
      focused={focused}
    >
      <p>기획 채팅에서 고를 수 있는 구독 AI입니다. 기획 채팅 상단에서 골라 씁니다.</p>
      {others.map((c) => (
        <div className="connection-subrow" key={c.id}>
          <div>
            <strong>{c.label}</strong>
            <small>{c.model}</small>
            <p>{c.message}</p>
          </div>
          <div className="button-row">
            <button disabled={!!busy} onClick={() => onCheck(c.id)}>
              {busy === c.id ? "확인 중…" : "연결 확인"}
            </button>
            <button disabled={!!busy || !window.aionDesktop} onClick={() => onLogin(c.id)}>
              공식 로그인 열기
            </button>
          </div>
        </div>
      ))}
    </CardFrame>
  );
}

export function FalCard({
  fal,
  busy,
  focused,
  onChanged,
  onNotice,
}: {
  fal?: FalStatus;
  busy: string;
  focused: boolean;
  onChanged: (fal: FalStatus) => void;
  onNotice: (message: string) => void;
}) {
  const [key, setKey] = useState(""),
    [working, setWorking] = useState(false);
  const connected = !!fal?.connected;
  const models = fal?.models || [];
  const fast = models.find((m) => m.id === "fast");
  async function save() {
    setWorking(true);
    try {
      const next = await api<FalStatus>("/api/fal/key", "PUT", { key });
      setKey("");
      onChanged(next);
      onNotice("fal.ai 키를 저장했어요. 키는 Windows 계정에 암호화되어 있고 화면에 다시 보여 주지 않아요.");
    } catch (e) {
      onNotice((e as Error).message);
    } finally {
      setWorking(false);
    }
  }
  async function check() {
    setWorking(true);
    try {
      const result = await api<{ verdict: string }>("/api/fal/check", "POST", {});
      onNotice(
        result.verdict === "accepted"
          ? "fal.ai가 키를 거부하지 않았어요. 실제 영상 요청은 금액 확인 후에만 보냅니다."
          : result.verdict === "forbidden"
            ? "fal.ai가 요청을 막았어요(잔액·사용 한도·권한 문제일 수 있어요). 키를 바꾸기 전에 fal.ai 대시보드에서 잔액과 한도를 확인해 주세요."
            : "fal.ai가 이 키를 거부했어요. fal.ai 대시보드에서 키를 다시 만들어 넣어 주세요.",
      );
    } catch (e) {
      onNotice((e as Error).message);
    } finally {
      setWorking(false);
    }
  }
  async function disconnect() {
    setWorking(true);
    try {
      onChanged(await api<FalStatus>("/api/fal/disconnect", "POST", {}));
      onNotice("fal.ai 키를 이 PC에서 지웠어요. 영상 생성은 다시 키를 넣어야 쓸 수 있어요.");
    } catch (e) {
      onNotice((e as Error).message);
    } finally {
      setWorking(false);
    }
  }
  return (
    <CardFrame
      id="card-fal"
      title="fal.ai 영상 생성"
      status={connected ? `연결됨 · 끝 ${fal?.last4 || "····"}` : "미연결"}
      tone={connected ? "ok" : "warn"}
      focused={focused}
    >
      <p>콘티 이미지를 영상 클립으로 바꿉니다. 텍스트만으로 영상을 만들지 않아요.</p>
      {!connected && (
        <form
          className="connection-field"
          onSubmit={(e) => {
            e.preventDefault();
            if (key.trim() && !working) void save();
          }}
        >
          <label>
            fal.ai 키
            <input
              aria-label="fal.ai 키"
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={key}
              onChange={(e) => setKey(e.target.value)}
              placeholder="키를 붙여 넣으세요"
            />
          </label>
          <div className="button-row">
            <button className="primary" type="submit" disabled={working || !key.trim()}>
              {working ? "저장 중…" : "키 저장"}
            </button>
            <button type="button" onClick={() => void openExternal("https://fal.ai/dashboard/keys").catch((e) => onNotice((e as Error).message))}>
              키 받는 곳 열기 ↗
            </button>
          </div>
        </form>
      )}
      {connected && (
        <div className="button-row">
          <button disabled={working || !!busy} onClick={check}>
            연결 확인
          </button>
          <button disabled={working} onClick={disconnect}>
            키 삭제
          </button>
          <button onClick={() => void openExternal("https://fal.ai/dashboard/keys").catch((e) => onNotice((e as Error).message))}>
            fal.ai 대시보드 ↗
          </button>
        </div>
      )}
      {fast && (
        <small className="hint">
          빠른 초안 768P {fast.ratePerSecond["768P"] ? `초당 $${fast.ratePerSecond["768P"]}` : ""} · {fal?.priceAsOf} 기준 · 할인은 {fal?.promoEnds}까지. 금액은 영상 만들기 전에 다시 보여 드려요.
        </small>
      )}
      <small className="hint">
        연결 확인은 과금 없는 상태 조회로 키만 확인합니다. 예상 금액 기록은 이 앱에서 만든 영상 기준입니다.
      </small>
    </CardFrame>
  );
}

export function YouTubeCard({
  youtube,
  focused,
  onChanged,
  onNotice,
}: {
  youtube: YouTube;
  focused: boolean;
  onChanged: () => void;
  onNotice: (message: string) => void;
}) {
  const [clientPath, setClientPath] = useState(""),
    [working, setWorking] = useState(false),
    [progress, setProgress] = useState("");
  const connected = youtube.connected;
  const needsAnalytics = connected && youtube.analytics === false;
  async function chooseClient() {
    const picked = await window.aionDesktop?.chooseOAuthClient?.();
    if (picked) setClientPath(picked);
  }
  async function connect() {
    setWorking(true);
    setProgress("브라우저에서 Google 계정을 승인해 주세요. 최대 5분 기다립니다.");
    try {
      const { job } = await api<{ job: Job }>("/api/youtube/connect", "POST", { clientPath });
      let current = job;
      while (current.status === "queued" || current.status === "running") {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        current = await api<Job>(`/api/jobs/${job.id}`);
        setProgress(current.message || "진행 중");
      }
      if (current.status === "succeeded") {
        setClientPath("");
        onNotice("YouTube 채널을 연결했어요.");
        onChanged();
      } else {
        onNotice(current.error || "YouTube 연결을 끝내지 못했어요.");
      }
    } catch (e) {
      onNotice((e as Error).message);
    } finally {
      setWorking(false);
      setProgress("");
    }
  }
  async function disconnect() {
    setWorking(true);
    try {
      await api("/api/youtube/disconnect", "POST", {});
      onNotice("이 PC의 YouTube 연결과 저장된 참고 자료를 지웠어요. 미완료 업로드의 재개 정보는 남겨 두었어요. Google 계정 권한은 그대로 남아 있을 수 있어요.");
      onChanged();
    } catch (e) {
      onNotice((e as Error).message);
    } finally {
      setWorking(false);
    }
  }
  const tone = connected && !needsAnalytics ? "ok" : "warn";
  return (
    <CardFrame
      id="card-youtube"
      title="YouTube"
      status={
        connected
          ? needsAnalytics
            ? "분석 권한 추가 필요"
            : `연결됨 · ${youtube.channel?.title || ""}`
          : "미연결"
      }
      tone={tone}
      focused={focused}
    >
      <p>
        완성 영상 업로드(비공개 기본) · 내 채널 28일 성과 · 검색과 인기 영상 참고에 씁니다.
      </p>
      {needsAnalytics && (
        <p className="chat-error">
          분석 권한이 아직 없어요. 다시 연결하면 Google 동의 화면에서 분석 권한을 추가합니다.
        </p>
      )}
      {connected ? (
        <div className="button-row">
          <button disabled={working} onClick={connect}>
            {needsAnalytics ? "분석 권한 추가 · 다시 연결" : "다시 연결"}
          </button>
          <button disabled={working} onClick={disconnect}>
            연결 해제
          </button>
        </div>
      ) : (
        <>
          <div className="button-row">
            {window.aionDesktop?.chooseOAuthClient ? (
              <button disabled={working} onClick={chooseClient}>
                OAuth 클라이언트 JSON 선택
              </button>
            ) : (
              <label className="connection-field">
                클라이언트 JSON 경로 (개발용)
                <input
                  aria-label="OAuth 클라이언트 JSON 경로"
                  value={clientPath}
                  onChange={(e) => setClientPath(e.target.value)}
                />
              </label>
            )}
            <button className="primary" disabled={working || !clientPath} onClick={connect}>
              {working ? "연결 중…" : "YouTube 연결"}
            </button>
          </div>
          {clientPath && <small className="hint">선택한 파일: {clientPath.split(/[\\/]/).pop()}</small>}
        </>
      )}
      {progress && <p className="hint" role="status">{progress}</p>}
      <details open={!connected}>
        <summary>연결 안내 (처음 한 번만)</summary>
        <ol className="connection-steps">
          <li>Google Cloud 콘솔에서 프로젝트를 만듭니다.</li>
          <li>&apos;YouTube Data API v3&apos;와 &apos;YouTube Analytics API&apos;를 사용 설정합니다.</li>
          <li>OAuth 동의 화면을 외부로 만들고, 테스트 사용자에 내 Google 계정을 추가합니다.</li>
          <li>OAuth 클라이언트 ID를 &apos;데스크톱 앱&apos;으로 만들고 JSON을 내려받습니다.</li>
          <li>위 &apos;OAuth 클라이언트 JSON 선택&apos;으로 그 파일을 고르고 연결합니다.</li>
        </ol>
        <div className="button-row">
          <button onClick={() => void openExternal("https://console.cloud.google.com/apis/library").catch((e) => onNotice((e as Error).message))}>
            Google Cloud 콘솔 열기 ↗
          </button>
          <button onClick={() => void openExternal("https://developers.google.com/youtube/v3/getting-started").catch((e) => onNotice((e as Error).message))}>
            설정 설명서 ↗
          </button>
        </div>
        <p className="hint">
          테스트 상태 앱은 &apos;확인되지 않은 앱&apos; 경고가 뜨고, 갱신 토큰이 7일 뒤 만료될 수 있어요. 만료되면 다시 연결하면 됩니다.
        </p>
      </details>
      {connected && (
        <button className="full" disabled={working} onClick={disconnect}>
          이 PC의 연결 해제
        </button>
      )}
    </CardFrame>
  );
}

export function AiConnectionsBody({
  settings,
  connections,
  fal,
  youtube,
  planningReady,
  busy,
  focused,
  modelError,
  onSettings,
  onCheck,
  onLogin,
  onNotice,
  onRefresh,
}: {
  settings: Settings;
  connections: Connection[];
  fal?: FalStatus;
  youtube: YouTube;
  planningReady: boolean;
  busy: string;
  focused: string;
  modelError?: string;
  onSettings: (settings: Settings) => void;
  onCheck: (id: Provider) => void;
  onLogin: (id: Provider) => void;
  onNotice: (message: string) => void;
  onRefresh: () => void;
}) {
  const codex = connections.find((c) => c.id === "codex");
  return (
    <div className="connection-grid">
      <CodexCard
        settings={settings}
        connection={codex}
        planningReady={planningReady}
        busy={busy}
        focused={focused === "card-codex"}
        onSettings={onSettings}
        onCheck={onCheck}
        onLogin={onLogin}
        onNotice={onNotice}
        onModelError={modelError || ""}
      />
      <ChatCard
        connections={connections}
        busy={busy}
        focused={focused === "card-chat"}
        onCheck={onCheck}
        onLogin={onLogin}
      />
      <FalCard
        fal={fal}
        busy={busy}
        focused={focused === "card-fal"}
        onChanged={() => onRefresh()}
        onNotice={onNotice}
      />
      <YouTubeCard
        youtube={youtube}
        focused={focused === "card-youtube"}
        onChanged={onRefresh}
        onNotice={onNotice}
      />
    </div>
  );
}
