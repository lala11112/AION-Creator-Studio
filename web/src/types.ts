export type StyleReference = { id: string; name: string; url: string };
export type Style = {
  cutNotes?: string;
  compositionNotes?: string;
  captionNotes?: string;
  referenceNotes?: string;
  referenceImages?: StyleReference[];
  fontFamily: string;
  fontSize: number;
  captionColor: string;
  captionPosition: string;
  stroke: number;
  voiceVolume: number;
  originalVolume: number;
  bgmVolume: number;
};
export type Caption = { id: string; start: number; end: number; text: string };
export type Asset = {
  id: string;
  name: string;
  kind: "video" | "audio" | "image";
  relativePath: string;
  size: number;
  previewNeeded?: boolean;
  previewReady?: boolean;
  previewError?: string;
  duration?: number;
  transcript?: { start: number; end: number; text: string }[];
  audioStreams?: {
    index?: number;
    codec?: string;
    channels?: number;
    language?: string;
    title?: string;
    tags?: { language?: string; title?: string };
  }[];
};
export type Board = {
  id: string;
  assetId: string;
  prompt: string;
  provider: string;
  createdAt: string;
};
export type Scene = {
  id: string;
  title: string;
  script: string;
  speaker?: string;
  audioStream?: number;
  voiceAudioStream?: number;
  description: string;
  shotPrompt: string;
  status: "planned" | "filmed" | "edited";
  included: boolean;
  duration: number;
  videoIn: number;
  videoOut: number | null;
  videoAssetId: string | null;
  voiceAssetId: string | null;
  imageAssetId: string | null;
  storyboards: Board[];
  captions: Caption[];
};
export type Highlight = {
  id: string;
  start: number;
  end: number;
  title: string;
  reason: string;
  sourceAssetId: string;
  included: boolean;
};
export type Export = {
  id: string;
  createdAt?: string;
  name?: string;
  duration?: number;
  validation?: unknown;
};
export type Project = {
  id: string;
  title: string;
  mode: "script" | "highlight";
  revision: number;
  createdAt: string;
  updatedAt: string;
  style: Style;
  scenes: Scene[];
  assets: Asset[];
  bgmAssetId: string | null;
  bgmAudioStream?: number;
  highlights: Highlight[];
  exports: Export[];
};
export type Summary = {
  id: string;
  title: string;
  mode: "script" | "highlight";
  updatedAt: string;
  sceneCount?: number;
};
export type Settings = {
  uiFontFamily?: string;
  chatProvider?: "codex" | "claude" | "gemini";
  provider: "codex" | "api";
  codexPath?: string;
  model?: string;
  apiConfigured?: boolean;
};
export type StyleRecord = { id: string; name: string; style: Style };
export type Job = {
  id: string;
  kind: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number;
  message: string;
  result?: Record<string, unknown>;
  error?: string;
};
export type Channel = { id: string; title: string };
export type YouTube = {
  connected: boolean;
  message?: string;
  channel?: Channel;
};
export type Bootstrap = {
  projects: Summary[];
  styles: StyleRecord[];
  settings: Settings;
  capabilities: Record<string, any>;
  youtube: YouTube;
};
export type Metadata = {
  title: string;
  description: string;
  privacyStatus: string;
  madeForKids: boolean;
  containsSyntheticMedia: boolean;
};
export type Preparation = {
  confirmationToken: string;
  channel: Channel;
  metadata: Metadata;
};
