import type { EpisodeProject, EpisodeScene, SceneBuild, SceneStatus } from "./episodeTypes";
import type { GameKind } from "./seriesRules";

const BUILD_SOURCES = ["dev", "demo", "camera"];
const OPEN: SceneStatus[] = ["waiting", "running", "interrupted", "needs_check"];

export const STATUS_LABEL: Record<SceneStatus, string> = {
  waiting: "대기",
  running: "AI가 고치는 중",
  preview: "장면 확인",
  done: "완료",
  needs_check: "확인 필요",
  reverted: "되돌림",
  interrupted: "중단됨",
};

/** A scene's state in the list; in a Python series the AI makes the game rather than fixes it. */
export const statusLabel = (kind: GameKind, status: SceneStatus) =>
  kind === "python" && status === "running" ? "AI가 만드는 중" : STATUS_LABEL[status];

/** Same rule as studio/build.py needs_build: the game must change for dev, demo and camera cuts. */
export const needsBuild = (scene: EpisodeScene) => (scene.cuts ?? []).some((c) => BUILD_SOURCES.includes(c.source));

export const recordOf = (project: EpisodeProject, sceneId: string): SceneBuild | null =>
  project.production?.scenes?.[sceneId] ?? null;

export const statusOf = (project: EpisodeProject, sceneId: string): SceneStatus => recordOf(project, sceneId)?.status ?? "waiting";

/** The scene number a production-job message is about ("장면 3 · …", studio/build.py), or null. */
export const jobScene = (message?: string | null) => /^장면 (\d+) ·/.exec(message ?? "")?.[1] ?? null;

/** The first scene (in script order) waiting for [이대로 쓰고 다음 장면·다시 만들기·되돌리기] or a retry. */
export function pendingDecision(project: EpisodeProject) {
  for (const scene of project.scenes) {
    const record = recordOf(project, scene.id);
    if (record && (record.status === "preview" || record.status === "needs_check")) return { scene, record };
  }
  return null;
}

export type BoardState = "waiting" | "running" | "check" | "failed" | "done";
export type Board = {
  state: BoardState;
  /** The scene the screen is about: being made, waiting for an answer, or stopped. */
  scene?: EpisodeScene;
  record?: SceneBuild | null;
  /** Its number in the script, and its place among the scenes the AI makes. */
  number?: number;
  position?: number;
  /** Scenes the AI makes in this episode, and how many of them are not settled yet. */
  total: number;
  left: number;
};
const SETTLED: SceneStatus[] = ["done", "reverted"];

/** The production screen shows one of five states (design 7.3). A running job wins; then the first scene that
 *  waits for an answer or stopped; then what is left to make. */
export function boardState(project: EpisodeProject, running: boolean, jobMessage?: string | null): Board {
  const builds = project.scenes.filter(needsBuild);
  const left = builds.filter((s) => !SETTLED.includes(statusOf(project, s.id))).length;
  const about = (state: BoardState, scene?: EpisodeScene): Board => ({
    state, scene, record: scene ? recordOf(project, scene.id) : undefined,
    number: scene ? project.scenes.indexOf(scene) + 1 : undefined,
    position: scene ? builds.indexOf(scene) + 1 : undefined,
    total: builds.length, left,
  });
  if (running) {
    // The record says it once the board reloaded; until then the job's own message does.
    const named = Number(jobScene(jobMessage));
    return about("running", builds.find((s) => statusOf(project, s.id) === "running")
      ?? (named ? project.scenes[named - 1] : undefined) ?? builds.find((s) => OPEN.includes(statusOf(project, s.id))));
  }
  const pending = pendingDecision(project);
  if (pending) return about(pending.record.status === "preview" ? "check" : "failed", pending.scene);
  return about(left ? "waiting" : "done");
}

/** hasClip false: there is nothing to use, so accepting only moves on (the quiet link beside [다시 찍기]). */
export const acceptLabel = (isLast: boolean, hasClip = true) =>
  (!hasClip ? "영상 없이 넘어가기" : isLast ? "이대로 쓰고 목소리 넣기" : "이대로 쓰고 다음 장면");

/** The check screen's dark button (review 5): with no clip to look at, filming again comes first. */
export const checkPrimary = (record: { previewAssetId?: string | null }): "accept" | "reshoot" =>
  (record.previewAssetId ? "accept" : "reshoot");

/** Accepting this scene leaves nothing to make: the dark button then goes on to the voice step. */
export const isLastScene = (project: EpisodeProject, sceneId: string) =>
  !project.scenes.some((s) => s.id !== sceneId && needsBuild(s) && OPEN.includes(statusOf(project, s.id)));

export const startLabel = (project: EpisodeProject) =>
  project.scenes.some((s) => needsBuild(s) && recordOf(project, s.id)) ? "이어서 만들기" : "만들기 시작";

/** A scene that changed nothing in the game has nothing to undo: the same press only skips it. */
export const undoLabel = (record: SceneBuild) => (record.commit ? "되돌리기" : "이 장면 건너뛰기");

/** The clip was asked for without the game's text and the text is in it (an older capture package, or no camera start). */
export const uiNotice = (record: SceneBuild) => (record.clip && !record.clip.uiHidden && !record.showUi ? "글자를 숨기지 못했어요" : "");

/** The link that films the scene clip again without the AI (design 8.4). It offers the other way round from what
 *  the clip shows: with the game's text when the clip has none, without it when it has. With no clip to look at it
 *  films the same way again. */
export function reshootChoice(record: SceneBuild): { label: string; showUi: boolean } {
  if (!record.clip) return { label: "다시 찍기", showUi: !!record.showUi };
  return record.clip.uiHidden ? { label: "글자 넣어 다시 찍기", showUi: true } : { label: "글자 빼고 다시 찍기", showUi: false };
}

export const TRY_LABEL = "▶ 직접 해보기";
/** A stopped Python scene says only this; the runner's own text waits behind "자세히". */
export const PY_FAILED = "게임이 실행되지 않았어요.";

/** The quiet links under a scene clip. A Python game has no text layer to film with or without, and the same file
 *  always films the same clip: it is filmed again only after filming failed, and a filmed scene can be played. */
export function sceneLinks(kind: GameKind, record: SceneBuild): { reshoot: boolean; tryIt: boolean } {
  if (kind === "python") return { reshoot: !record.clip, tryIt: !!record.clip };
  return { reshoot: !!record.clip, tryIt: false };
}

/** The reshoot link in the links row: whenever sceneLinks offers it (a Python scene whose film failed has no clip). */
export const showsReshootLink = (kind: GameKind, record: SceneBuild) => sceneLinks(kind, record).reshoot;

/** The line a stopped scene shows. A Python scene's runner error is said in the plain sentence (its runner text waits
 *  behind "자세히"); an AI error (it carries a code) is the AI's own sentence; a scene without an error (interrupted
 *  when the app closed, or stopped by the user) says nothing, as a Unity one does. */
export const stoppedText = (kind: GameKind, record: SceneBuild) =>
  kind === "python" && record.error && !record.errorCode ? PY_FAILED : record.error ?? "";

/** The scene list's own line while it is folded: how many scenes, and how many of the AI's are made. */
export function sceneListHint(project: EpisodeProject) {
  const builds = project.scenes.filter(needsBuild);
  const made = builds.filter((s) => statusOf(project, s.id) === "done").length;
  const all = `장면 ${project.scenes.length}개`;
  if (!made) return all;
  return `${all} · ${made === builds.length ? "모두" : `${made}개`} 완료`;
}

type Check = { id: string; ok: boolean; message: string };
/** The readiness checks worth showing: the ones that failed. OBS only records development cuts (studio/build.py
 *  start), so a closed OBS is no problem unless a scene with such a cut is still to be made. */
export function readinessProblems(readiness: Check[], project: EpisodeProject) {
  const obsNeeded = project.scenes.some((s) => (s.cuts ?? []).some((c) => c.source === "dev") && OPEN.includes(statusOf(project, s.id)));
  return readiness.filter((r) => !r.ok && (r.id !== "obs" || obsNeeded));
}

/** The readiness row the settings fix (no AI chosen, not connected, Unity only): only the AI row, when it failed. */
export const rowNeedsSettings = (row: Check) => row.id === "ai" && !row.ok;

/** A program the engine can open for the user (review 1): the Unity editor of this game, or OBS. */
export type ToolId = "unity" | "obs";
const TOOLS: ToolId[] = ["unity", "obs"];
const TOOL_CODE: Record<string, ToolId> = { unity_closed: "unity", obs_closed: "obs" };

/** The program a refused start or reshoot waits for, from the engine's refusal code. */
export const toolOfCode = (code?: string | null): ToolId | null => (code ? TOOL_CODE[code] ?? null : null);

/** The program a failed readiness row of the scene list can open. */
export const rowTool = (row: Check): ToolId | null => (!row.ok && (TOOLS as string[]).includes(row.id) ? (row.id as ToolId) : null);

/** The program is on once its row says so; a list without its row has nothing to wait for. */
export const toolIsReady = (readiness: Check[], tool: ToolId) => readiness.find((r) => r.id === tool)?.ok ?? true;

export const toolOpenLabel = (tool: ToolId) => (tool === "unity" ? "유니티 열기" : "OBS 열기");
export const toolOpeningText = (tool: ToolId) => (tool === "unity" ? "유니티를 여는 중이에요. 1~2분 걸려요." : "OBS를 여는 중이에요.");
export const toolReadyText = (tool: ToolId) => (tool === "unity" ? "✓ 유니티가 켜졌어요." : "✓ OBS가 켜졌어요.");

/** What the board's notice area shows, in this order: the red error, the open button inside it, the quiet opening
 *  line, the quiet ✓ note. phase "closed" means the error is a refusal that carried unity_closed/obs_closed; pressing
 *  open clears that refusal, so an error while "opening" is a later press that failed and stays visible. */
export function noticeParts(error: string, phase: "closed" | "opening" | null, note: string) {
  return {
    error: !!error,
    openButton: !!error && phase === "closed",
    opening: phase === "opening",
    note: !error && phase !== "opening" && !!note,
  };
}

/** What an opened row of the scene list says, each an empty string when there is nothing: what went wrong or what
 *  the AI did, the work the scene needs, and the small print (tests, the development recording, a kept attempt). */
export function sceneDetails(record: SceneBuild | null, tasks: { label: string; code?: string }[]) {
  return {
    said: record?.error || record?.summary || "",
    tasks: tasks.map((t) => (t.code ? `${t.code} ${t.label}` : t.label)).join(" · "),
    more: [
      record?.tests?.passed ? `테스트 ${record.tests.passed}개 통과` : "",
      record?.recording?.path ? `개발 과정 녹화: ${record.recording.path}` : "",
      record?.stash ? `실패한 시도는 git stash(${record.stash})에 있어요` : "",
    ].filter(Boolean).join(" · "),
  };
}

/** A stopped Unity scene whose attempt was kept (git stash) can be taken up again without the AI: the app puts
 *  the attempt back, runs the tests, and commits and films it (studio/build.py resume). */
export const canResume = (kind: "python" | "unity", record: SceneBuild | null | undefined) =>
  kind === "unity" && record?.status === "needs_check" && !!record.stash;
export const RESUME_LABEL = "AI가 만든 것 이어서 확인";
export const RESUME_HINT = "AI가 만든 것은 보관해 뒀어요. 다시 만들지 않고 테스트와 촬영만 이어서 할 수 있어요.";

/** 을/를 after a number read in Korean (장면 2를, 장면 3을). */
export const objectParticle = (n: number) => ([2, 4, 5, 9].includes(n % 10) ? "를" : "을");

/** 이/가 after a number read in Korean (장면 1이, 장면 2가), by the same final-consonant rule. */
export const subjectParticle = (n: number) => ([2, 4, 5, 9].includes(n % 10) ? "가" : "이");

const TO_CHECK = "딸깍 PD · 확인하러 가기";
/** The Windows notice when a production job ends while the window is behind (review 2), or null for none: a
 *  reshoot is short and watched, and a cancel was the user's own press. */
export function doneNotice(action: string, status: string | undefined, board: Pick<Board, "state" | "number">) {
  if (action === "production-reshoot" || status === "cancelled") return null;
  // A scene taken up again ends like a built one: ready to check, or stopped again.
  const n = board.number ?? 1;
  if (board.state === "check") return { title: `장면 ${n}${subjectParticle(n)} 준비됐어요`, body: TO_CHECK };
  if (board.state === "failed") return { title: `장면 ${n}에서 멈췄어요`, body: TO_CHECK };
  if (board.state === "done") return { title: "장면을 다 만들었어요", body: "딸깍 PD · 목소리 넣으러 가기" };
  return status === "failed" ? { title: "제작이 멈췄어요", body: TO_CHECK } : null;
}
