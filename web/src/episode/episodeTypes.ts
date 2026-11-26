// Shapes shared with the engine (studio/episode.py, recipe.py, production.py). Field names match the JSON.
export const FUN_IDS = ["laugh", "tension", "achieve", "empathy", "learn"] as const;
export type FunId = (typeof FUN_IDS)[number];
export type FunMix = Record<FunId, number>;
export type PrincipleLevel = "off" | "weak" | "mid" | "strong";

export type LibraryItem = { id: string; name: string; summary: string; source?: string };
export type RecipeLibrary = {
  skeletons: LibraryItem[];
  principles: LibraryItem[];
  fun: { id: FunId; name: string; emoji: string; examples: string }[];
  techniques: LibraryItem[];
  presets: { id: string; name: string; skeleton: string; fun: FunMix }[];
};

export type Recipe = {
  skeleton: string;
  principles: Record<string, PrincipleLevel>;
  fun: FunMix;
  techniques: string[];
  reason: string;
  presetId: string | null;
};

export type TopicCandidate = {
  id: string;
  title: string;
  logline: string;
  workload: "small" | "medium" | "large" | null;
  custom?: boolean;
};

export type CutSource = "dev" | "demo" | "camera" | "screen" | "manual" | "concept";
export type CameraPreset = "game" | "side" | "top" | "diagonal" | "closeup" | "orbit";
export type Cut = { id: string; source: CutSource; content: string; camera: CameraPreset | null; effects: string[] };

export type EpisodeState = {
  topic: TopicCandidate | null;
  topicCandidates: TopicCandidate[];
  recipe: Recipe | null;
  recipeSuggestion: Recipe | null;
  flow: string[];
  confirmedAt: string | null;
};

export type EpisodeScene = {
  id: string;
  title: string;
  script: string;
  duration: number;
  mainFun?: FunId | null;
  techniques?: string[];
  cuts?: Cut[];
};

export type SceneStatus = "waiting" | "running" | "preview" | "done" | "needs_check" | "reverted" | "interrupted";
/** One scene's game work (studio/build.py): checkpoint → Claude → AION tests → commit → preview. */
export type SceneBuild = {
  status: SceneStatus;
  summary?: string | null;
  error?: string | null;
  attempts?: number;
  commit?: string | null;
  stash?: string | null;
  tests?: { passed: number | null; failed: number | null } | null;
  recording?: { path: string | null; error?: string } | null;
  previewAssetId?: string | null;
  previewError?: string | null;
};

export type EpisodeProject = {
  id: string;
  title: string;
  revision: number;
  scenes: EpisodeScene[];
  episode?: EpisodeState;
  production?: { scenes: Record<string, SceneBuild> };
  [key: string]: unknown;
};

export type BoardTask = { id: string; kind: string; cutId: string | null; label: string; status: string };
export type Production = {
  board: { scenes: { sceneId: string; title: string; tasks: BoardTask[] }[]; mine: BoardTask[] };
  readiness: { id: string; ok: boolean; message: string }[];
  /** The production run in progress, so a reopened board follows it again. */
  job: { id: string; status: string; message: string } | null;
};

export type SeriesContext = {
  game: { path: string; status: string; recentCommits: string[]; dirty: boolean | null; isGit: boolean };
  style: string;
  warnings: string[];
};

export type Step = "series" | "topic" | "recipe" | "script" | "board" | "voice" | "final";

/** studio/voice.py: one spoken line = one audio file (my take or a character's TTS). */
export type VoiceLine = {
  key: string;
  sceneId: string;
  index: number;
  speaker: string;
  text: string;
  mine: boolean;
  voice: { source: "record" | "tts" | "tts_pending" | "tts_submitting" | "tts_failed"; assetId?: string; duration?: number; error?: string | null } | null;
};
/** studio/tts.py quote: a stored line the user must look at (it may have been billed), even if rewritten since. */
export type TtsAttention = { key: string; speaker: string; text: string; state: "tts_submitting" | "tts_failed"; error?: string | null };
export type TtsQuote = {
  keys: string[]; usd: number; model: string; modelName: string; missingVoices: string[]; falConnected: boolean;
  pending: number; uncertain: number; failed: number; attention: TtsAttention[];
};
/** studio/footage.py: what each cut shows in the final video. */
export type FootageCut = {
  cutId: string;
  sceneId: string;
  source: string;
  kind: "capture" | "recording" | "file" | "skip";
  content: string;
  footage: { source: string; path: string; duration?: number } | null;
};
