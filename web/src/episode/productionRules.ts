import type { EpisodeProject, EpisodeScene, SceneBuild, SceneStatus } from "./episodeTypes";

const BUILD_SOURCES = ["dev", "demo", "camera"];
const OPEN: SceneStatus[] = ["waiting", "running", "interrupted", "needs_check"];

export const STATUS_LABEL: Record<SceneStatus, string> = {
  waiting: "대기",
  running: "AI가 고치는 중",
  preview: "미리보기 확인",
  done: "완료",
  needs_check: "확인 필요",
  reverted: "되돌림",
  interrupted: "중단됨",
};

/** Same rule as studio/build.py needs_build: the game must change for dev, demo and camera cuts. */
export const needsBuild = (scene: EpisodeScene) => (scene.cuts ?? []).some((c) => BUILD_SOURCES.includes(c.source));

export const recordOf = (project: EpisodeProject, sceneId: string): SceneBuild | null =>
  project.production?.scenes?.[sceneId] ?? null;

export const statusOf = (project: EpisodeProject, sceneId: string): SceneStatus => recordOf(project, sceneId)?.status ?? "waiting";

/** The scene number a production-job message is about ("장면 3 · …", studio/build.py), or null. */
export const jobScene = (message?: string | null) => /^장면 (\d+) ·/.exec(message ?? "")?.[1] ?? null;

/** The first scene (in script order) waiting for [이대로 찍기·다시 만들기·되돌리기] or a retry. */
export function pendingDecision(project: EpisodeProject) {
  for (const scene of project.scenes) {
    const record = recordOf(project, scene.id);
    if (record && (record.status === "preview" || record.status === "needs_check")) return { scene, record };
  }
  return null;
}

export function canStart(project: EpisodeProject) {
  if (!project.episode?.confirmedAt) return false;
  if (project.scenes.some((s) => statusOf(project, s.id) === "preview")) return false;
  return project.scenes.some((s) => needsBuild(s) && OPEN.includes(statusOf(project, s.id)));
}
