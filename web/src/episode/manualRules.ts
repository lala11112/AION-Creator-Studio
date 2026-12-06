import { litStep } from "./episodeSteps";
import type { Step } from "./episodeTypes";

export type ManualPage = { file: string; title: string };
/** `key` is a step id (`STEPS`) or "help"; `page` counts from 1. */
export type ManualChapter = { key: string; label: string; page: number };
/** `public/guide/index.json`, written by the guide tool. Page numbers change with each edition, so only this file has them. */
export type ManualIndex = { pdf: string; pages: ManualPage[]; chapters: ManualChapter[]; starts?: Record<string, number> };

export const MANUAL_COPY = {
  chip: "설명서", title: "설명서", prev: "← 앞 쪽", next: "다음 쪽 →", close: "닫기",
  pdf: "PDF로 열기", failed: "설명서 그림을 불러오지 못했어요.", pdfFailed: "PDF를 열지 못했어요.",
} as const;

const FILE = /^[A-Za-z0-9._-]+$/;
const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const isText = (v: unknown): v is string => typeof v === "string";

/** The index as it is, or null when anything in it has the wrong shape. */
export function parseIndex(raw: unknown): ManualIndex | null {
  if (!isObject(raw) || !isText(raw.pdf) || !Array.isArray(raw.pages) || !Array.isArray(raw.chapters)) return null;
  const pages = raw.pages;
  if (pages.length === 0) return null;
  if (!pages.every((p) => isObject(p) && isText(p.file) && FILE.test(p.file) && p.file !== "." && p.file !== ".." && isText(p.title)))
    return null;
  const chapters = raw.chapters;
  const pageOk = (n: unknown) => Number.isInteger(n) && (n as number) >= 1 && (n as number) <= pages.length;
  if (!chapters.every((c) => isObject(c) && isText(c.key) && isText(c.label) && pageOk(c.page))) return null;
  const starts = raw.starts;
  if (starts !== undefined && (!isObject(starts) || Array.isArray(starts) || !Object.values(starts).every(pageOk))) return null;
  return {
    pdf: raw.pdf,
    pages: pages.map((p) => ({ file: p.file, title: p.title })),
    chapters: chapters.map((c) => ({ key: c.key, label: c.label, page: c.page })),
    ...(starts === undefined ? {} : { starts: { ...(starts as Record<string, number>) } }),
  };
}

/** The step's own page when the index names one (e.g. the line view), else the first page of the step's chapter
 * (the mood, script and lines are under the outline), else the first page. */
export function startPage(index: ManualIndex, step: Step): number {
  const own = index.starts && Object.prototype.hasOwnProperty.call(index.starts, step) ? index.starts[step] : undefined;
  if (own !== undefined) return own;
  const key = litStep(step);
  return index.chapters.find((c) => c.key === key)?.page ?? 1;
}

/** The chapter the page is in: the last one starting at or before it, or "" before the first. */
export function chapterAt(index: ManualIndex, page: number): string {
  let found: ManualChapter | null = null;
  for (const c of index.chapters) if (c.page <= page && (!found || c.page >= found.page)) found = c;
  return found?.key ?? "";
}

export const turn = (index: ManualIndex, page: number, by: number) => Math.min(index.pages.length, Math.max(1, page + by));
export const pageLabel = (index: ManualIndex, page: number) => `${page} / ${index.pages.length}`;
export const isLast = (index: ManualIndex, page: number) => page >= index.pages.length;
export const pageUrl = (index: ManualIndex, page: number) => `/guide/${index.pages[page - 1].file}`;
