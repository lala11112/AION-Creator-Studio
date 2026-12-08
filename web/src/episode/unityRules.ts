// "새 유니티 프로젝트": what the engine offers (studio/unity_cli.py) and the rules the form follows before it asks.

/** A starter project (a Unity template installed for one Editor). */
export type UnityTemplate = { id: string; label: string; note: string; unity: string };
export type UnityVersion = { version: string; label: string; templates: UnityTemplate[] };
/** GET /api/unity/options. `message` says why nothing can be made (no Unity CLI, no Editor). */
export type UnityOptions = { available: boolean; versions: UnityVersion[]; folder: string; message: string };
/** POST /api/unity/create. */
export type UnityAsk = { name: string; version: string; template: string; folder: string };
/** The form as it stands. */
export type UnityPick = { version: string; template: string };

export const NAME_LIMIT = 60;
/** What a stopped job says (studio/unity_cli.py STOPPED). */
export const UNITY_STOPPED = "프로젝트 만들기를 멈췄어요.";
const BAD = /[\\/:*?"<>|\u0000-\u001f]/;
const RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;

/** Why this cannot be the project's folder name; "" when it can. The engine checks the same rules again. */
export function nameProblem(raw: string): string {
  const name = raw.trim();
  if (!name) return "프로젝트 이름을 써 주세요.";
  if (name.length > NAME_LIMIT) return `프로젝트 이름은 ${NAME_LIMIT}자 안으로 써 주세요.`;
  if (BAD.test(name)) return '프로젝트 이름에는 \\ / : * ? " < > | 를 쓸 수 없어요.';
  if ("-.".includes(name[0]) || ". ".includes(name[name.length - 1])) return "프로젝트 이름은 글자나 숫자로 시작하고, 점이나 빈칸으로 끝나지 않게 써 주세요.";
  if (RESERVED.test(name.split(".")[0])) return "이 이름은 Windows가 쓰는 이름이라 폴더로 만들 수 없어요. 다른 이름으로 써 주세요.";
  return "";
}

/** The folder the project will be: the place and the name, joined the way the place is written. */
export function targetPath(folder: string, name: string): string {
  const place = folder.trim().replace(/[\\/]+$/, ""), leaf = name.trim();
  if (!place || !leaf) return "";
  return `${place}${place.includes("/") && !place.includes("\\") ? "/" : "\\"}${leaf}`;
}

/** What is chosen when the form opens: the newest Editor and its first starter (2D). */
export function firstPick(options: UnityOptions): UnityPick | null {
  const version = options.versions[0];
  return version?.templates.length ? { version: version.version, template: version.templates[0].id } : null;
}

/** Another Editor was chosen: the same kind of starter (2D stays 2D) when that Editor has it, else its first. */
export function pickVersion(options: UnityOptions, pick: UnityPick, version: string): UnityPick {
  const next = options.versions.find((v) => v.version === version);
  if (!next?.templates.length) return pick;
  const had = options.versions.find((v) => v.version === pick.version)?.templates.find((t) => t.id === pick.template);
  const same = next.templates.find((t) => t.id === had?.id) ?? next.templates.find((t) => t.label === had?.label);
  return { version, template: (same ?? next.templates[0]).id };
}

/** The starters of the chosen Editor. */
export const templatesOf = (options: UnityOptions, pick: UnityPick | null): UnityTemplate[] =>
  options.versions.find((v) => v.version === pick?.version)?.templates ?? [];

/** What the form would ask, or why it cannot yet. */
export function unityAsk(options: UnityOptions | null, pick: UnityPick | null, name: string, folder: string): { ask: UnityAsk | null; problem: string } {
  if (!options) return { ask: null, problem: "" };
  if (!options.available || !options.versions.length) return { ask: null, problem: options.message };
  const problem = nameProblem(name);
  if (problem) return { ask: null, problem: name.trim() ? problem : "" };   // an empty name is not scolded: the button just waits
  if (!folder.trim()) return { ask: null, problem: "프로젝트를 만들 위치를 골라 주세요." };
  if (!pick || !templatesOf(options, pick).some((t) => t.id === pick.template)) return { ask: null, problem: "유니티 버전과 기본 프로젝트를 골라 주세요." };
  return { ask: { name: name.trim(), version: pick.version, template: pick.template, folder: folder.trim() }, problem: "" };
}
