export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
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
    );
  return result;
}
export const mediaUrl = (project: string, asset: string) =>
  `/media/${encodeURIComponent(project)}/${encodeURIComponent(asset)}`;
export const exportUrl = (project: string, id: string, download = false) =>
  `/api/exports/${encodeURIComponent(project)}/${encodeURIComponent(id)}${download ? "?download=1" : ""}`;
