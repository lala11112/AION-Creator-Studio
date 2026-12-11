// Shapes shared with the engine (studio/episode.py, recipe.py, production.py). Field names match the JSON.
import type { Job, Summary } from "../types";
import type { FxRecord } from "./fxRules";
import type { Chapter, ExportPart, FinishRecord } from "./publishRules";

/** One finished MP4 (project.exports); `fx` only when an AI 꾸미기 switch was on for that render; `shorts`,
 *  `thumbnail` and `finish` only when the YouTube finish was on (each of the first two may be missing alone). */
export type EpisodeExport = {
  id: string; createdAt: string; duration: number; fx?: FxRecord;
  shorts?: ExportPart; thumbnail?: ExportPart; finish?: FinishRecord; chapters?: Chapter[];
};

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

/** dev/demo/camera need a series with a game project; screen/manual/image are files recorded anywhere. */
export type CutSource = "dev" | "demo" | "camera" | "screen" | "manual" | "image" | "concept";
export type CameraPreset = "game" | "side" | "top" | "diagonal" | "closeup" | "orbit";
export type Cut = { id: string; source: CutSource; content: string; camera: CameraPreset | null; effects: string[] };

export type EpisodeState = {
  topic: TopicCandidate | null;
  topicCandidates: TopicCandidate[];
  recipe: Recipe | null;
  recipeSuggestion: Recipe | null;
  flow: string[];
  confirmedAt: string | null;
  /** Set when a line was edited by hand, cleared when a new draft arrives: a redraft then asks first. */
  linesEditedAt?: string | null;
  /** Set when the scenes arrived as a draft. Scenes without it (older episodes, the old editor) may be hand-made. */
  draftedAt?: string | null;
  /** How long the video is, as picked on the topic screen; a redraft keeps it. Absent: short. */
  length?: VideoLength | null;
  /** What the scenes need and what was chosen for each; gone when a new draft replaces the scenes. */
  needs?: Needs | null;
};

export type VideoLength = "short" | "long";

export type NeedKind = "model" | "music" | "sfx";
/** studio/needs.py: one thing the episode's game scenes need that the game does not have yet. `choice` is the
 *  creator's: make (fal.ai), basic (basic shapes, a free sound) or not chosen yet. `refId` is the series' model or
 *  sound it became. */
export type NeedItem = {
  id: string; kind: NeedKind; name: string; label: string; why: string; look: string; scenes: number[];
  choice: "make" | "basic" | null; refId: string | null;
  modelKind?: ModelKind; height?: number; seconds?: number; free?: string | null;
};
export type Needs = { items: NeedItem[]; askedAt: string | null; decidedAt: string | null };
/** studio/screens.py: the picture of one cut, drawn from `content` (the cut's words then). */
export type CutSketch = { request?: { state?: string; usd?: number }; file?: string; content?: string; at?: string };

/** studio/sounds.py public(): music or a sound effect of a series, made by fal.ai or one of the app's own. */
export type GameSound = {
  id: string; name: string; label: string; prompt: string; kind: "music" | "sfx"; seconds: number; loop: boolean;
  status: "new" | "working" | "failed" | "ready"; source: "fal" | "free"; free: string | null; file: string | null;
  error: string | null; step: ModelStepState; usd: number; quoteUsd: number;
};
export type FreeSound = { id: string; name: string; use: string; seconds: number };
/** GET /api/series/{id}/sounds. */
export type SoundListing = {
  sounds: GameSound[]; falConnected: boolean; needKey: string; free: { music: FreeSound[]; sfx: FreeSound[] }; gameFolder: string;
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
/** The scene clip (studio/build.py _film): the game picture running the scene's demo, the scene's footage once accepted. */
export type SceneClip = { path: string; seconds: number; demoRan: boolean; uiHidden: boolean; demoMenu: string };
/** One scene's game work (studio/build.py): checkpoint → Claude → AION tests → commit → scene clip. */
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
  /** null when the clip could not be filmed (previewError says why). */
  clip?: SceneClip | null;
  /** The creator asked for the game's own text in this scene's clip. */
  showUi?: boolean;
  demoMenu?: string | null;
  /** A Python game's failure in full (a Traceback): shown only behind "자세히". */
  detail?: string | null;
  /** A Python scene stopped by the AI itself (logged out, a limit, too long): its code; error is then its sentence. */
  errorCode?: string | null;
};

export type EpisodeProject = {
  id: string;
  title: string;
  revision: number;
  /** The series it belongs to; none means the default series (episodes from before series existed). */
  seriesId?: string | null;
  scenes: EpisodeScene[];
  episode?: EpisodeState;
  production?: { scenes: Record<string, SceneBuild> };
  /** Pictures of cuts, by cut id. */
  sketches?: Record<string, CutSketch>;
  [key: string]: unknown;
};

/** A file to record for a cut carries its shot-list code (S2-C1) and what to record. */
export type BoardTask = { id: string; kind: string; cutId: string | null; label: string; status: string; code?: string; content?: string };
export type Production = {
  board: { scenes: { sceneId: string; title: string; tasks: BoardTask[] }[]; mine: BoardTask[] };
  /** Unity, OBS, Claude Code and git: only for a series with a game project (or an episode with game cuts). */
  readiness: { id: string; ok: boolean; message: string }[];
  gameMode?: boolean;
  /** "python" for a simple Python game series; absent otherwise. */
  gameKind?: string;
  materials?: MaterialsSummary;
  /** The production run in progress, so a reopened board follows it again. */
  job: { id: string; kind: string; status: string; message: string } | null;
  /** How long scenes of this game kind took on this PC (seconds), once two or more finished; null before. */
  sceneTime?: SceneTime | null;
};
export type SceneTime = { low: number; high: number; typical: number; count: number };

/** studio/series_store.py: what a run of episodes is about and where its files live. */
export type Series = {
  id: string;
  name: string;
  description: string;
  /** The speaker whose lines I record myself ([하이작]); every other speaker is TTS. */
  creatorName: string;
  /** Empty: no game. Set: AI game work, automatic capture and OBS for this series. */
  gameProjectPath: string;
  /** "python": a simple game the AI writes and the app films (no folder). A series with a game folder is Unity. */
  gameKind?: "" | "python" | "unity";
  styleDocPath: string;
  /** Where files recorded on other computers arrive (a synced cloud folder or a USB stick). */
  materialsPath: string;
  mediaRoot: string;
  obsScene: string;
  /** Unity only: the Asset Store packages (AssetPack ids) the app unpacks into the game before the AI builds. */
  assetPacks?: string[];
  /** Unity only: scene clips are filmed with the game's own text (health bars, combo numbers) on screen. Missing means off. */
  clipUi?: boolean;
  /** What the series lets the AI do by default, asked when it is made (studio/series_store.py AI_FLAGS). Missing: the
   *  app's own settings decide. aiEdit: effects the AI places in the video. aiFinish: Shorts, thumbnail, music.
   *  useFal: paid fal.ai work (3D models, sounds, pictures) is offered first. */
  aiEdit?: boolean;
  aiFinish?: boolean;
  useFal?: boolean;
  createdAt?: string;
  updatedAt?: string;
};
export type SeriesState = { activeId: string | null; defaultId: string | null; items: Series[] };

/** studio/unitypackage.py cached(): one Asset Store package Unity downloaded to this PC. The id is its path under
 *  Unity's store folder. */
export type AssetPack = { id: string; name: string; publisher: string; category: string; size: number };
/** GET /api/asset-packs; `folder` is "" when this PC has no store folder. */
export type AssetPackList = { packs: AssetPack[]; folder: string };

export type ModelKind = "prop" | "character";
/** The paid steps of a model, in order; only a character gets a rig. */
export type ModelStep = "image" | "mesh" | "rig";
/** todo: not sent. submitting: sent, fal's answer lost (it may be billed). pending: accepted, its result is waited for. */
export type ModelStepState = "todo" | "submitting" | "pending" | "done" | "failed";
/** One move of Meshy's animation library: its id, the clip's name in the game and what the screen calls it. */
export type ModelMove = { id: number; name: string; label: string };
/** studio/models3d.py public(): one 3D model of a series, made by fal.ai from words or brought in as files. */
export type Model3D = {
  id: string;
  /** The prefab's name in the game (Assets/Models3D/<name>). */
  name: string;
  label: string;
  prompt: string;
  kind: ModelKind;
  /** Metres: a character's height, a prop's longest side. */
  height: number;
  moves: number[];
  turn: number;
  pivot: "bottom" | "center";
  status: "new" | "working" | "failed" | "ready";
  source: "fal" | "file";
  error: string | null;
  files: { concept?: string; model?: string; animations?: { name: string; file: string; loop: boolean; id?: number }[]; bones?: string[] };
  steps: Partial<Record<ModelStep, ModelStepState>>;
  /** What its requests cost so far (a file model: what its creator said it cost). */
  usd: number;
  /** What [만들기] would pay now; the make route takes exactly this number as confirmUsd. 0 when nothing is owed. */
  quoteUsd: number;
  moveNames: ModelMove[];
  createdAt?: string;
  updatedAt?: string;
};
/** USD per request; the mesh step is `prop` or `character` by the model's kind. `image` is the chosen picture model's. */
export type ModelPrices = { image: number; prop: number; character: number; rig: number };
/** One picture model the settings offer (studio/images.py listing). */
export type ImageModel = { id: string; name: string; maker: string; usd: number; note: string; default: boolean };
/** GET /api/series/{id}/models, and the answer of every instant change to the list. */
export type ModelListing = {
  models: Model3D[];
  prices: ModelPrices;
  priceAsOf: string;
  /** The picture model that draws the concept pictures (settings › 그림 모델). */
  imageModel?: string;
  falConnected: boolean;
  /** The engine's sentence for a PC without a fal key. */
  needKey: string;
  moves: ModelMove[];
  defaultMoves: number[];
  maxMoves: number;
  gameFolder: string;
};

export type MaterialKind = "video" | "image" | "audio";
/** studio/materials.py summary(): counts only, cheap enough for the series screen. */
export type MaterialsSummary = {
  path: string;
  connected: boolean;
  available: boolean;
  counts?: Record<MaterialKind, number>;
  total: number;
  latest?: string | null;
  error?: string | null;
};
/** studio/materials.py items(): one file in the materials folder (newest first). */
export type Material = {
  path: string;
  name: string;
  relative: string;
  kind: MaterialKind;
  size: number;
  modified: string;
  duration: number | null;
};

export type SeriesContext = {
  series?: { id: string; name: string; description: string; creatorName: string; gameMode: boolean };
  game: { path: string; status: string; recentCommits: string[]; dirty: boolean | null; isGit: boolean };
  style: string;
  warnings: string[];
  materials?: MaterialsSummary;
  episodes?: string[];
};
/** GET /api/series: every series, the one in use, and what it looks like now. */
export type SeriesOverview = SeriesState & { context: SeriesContext | null };

/** studio/home.py: the clip of my game that the home TV loops (one per series). */
export type HomeClip = { url: string; capturedAt: string; uiHidden: boolean; demoMenu: string };
/** Only for a series with a game: is its folder there, does it carry the capture package, the clip and a running shoot. */
export type HomeGame = {
  seriesId: string; folderOk: boolean; packageOk: boolean; clip: HomeClip | null; job: Job | null;
  kind?: "python" | "unity";
  /** Python only: the AI has written the game file, so there is something to film and play. */
  hasGame?: boolean;
};
/** GET /api/home: all the home screen draws from. It never waits for the AI, fal or the game's git state. */
export type HomeState = { series: SeriesState; projects: Summary[]; game: HomeGame | null };
/** What the home TV is doing about a shoot the user asked for. */
export type TvPhase = { kind: "idle" } | { kind: "shooting" } | { kind: "rejected"; text: string } | { kind: "failed"; text: string };
/** useHome.ts: the home data and what the home screen can do with it. */
export type HomeHook = {
  home: HomeState;
  refresh: () => Promise<HomeState | null>;
  connectError: string;
  /** No desktop folder picker (the browser used for development): ask for the path in a text field. */
  askPath: boolean;
  /** Put that text field away without connecting. */
  closePath: () => void;
  connect: (path?: string) => Promise<void>;
  /** What the series in use needs a look at (GET /api/series, asked after home is up): the gear's dot, the list in settings. */
  warnings: string[];
  /** Where a shoot of the series on screen stands. */
  phase: TvPhase;
  /** The series' first clip has just arrived: the TV switches on once. */
  fresh: boolean;
  /** Film the game for the TV; `next` takes the next demo instead of the newest. Only a press calls this. */
  shoot: (next?: boolean) => Promise<void>;
  /** Open the Python game in its own window. Only a press calls this. */
  play: () => Promise<void>;
};

/** recipe, script and lines are opened from the outline; they are not steps of the header. */
export type Step = "series" | "topic" | "outline" | "recipe" | "script" | "lines" | "prep" | "board" | "voice" | "final";

/** studio/voice.py: one spoken line = one audio file (my take or a character's TTS). */
export type VoiceLine = {
  key: string;
  sceneId: string;
  index: number;
  speaker: string;
  text: string;
  mine: boolean;
  sceneNo?: number;
  /** My lines only: the shot-list code (S2-L3) a take recorded elsewhere is named after. */
  lineNo?: number | null;
  code?: string | null;
  voice: {
    source: "record" | "file" | "tts" | "tts_pending" | "tts_submitting" | "tts_failed";
    assetId?: string; duration?: number; error?: string | null; file?: string;
  } | null;
};
/** studio/tts.py quote: a stored line the user must look at (it may have been billed), even if rewritten since. */
export type TtsAttention = { key: string; speaker: string; text: string; state: "tts_submitting" | "tts_failed"; error?: string | null };
export type TtsQuote = {
  keys: string[]; usd: number; model: string; modelName: string; missingVoices: string[]; falConnected: boolean;
  pending: number; uncertain: number; failed: number; attention: TtsAttention[];
  /** The free PC voice (Windows' Korean voice): no key, no voice names, no amount. localReady/localProblem come only with it. */
  local?: boolean; localReady?: boolean; localProblem?: string;
};
/** studio/footage.py: what each cut shows in the final video. */
export type FootageCut = {
  cutId: string;
  sceneId: string;
  source: string;
  kind: "capture" | "recording" | "file" | "skip";
  sceneNo?: number;
  cutNo?: number;
  /** S2-C1: the name a file recorded elsewhere starts with to land on this cut. */
  code?: string;
  content: string;
  footage: {
    source: string; path: string; duration?: number | null; media?: "video" | "image";
    /** How it got here: picked by me, suggested by the AI draft, or found by its code. */
    via?: "pick" | "ai" | "code";
  } | null;
};
