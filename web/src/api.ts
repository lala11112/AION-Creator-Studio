export class ApiError extends Error {
  status: number;
  /** The engine's error code (e.g. `ai_unset`), when the answer carries one. */
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const raw = body instanceof File;
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: raw
      ? { "Content-Type": "application/octet-stream" }
      : body
        ? { "Content-Type": "application/json" }
        : undefined,
    body: body ? (raw ? body : JSON.stringify(body)) : undefined,
  });
  const result = await response
    .json()
    .catch(() => ({ error: "서버 응답을 읽을 수 없습니다." }));
  if (!response.ok)
    throw new ApiError(
      result.error || "요청을 처리할 수 없습니다.",
      response.status,
      result.code || undefined,
    );
  return result;
}
export const mediaUrl = (project: string, asset: string) =>
  `/media/${encodeURIComponent(project)}/${encodeURIComponent(asset)}`;
/** The finished video; with `part`, the vertical video or the thumbnail made beside it. */
export const exportUrl = (project: string, id: string, download = false, part?: "shorts" | "thumbnail") =>
  `/api/exports/${encodeURIComponent(project)}/${encodeURIComponent(id)}${part ? `/${part}` : ""}${download ? "?download=1" : ""}`;
