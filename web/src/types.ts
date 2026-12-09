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
  width?: number;
  height?: number;
  frameRate?: number;
  videoCodec?: string;
  source?: "ai-video" | string;
  provider?: string;
  endpoint?: string;
  requestId?: string;
  generatedAt?: string;
  estimatedUsd?: number;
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
  aiVideoAssetIds?: string[];
  syntheticMedia?: boolean;
  youtube?: { videoId: string; url: string; status: string };
};
export type VideoGeneration = {
  id: string;
  state:
    | "preparing"
    | "submitted"
    | "queued"
    | "running"
    | "completed"
    | "failed"
    | "cancelled"
    | "uncertain"
    | "lost";
  label: string;
  model: string;
  sceneId: string;
  imageAssetId: string;
  boardId?: string | null;
  resolution?: string | null;
  durationSec: number;
  prompt: string;
  estimatedUsd: number;
  priceAsOf: string;
  requestId?: string | null;
  requestKey?: string | null;
  queuePosition?: number | null;
  assetId?: string | null;
  error?: string | null;
  errorCode?: string | null;
  jobId?: string | null;
  createdAt: string;
  updatedAt: string;
};
export type SceneDraftItem = {
  id: string;
  title: string;
  speaker: string;
  script: string;
  description: string;
};
export type SceneDraft = {
  id: string;
  documentId: string;
  documentName: string;
  createdAt: string;
  templateProfileId?: string | null;
  items: SceneDraftItem[];
  applied: string[];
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
  sceneDraft?: SceneDraft | null;
  aiVideoGenerations?: VideoGeneration[];
};
export type Summary = {
  id: string;
  title: string;
  mode: "script" | "highlight";
  updatedAt: string;
  sceneCount?: number;
  exportCount?: number;
  /** studio/store.py list(): the series it belongs to (none: the default series, made before series existed). */
  seriesId?: string | null;
  /** studio/store.py list(): where the episode flow stands. */
  episode?: { topic: string | null; recipe: boolean; confirmed: boolean };
};
export type Settings = {
  uiFontFamily?: string;
  chatProvider?: "codex" | "claude" | "gemini";
  provider: "codex" | "api";
  codexPath?: string;
  model?: string;
  apiConfigured?: boolean;
  activeChannelProfileId?: string;
  channelTemplateEnabled?: boolean;
  lastProjectId?: string;
};
export type ChannelSummary = {
  id: string;
  name: string;
  version: number;
  structureCount: number;
  styleId?: string | null;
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
  errorCode?: string | null;
  createdAt?: string;
  updatedAt?: string;
};
export type Channel = { id: string; title: string };
export type YouTube = {
  connected: boolean;
  message?: string;
  channel?: Channel;
  analytics?: boolean;
  code?: string | null;
};
export type FalStatus = {
  connected: boolean;
  last4?: string;
  savedAt?: string;
  spentEstimateUsd?: number;
  priceAsOf?: string;
  promoEnds?: string;
  durations?: number[];
  models?: {
    id: "fast" | "quality" | "audio";
    label: string;
    resolutions: string[];
    ratePerSecond: Record<string, number>;
  }[];
};
export type CodexModels = {
  models: { id: string; label: string; isDefault: boolean }[];
  defaultId: string | null;
  selected: string;
};
export type VideoItem = {
  id: string;
  title: string;
  channelTitle?: string;
  channelId?: string;
  publishedAt?: string | null;
  thumbnail?: string | null;
  url: string;
  views?: number | null;
  likes?: number | null;
  comments?: number | null;
  averageViewPercent?: number;
};
export type YouTubeAnalytics = {
  window: { startDate: string; endDate: string };
  totals: {
    views: number;
    minutesWatched: number;
    averageViewSeconds: number;
    subscribersNet: number;
  };
  videos: VideoItem[];
  fetchedAt: string;
};
export type YouTubeSearch = {
  query: string;
  items: VideoItem[];
  quotaUnits: number;
  fetchedAt: string;
  cached: boolean;
};
export type YouTubePopular = {
  items: VideoItem[];
  quotaUnits: number;
  fetchedAt: string;
  cached: boolean;
};
export type DesktopBridge = {
  isDesktop: boolean;
  login: (provider: "codex" | "claude" | "gemini") => Promise<string>;
  setDirty: (dirty: boolean) => void;
  chooseFolder?: (title?: string) => Promise<string | null>;
  /** One file of a fixed kind: footage (video or photo), a voice take, or a style guide document. */
  chooseFile?: (kind: "media" | "audio" | "document" | "model") => Promise<string | null>;
  chooseVideo?: () => Promise<string | null>;
  chooseOAuthClient?: () => Promise<string | null>;
  openExternal?: (url: string) => Promise<void>;
  /** A Windows notice and a flashing taskbar button when the window is not in front; false when nothing was shown. */
  notify?: (payload: { title: string; body: string }) => Promise<boolean>;
};
declare global {
  interface Window {
    aionDesktop?: DesktopBridge;
  }
}
export type Bootstrap = {
  projects: Summary[];
  styles: StyleRecord[];
  settings: Settings;
  capabilities: Record<string, any>;
  youtube: YouTube;
  fal?: FalStatus;
  channel?: ChannelSummary | null;
  /** studio/series_store.py state(): every series and the one in use. */
  series?: { activeId: string | null; defaultId: string | null; items: import("./episode/episodeTypes").Series[] };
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

export type ScanFile = {
  relPath: string;
  size: number;
  chars: number;
  categoryGuess: string;
  flags: string[];
  recommended: boolean;
  sha256: string;
  score: number;
};
export type ScanResult = {
  folderName: string;
  resolvedFolder: string;
  files: ScanFile[];
  excluded: { relPath: string; reason: string }[];
  excludedCount: number;
  stats: {
    visited: number;
    truncated: boolean;
    textCandidates: number;
    skippedNonText: number;
    readLimitReached: boolean;
    listedCount: number;
    totalTextFiles: number;
  };
  selection: {
    relPaths: string[];
    chars: number;
    limitChars: number;
    totalLimitChars: number;
    chunkChars: number;
    maxMapCalls: number;
  };
};
export type ChannelRule = {
  id: string;
  category: string;
  rule: string;
  evidence: string;
  quote: string;
  file: string;
  checked: boolean;
};
export type ChannelStep = { id?: string; title: string; purpose: string };
export type ChannelReview = {
  name: string;
  summary: string;
  rules: ChannelRule[];
  structure: ChannelStep[];
  caption: Record<string, unknown>;
  appliedAt?: string;
  styleId?: string;
};
export type ChannelProfile = {
  id: string;
  name: string;
  version: number;
  analyzedAt: string;
  provider: string;
  sourceFolder: string;
  files: { relPath: string; sha256: string; chars: number }[];
  analysis: {
    summary: string;
    rules: ChannelRule[];
    structure: ChannelStep[];
    caption: Record<string, unknown>;
    warnings: string[];
  };
  review: ChannelReview | null;
};
