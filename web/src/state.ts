import type { Caption, Highlight, Scene, Project, Metadata } from "./types";
export const uid = () => crypto.randomUUID();
export function withSceneCaption(scene: Scene, text: string): Scene {
  return {
    ...scene,
    captions: text.trim()
      ? [
          {
            id: scene.captions[0]?.id || uid(),
            start: 0,
            end: scene.duration,
            text,
          },
        ]
      : [],
  };
}
export function editClip(
  scene: Scene,
  start: number,
  end: number,
  sourceDuration: number,
): Scene {
  if (
    ![start, end, sourceDuration].every(Number.isFinite) ||
    start < 0 ||
    end <= start ||
    end > sourceDuration
  )
    throw new Error("원본 영상 범위 안에서 시작·끝 시간을 정해 주세요.");
  const duration = end - start;
  return {
    ...scene,
    videoIn: start,
    videoOut: end,
    duration,
    captions: scene.captions
      .filter((c) => c.start < duration)
      .map((c) => ({ ...c, end: Math.min(c.end, duration) })),
  };
}
export function newScene(): Scene {
  return {
    id: uid(),
    title: "새 장면",
    script: "",
    speaker: "",
    description: "",
    shotPrompt: "",
    status: "planned",
    included: true,
    duration: 6,
    videoIn: 0,
    videoOut: null,
    videoAssetId: null,
    voiceAssetId: null,
    imageAssetId: null,
    storyboards: [],
    captions: [],
  };
}
export function moveScene(scenes: Scene[], id: string, delta: number): Scene[] {
  const next = [...scenes];
  const i = next.findIndex((s) => s.id === id);
  const target = i + delta;
  if (i < 0 || target < 0 || target >= next.length) return next;
  const [item] = next.splice(i, 1);
  next.splice(target, 0, item);
  return next;
}
export function adoptHighlight(h: Highlight): Scene {
  return {
    ...newScene(),
    title: h.title,
    description: h.reason,
    videoAssetId: h.sourceAssetId,
    videoIn: h.start,
    videoOut: h.end,
    duration: h.end - h.start,
    status: "filmed",
  };
}
export function visibleCaptions(captions: Caption[], time: number) {
  return captions.filter((c) => time >= c.start && time < c.end);
}
export function prepareMetadata(
  title: string,
  description: string,
  privacyStatus: string,
  kids: string,
  synthetic: string,
): Metadata {
  if (!title.trim()) throw Error("영상 제목을 입력해 주세요.");
  if (!kids || !synthetic)
    throw Error("아동용 여부와 합성 콘텐츠 여부를 각각 선택해 주세요.");
  return {
    title: title.trim(),
    description,
    privacyStatus: privacyStatus || "private",
    madeForKids: kids === "yes",
    containsSyntheticMedia: synthetic === "yes",
  };
}
function mergeValue(base: any, local: any, remote: any): any {
  if (JSON.stringify(base) === JSON.stringify(local)) return remote;
  if (!base || !local || !remote || typeof local !== "object") return local;
  if (Array.isArray(local)) {
    if (local.every((v) => v && typeof v === "object" && "id" in v)) {
      const merged = local.map((v) => {
        const b = base.find((x: any) => x.id === v.id);
        const r = remote.find((x: any) => x.id === v.id);
        return b && r ? mergeValue(b, v, r) : v;
      });
      for (const r of remote)
        if (
          !base.some((b: any) => b.id === r.id) &&
          !merged.some((v: any) => v.id === r.id)
        )
          merged.push(r);
      return merged;
    }
    return local;
  }
  return Object.fromEntries(
    [...new Set([...Object.keys(local), ...Object.keys(remote)])].map((k) => [
      k,
      mergeValue(base[k], local[k], remote[k]),
    ]),
  );
}
export function mergeJobProject(
  base: Project,
  local: Project,
  remote: Project,
): Project {
  return {
    ...mergeValue(base, local, remote),
    revision: remote.revision,
    updatedAt: remote.updatedAt,
  };
}
export const seconds = (n: number) =>
  `${Math.floor(n / 60)}:${Math.floor(n % 60)
    .toString()
    .padStart(2, "0")}`;
