/** 준비물 (setup): the programs this app needs on the PC and what one press does about a missing one.
 *  Mirrors studio/setup_tools.py `state`. */
export type ToolId = "claude" | "codex" | "gemini" | "ffmpeg" | "git" | "uv" | "obs";
export type SetupStatus = "ready" | "install" | "login" | "unchecked";
export type SetupItem = {
  id: ToolId; label: string; maker: string; why: string;
  /** The maker's own page, for installing by hand when the press could not. */
  page: string;
  /** An AI: after its install comes its sign-in. */
  ai: boolean;
  status: SetupStatus; message: string;
  /** What this user's settings and series need now; the others are shown folded away. */
  needed: boolean;
  /** Its install is running (also one started before the screen was opened). */
  jobId: string | null;
};
export type SetupState = {
  items: SetupItem[];
  /** No AI is chosen yet: the first one connected becomes the main AI. */
  unset: boolean;
  /** The needed ones that are not ready, in order. */
  missing: ToolId[];
  /** The AI the engine just made the main one, on the answer of a check. */
  adopted?: ToolId | null;
};
export type Phase = "install" | "login";
/** What is running now. `fraction` is the install's progress; a sign-in has none. */
export type SetupRun = { tool: ToolId; phase: Phase; fraction: number; message: string };

export const SETUP_COPY = {
  title: "준비물 챙기기",
  lead: "영상을 만들 때 쓰는 프로그램이에요. 없는 건 버튼 한 번으로 설치해요.",
  all: "딸깍! 한 번에 준비하기",
  done: "준비 끝! 바로 시작할 수 있어요.",
  extra: "지금은 없어도 되는 것",
  terms: "설치는 각 프로그램을 만든 곳의 공식 설치 프로그램으로 해요. 설치하면 그 프로그램의 이용 약관에 동의하게 돼요.",
  byHand: "직접 설치하기",
  waiting: "로그인을 기다리는 중…",
  loginLate: "로그인을 아직 확인하지 못했어요. 마친 뒤 [다시 확인]을 눌러 주세요.",
  failed: "설치하지 못했어요. 다시 눌러 주세요.",
  button: "딸깍 준비하기",
};

/** What to do in the sign-in window that just opened. */
const LOGIN_HINT: Record<string, string> = {
  claude: "열린 창의 안내대로 브라우저에서 Claude 계정으로 로그인해 주세요.",
  codex: "열린 브라우저에서 ChatGPT 계정으로 로그인해 주세요.",
  gemini: "열린 창에서 Google OAuth를 고르고, 브라우저에서 Google 계정으로 로그인해 주세요.",
};
export const loginHint = (id: ToolId) => `${LOGIN_HINT[id] ?? ""} 마치면 알아서 넘어가요.`.trim();

export const itemOf = (state: SetupState | null, id: ToolId) => state?.items.find((item) => item.id === id) ?? null;

/** The word on a row's chip. */
export function statusWord(item: SetupItem): string {
  return { ready: "준비됨", install: "설치 필요", login: "로그인 필요", unchecked: "확인 전" }[item.status];
}

/** What one press on the row does next; null when there is nothing to do. */
export function rowAction(item: SetupItem): { phase: Phase; label: string } | null {
  if (item.status === "install") return { phase: "install", label: item.ai ? "딸깍 설치 · 로그인" : "딸깍 설치" };
  if (item.status === "login") return { phase: "login", label: "로그인 창 열기" };
  return null;
}

/** The steps one tool still has, from where it stands: an AI signs in after its install. */
export function stepsOf(item: SetupItem): Phase[] {
  if (item.status === "install") return item.ai ? ["install", "login"] : ["install"];
  return item.status === "login" ? ["login"] : [];
}

/** What [한 번에 준비하기] goes through, in order. */
export const todo = (state: SetupState | null): ToolId[] => state?.missing ?? [];

/** Everything this user needs is there. Nothing is called ready before the first answer. */
export const allReady = (state: SetupState | null) =>
  !!state && state.items.filter((item) => item.needed).every((item) => item.status === "ready");

/** The rows: what is needed first, the rest folded away. */
export function groups(state: SetupState | null): { needed: SetupItem[]; extra: SetupItem[] } {
  const items = state?.items ?? [];
  return { needed: items.filter((item) => item.needed), extra: items.filter((item) => !item.needed) };
}

/** The fold's hint: what the extra rows are for. */
export function extraHint(state: SetupState | null): string {
  const extra = groups(state).extra;
  return [extra.some((item) => item.ai) ? "다른 AI" : "", extra.some((item) => !item.ai) ? "유니티 게임 시리즈용" : ""].filter(Boolean).join(" · ");
}

/** The lobby's line when something needed is missing, with the button that opens this screen. */
export function setupNote(state: SetupState | null): { text: string; button: string } | null {
  const missing = (state?.missing ?? []).map((id) => itemOf(state, id)).filter((item): item is SetupItem => !!item);
  if (!missing.length) return null;
  const [first] = missing;
  const text = missing.length > 1 ? `시작하기 전에 챙길 준비물이 ${missing.length}개 있어요.`
    : first.status === "login" ? `${first.label} 로그인이 필요해요.` : `${first.label} 설치가 필요해요.`;
  return { text, button: SETUP_COPY.button };
}

/** The line under a running row. */
export function runLine(run: SetupRun, item: SetupItem | null): string {
  if (run.phase === "login") return loginHint(run.tool);
  return run.message || `${item?.label ?? ""} 설치를 준비하는 중…`.trim();
}

/** The AI settings' help line for a card that is not connected: what the one button will do. */
export function aiHelp(item: SetupItem | null): { line: string; button: string } | null {
  if (!item) return null;
  if (item.status === "install") return { line: `${item.label}가 아직 없어요. 버튼 한 번으로 설치하고 로그인까지 이어서 해요.`, button: "딸깍 설치 · 로그인" };
  if (item.status === "login") return { line: `${item.label} 로그인이 필요해요. 로그인 창을 열어 드릴게요.`, button: "로그인 창 열기" };
  return null;
}
