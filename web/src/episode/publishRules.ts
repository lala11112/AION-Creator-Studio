/** The YouTube finish of an episode video (engine: studio/assemble.py, studio/publish.py): what the settings promise,
 *  what the latest video got, and the words to copy when uploading. */

/** A file made beside the video: the vertical one for Shorts, the thumbnail. */
export type ExportPart = { name: string; relativePath: string; size: number; duration?: number };
/** exports[i].finish: what the finish did for that render; `errors` only when a part was left out. */
export type FinishRecord = {
  /** `arc`: the tracks a long video went through, in the order heard (only when the music changed on the way). */
  bgm: { id: string; name: string; arc?: { id: string; name: string }[] } | null;
  hook: string | null;
  loudness?: { target: number; measured: number | null; gain: number | null } | null;
  /** The long video's cards that went in: chapter cards, models on the materials card, the closing card. */
  long?: { chapters: number; models: number; closing: boolean; tease?: number };
  errors?: { message: string; code: string }[];
};
/** exports[i].chapters: where each scene begins, for YouTube's chapters (only when YouTube would show them). */
export type Chapter = { at: number; title: string };
/** GET /api/projects/{id}/publish */
export type PublishState = {
  words: { hook: string; thumbnail: string; titles: string[]; description: string; tags: string[]; source: "mine" | "ai" | "topic"; bgm: string };
  number: number;
  limits: { hook: number; thumbnail: number };
  bgm: { choice: string; auto: string | null; tracks: { id: string; name: string; use: string }[]; on: boolean };
  /** When the words or the music last changed (ISO), for "make it again to see them". */
  changedAt: string | null;
};

type Switches = { videoFinish?: boolean; videoBgm?: boolean; videoHook?: boolean; videoShorts?: boolean; videoLongform?: boolean };
/** Every switch of the finish is on unless it is exactly false; the three under it need the first one. */
export function finishSwitches(settings: Switches) {
  const on = settings.videoFinish !== false;
  return { on, bgm: on && settings.videoBgm !== false, hook: on && settings.videoHook !== false, shorts: on && settings.videoShorts !== false };
}

/** The quiet line before making; "" when the finish is off. */
export function finishPromise(settings: Switches): string {
  const on = finishSwitches(settings);
  if (!on.on) return "";
  const parts = [on.bgm ? "배경 음악" : "", on.hook ? "눈길 끄는 첫 화면" : ""].filter(Boolean);
  const also = on.shorts ? "쇼츠와 썸네일도 같이 만들어요." : "썸네일도 같이 만들어요.";
  return parts.length ? `🎵 ${parts.join("과 ")}을 넣고, ${also}` : `🖼 ${also}`;
}

/** What the latest video got, in one quiet line; "" for a video made without the finish. */
export function finishLine(finish: FinishRecord | null | undefined): string {
  if (!finish) return "";
  const parts = [
    finish.bgm ? `🎵 배경 음악 ‘${finish.bgm.arc?.length ? finish.bgm.arc.map((t) => t.name).join(" → ") : finish.bgm.name}’` : "",
    finish.hook ? "🎬 결과를 먼저 보여 줘요" : "",
    finish.loudness && finish.loudness.gain !== null ? "🔊 유튜브 소리 크기에 맞췄어요" : "",
    finish.long?.tease ? `⚡ 예고 컷 ${finish.long.tease}개` : "",
    finish.long?.chapters ? `📑 장면 표지 ${finish.long.chapters}장` : "",
    finish.long?.models ? `🧊 3D 모델 ${finish.long.models}개 소개` : "",
  ].filter(Boolean);
  return parts.join(" · ");
}

/** What was left out of the latest video's finish, one sentence each. */
export const finishErrors = (finish: FinishRecord | null | undefined) => (finish?.errors ?? []).map((e) => e.message);

/** The music choices of the select: "알아서 고르기" (with the track it would pick), each track, "넣지 않기". */
export function bgmOptions(bgm: PublishState["bgm"]): { value: string; label: string }[] {
  const auto = bgm.tracks.find((t) => t.id === bgm.auto);
  return [
    { value: "auto", label: auto ? `알아서 고르기 (${auto.name})` : "알아서 고르기" },
    ...bgm.tracks.map((t) => ({ value: t.id, label: `${t.name} · ${t.use}` })),
    { value: "off", label: "넣지 않기" },
  ];
}

/** "0:00 제목" lines, the form YouTube reads chapters from. */
export function chapterText(chapters: Chapter[] | null | undefined): string {
  return (chapters ?? []).map((c) => `${Math.floor(c.at / 60)}:${String(Math.floor(c.at % 60)).padStart(2, "0")} ${c.title}`).join("\n");
}

/** The description to paste into YouTube: the sentences, the chapters of the latest video (when it has them), then
 *  the tags as hashtags. */
export function descriptionText(words: Pick<PublishState["words"], "description" | "tags">, chapters?: Chapter[] | null): string {
  const tags = words.tags.map((t) => `#${t.replace(/\s+/g, "")}`).join(" ");
  return [words.description, chapterText(chapters), tags].filter(Boolean).join("\n\n");
}

export const SOURCE_LABEL: Record<PublishState["words"]["source"], string> = {
  mine: "내가 쓴 글자예요", ai: "AI가 쓴 글자예요", topic: "주제에서 가져왔어요",
};

/** The words or the music changed after the latest video was made: it shows them only when made again. */
export const finishStale = (changedAt: string | null | undefined, madeAt: string | undefined) =>
  !!changedAt && !!madeAt && Date.parse(changedAt) > Date.parse(madeAt);

/** YouTube takes a vertical video as a Short only up to three minutes. */
export const SHORTS_LONGEST = 180;
export const shortsTooLong = (seconds: number | undefined) => (seconds ?? 0) > SHORTS_LONGEST;

/** "12.3MB", "840KB" */
export function fileSize(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)}MB` : `${Math.max(1, Math.round(bytes / 1024))}KB`;
}
