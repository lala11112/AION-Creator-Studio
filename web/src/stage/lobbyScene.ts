// The lobby: the title screen, the series to choose from as save files, "이렇게 기록돼요" while the studio opens, 별바람's
// studio with its menu and the things in the room that can be pressed, rest mode, and the guide. It is the chosen draft (design/main-page/a.js) made to run inside the
// app: what the menu does and what the monitor shows come from the app (`LobbyState`, `LobbyApi`).
import type { SeriesSlot } from "../episode/slotRules";
import { UNITY_STOPPED, firstPick, pickVersion, targetPath, templatesOf, unityAsk, type UnityAsk, type UnityOptions, type UnityPick } from "../episode/unityRules";
import type { Cut, CutSteps } from "./cut";
import { mountGuide } from "./guide";
import { POSES, Star, again, beatOn, boardPoint, burst, calm, clamp, currentTrack, ic, img, onBeat, parallax, play, pointerPoint, rand, rotate, setSound, setTrack, sound,
  swap, video, watch, type Pose, type TrackName } from "./kit";
import { LOBBY_HTML } from "./lobbyMarkup";
import { miniGame } from "./minigame";

/** The user's own game, as the monitor in the room shows it. */
export type LobbyGame = {
  /** The clip of the game that loops on the monitor. */
  clip: string | null;
  /** That clip has just arrived. */
  fresh: boolean;
  /** One line about the game: why there is no clip, or that it is being filmed. */
  text: string | null;
  shooting: boolean;
  /** The label of the button that films a clip; null when nothing can be filmed now. */
  shoot: string | null;
  /** Another clip can be filmed over the one on the monitor. */
  again: boolean;
  /** The game can be opened in its own window. */
  play: boolean;
};
export type LobbyState = {
  /** The home data has arrived: the studio can open. */
  ready: boolean;
  error: string;
  /** Something to look at, with the button that opens settings (or, with `setup`, 준비물 챙기기). */
  note: { text: string; button: string; setup?: boolean } | null;
  /** The strong button: what it will do and its two lines. */
  primary: { kind: "connect" | "new" | "resume"; title: string; sub: string };
  /** The strong button's work is running. */
  busy: boolean;
  /** The series in use, for the chip in the top bar. */
  series: string | null;
  /** Every series as a save file, for "시리즈 고르기" after the title. */
  slots: SeriesSlot[];
  /** Settings have something to look at. */
  warn: boolean;
  /** What 별바람 says right after something good happened (a new series, a connected game). */
  flash: string | null;
  game: LobbyGame | null;
  /** "새 유니티 프로젝트": whether this PC can make one (the Unity CLI is there), whether a folder picker exists, and how far
   *  the making is while one is being made. */
  unity: { available: boolean; picker: boolean; job: { fraction: number; message: string } | null };
};
export type LobbyApi = {
  primary(): void;
  /** Work on this series from now on; false when it could not be chosen (the state's error says why). */
  pick(id: string): Promise<boolean>;
  /** Connect a game folder: when it works, its series is the one in use. */
  connect(): void;
  /** The questions that make a series without a game. */
  plain(): void;
  simple(): void;
  past(): void;
  settings(): void;
  /** 준비물 챙기기: install and sign in what is missing. */
  setup(): void;
  /** The written manual. */
  book(): void;
  /** Open the game in its own window; a refusal is thrown. */
  play(): Promise<void>;
  shoot(next: boolean): void;
  /** What a new Unity project can be made from: the Editors on this PC and their starter projects. */
  unityOptions(): Promise<UnityOptions>;
  /** Make the project and connect it as the series in use. A refusal, a failure or a stop is thrown. */
  unityCreate(ask: UnityAsk): Promise<void>;
  unityStop(): void;
  /** The folder picker for where the project goes; null when nothing was chosen. */
  unityFolder(): Promise<string | null>;
};
export type LobbyHandle = { update(state: LobbyState): void; destroy(): void };

type Scene = "title" | "select" | "lobby" | "manual";
type Say = [Pose, string, boolean?];
const TRACKS: Record<TrackName, string> = { lobby: "반짝 로비", theme: "딸깍 테마", lullaby: "별빛 자장가" };
const ORDER: TrackName[] = ["lobby", "theme", "lullaby"];
// These last for the run of the app: the intro plays once, coming back from work opens on the lobby, and the tune picked at
// the speaker and the things found in the room are kept.
let introSeen = false, reached = false;
// The questions that make a series were opened from the save files: closing them comes back there.
let backToSelect = false;
let lobbyTrack: TrackName = "lobby";
const got = new Set<string>();

const WORDS = ["개발 과정 기록", "자동 촬영", "목소리·자막·효과음", "MP4 완성", "유튜브 업로드", "포트폴리오 완성"];
const HOW: [string, Pose, string][] = [["make", "laptop", "평소처럼 게임을 만들면"], ["film", "filming", "개발 과정을 알아서 찍고"], ["edit", "recording", "목소리·자막·효과음을 입혀서"],
  ["done", "celebrate", "포트폴리오 영상 완성!"]];
const STEP_MS = 2300;
const IDLE: [Pose, string][] = [
  ["hello", "어서 와요! 오늘은 뭘 만들까요?"],
  ["thumbsup", "촬영이랑 편집은 저한테 맡겨요!"],
  ["clapper", "딸깍 한 번이면 기록 끝!"],
  ["filming", "개발하는 모습, 제가 찍어 둘게요."],
  ["idea", "오늘 만든 기능, 영상으로 남겨요!"],
  ["writing", "대본은 AI랑 같이 써 드려요."],
  ["recording", "목소리도 한 줄씩 넣으면 돼요."],
  ["question", "처음이에요? 설명서를 눌러 봐요!"],
];
const RECORD_LINE = { connect: "첫 편을 찍어 볼까요? 레디~", new: "새 편을 찍어 볼까요? 레디~", resume: "만들던 편, 이어서 찍을까요?" };
const REACT: Record<string, [Pose, boolean, string]> = {
  record: ["clapper", false, ""],
  simple: ["laptop", false, "세팅 없이 바로 만들 수 있어요!"],
  past: ["popcorn", false, "지난 편 같이 볼래요?"],
  manual: ["pointing", true, "제가 하나씩 알려 줄게요!"],   // the pose points left, so it is mirrored to point at the menu
};
const POKES: [Pose, string][] = [["celebrate", "와! 간지러워요!"], ["question", "네? 부르셨어요?"], ["thumbsup", "저는 별바람이에요. 잘 부탁해요!"], ["hello", "헤헤, 반가워요!"],
  ["idea", "아! 좋은 장면이 떠올랐어요!"]];
const TIPS = [
  "한 편씩 쌓인 영상이 그대로 개발 포트폴리오가 돼요.",
  "별바람을 마우스로 집어서 옮길 수 있어요. 의자에 내려놓아 보세요.",
  "AI는 Claude Code · Codex · Gemini 중에서 고를 수 있어요.",
  "방 안의 스피커를 누르면 브금이 바뀌어요.",
  "유니티가 없어도 간단한 게임으로 시리즈를 만들 수 있어요.",
  "지쳤을 땐 의자를 눌러요. 별바람이랑 잠깐 쉬어 갈 수 있어요.",
  "내 대사는 직접 녹음하고, 나머지는 PC 목소리가 읽어 줘요.",
  "‘AI 꾸미기’가 효과음·줌·자막을 알아서 넣어 줘요.",
  "방 안의 물건을 눌러 보세요. 별바람이 응원해 줘요.",
  "완성한 영상은 유튜브에 바로 올릴 수 있어요.",
  "화면 위의 시리즈 이름을 누르면 다른 시리즈로 바꿀 수 있어요.",
  "필요한 프로그램이 없으면 ‘딸깍 준비하기’가 한 번에 챙겨 줘요.",
];
const SLIDES = ["kv", "make", "film", "edit", "done", "rocket", "sofa"];
const PRINT1: Pose[] = ["celebrate", "thumbsup", "idea", "filming", "writing", "question"];
const REST = ["후우… 잠깐 쉬어 가요.", "쉬는 것도 개발의 일부예요.", "물 한 잔 마시고, 기지개도 쭉!", "오늘도 충분히 잘하고 있어요.", "천천히 해도 괜찮아요. 꾸준한 게 제일 세요."];
const DROPS: [Pose, string][] = [["question", "어이쿠! 깜짝이야!"], ["celebrate", "우와, 하늘을 날았어요!"], ["thumbsup", "여기가 마음에 들어요?"], ["celebrate", "한 번 더! 한 번 더!"]];
// 별바람's box stands at (483, 248) and is 444 x 592; --walk is how far 별바람 stands from the usual place, --gx/--gy the carry.
const HOME_X = 705;
const SPOT = { chair: [184, 440, 392, 750], monitor: [694, 288, 1119, 486] };   // where letting go means something, in stage pixels
const two = (n: number) => String(Math.floor(n)).padStart(2, "0");
const brief = (text: string, max = 16) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);
/** What the save-file scene shows: the series, the kinds of a new one, or the form that makes a Unity project. */
type SelView = "list" | "new" | "unity";
const SELECT_TITLE: Record<SelView, string> = {
  list: '어느 <span class="hl">시리즈</span>를<br>이어서 기록할까요?', new: '어떤 <span class="hl">시리즈</span>를<br>새로 만들까요?',
  unity: '새 <span class="hl">유니티 게임</span>을<br>만들어 볼까요?',
};
const SELECT_TIP: Record<SelView, string> = {
  list: "위아래 화살표로 고르고 Enter로 들어가요. Esc를 누르면 타이틀로 돌아가요.",
  new: "좌우 화살표로 분야를, 위아래 화살표로 종류를 골라요. Esc를 누르면 시리즈 목록으로 돌아가요.",
  unity: "이름을 쓰고 Enter를 누르면 만들기 시작해요. 유니티 에디터는 열리지 않아요.",
};
// The save-file scene opens on this view the next time (the lobby's strong button goes straight to the Unity form).
let selOpen: SelView = "list";
/** The fields other than games. They are tabs to look at for now: nothing of theirs is made yet. */
const CATS: Record<string, { name: string; icon: string; line: string; say: string }> = {
  web: { name: "웹·앱 개발 기록하기", icon: "code", line: "웹사이트나 앱을 만드는 과정을 영상으로 남겨요", say: "웹·앱 개발 기록은 준비하고 있어요!" },
  art: { name: "그림·디자인 기록하기", icon: "pencil", line: "그림이나 디자인이 완성되어 가는 과정을 영상으로 남겨요", say: "그림 그리는 과정도 곧 찍어 드릴게요. 준비 중이에요!" },
  model: { name: "3D 모델링 기록하기", icon: "cube", line: "3D 모델을 만드는 과정을 영상으로 남겨요", say: "3D 모델링 기록은 준비하고 있어요!" },
  music: { name: "음악·사운드 기록하기", icon: "music", line: "곡이나 효과음을 만드는 과정을 영상으로 남겨요", say: "음악 작업도 곧 기록할 수 있게 준비 중이에요!" },
};
const STARTER_SAY: Record<string, string> = {
  "2D": "2D는 평면 게임이에요. 처음이라면 추천해요!",
  "3D": "3D는 가볍게 시작하는 입체 게임이에요.",
  "3D 고화질": "사실적인 그래픽이에요. 좋은 PC가 필요해요.",
};
const UNITY_HELLO = "이름만 정하면 프로젝트는 제가 만들게요!";
const NEW_LINES: Record<string, [Pose, string]> = {
  connect: ["filming", "게임 폴더만 골라 주세요. 찍는 건 제가 할게요!"],
  make: ["laptop", "새로 만들어도 되고, 만들던 게임을 연결해도 돼요!"],
  simple: ["laptop", "세팅 없이 바로 만들 수 있어요!"],
  plain: ["writing", "게임이 없어도 괜찮아요. 이야기로 만들어요!"],
};
const firstLine = (text: string) => (/^.*?[.!?](?=\s)/s.exec(text)?.[0] ?? text).trim();

/** Fill `host` with the lobby and run it. `getCut` gives the "딸깍!" overlay shared with the work screen (it is mounted a
 *  moment after the lobby). The app calls `update` with the state on every change. */
export function mountLobby(host: HTMLElement, api: LobbyApi, getCut: () => Cut | null): LobbyHandle {
  host.innerHTML = LOBBY_HTML;
  const stage = host.querySelector<HTMLElement>(".stage")!;
  const $ = <T extends HTMLElement = HTMLElement>(sel: string, root: ParentNode = stage) => root.querySelector<T>(sel)!;
  const $$ = <T extends HTMLElement = HTMLElement>(sel: string, root: ParentNode = stage) => [...root.querySelectorAll<T>(sel)];
  let alive = true;
  const timers = new Set<number>();
  const later = (ms: number, f: () => void) => {
    const id = window.setTimeout(() => {
      timers.delete(id);
      if (alive) f();
    }, ms);
    timers.add(id);
    return id;
  };
  const every = (ms: number, f: () => void) => {
    const id = window.setInterval(() => { if (alive) f(); }, ms);
    timers.add(id);
    return id;
  };
  const offs: (() => void)[] = [beatOn(stage), parallax(stage), watch(stage)];
  let st: LobbyState | null = null;

  // ---------- small effects, placed in stage pixels ----------
  const point = (e: { clientX: number; clientY: number }) => pointerPoint(stage, e);
  const centre = (el: Element) => boardPoint(stage, el);
  function drop(cls: string, x: number, y: number, ms: number, text?: string) {
    const el = document.createElement("span");
    el.className = cls;
    el.style.left = `${x}px`;
    el.style.top = `${y}px`;
    el.setAttribute("aria-hidden", "true");
    if (text) el.textContent = text;
    stage.appendChild(el);
    setTimeout(() => el.remove(), ms);
    return el;
  }
  const word = (x: number, y: number, text: string, sun = false) => drop(`word${sun ? " sun" : ""}`, x, y, 1150, text);
  function hearts(x: number, y: number, count: number) {
    if (calm) return;
    for (let i = 0; i < count; i++) {
      const h = drop("heart", x + rand(-34, 34), y + rand(-16, 16), 1200 + i * 60);
      h.style.setProperty("--dx", `${rand(-70, 70).toFixed(0)}px`);
      h.style.setProperty("--dy", `${rand(-170, -80).toFixed(0)}px`);
      h.style.setProperty("--rot", `${rand(-40, 40).toFixed(0)}deg`);
      h.style.animationDelay = `${i * 60}ms`;
    }
  }
  if (!calm) {
    // every press leaves two rings, and the pointer leaves a few stars behind it
    stage.addEventListener("pointerdown", (e) => {
      const [x, y] = point(e);
      drop("ripple", x, y, 600);
      drop("ripple two", x, y, 800);
    });
    const TRAIL = ["#ffd84d", "#ff8fb1", "#37d6c6", "#ffffff", "#8ec9ff"];
    let tx = 0, ty = 0, tn = 0;
    stage.addEventListener("pointermove", (e) => {
      const [x, y] = point(e);
      if (Math.hypot(x - tx, y - ty) < 58) return;
      tx = x;
      ty = y;
      drop("trail", x, y, 720).style.background = TRAIL[tn++ % TRAIL.length];
    });
  }
  for (const p of POSES) new Image().src = img(`pose-${p}.webp`);   // the still of every pose is there before its clip is

  // ---------- title ----------
  // The band of words along the bottom: six copies, so half of it is three whole copies.
  $(".band-track").innerHTML = WORDS.map((w) => `<span>${w}</span>`).join("").repeat(6);
  const titleAlert = $("#lb-titleAlert"), startBtn = $("#lb-start");
  const startText = startBtn.lastChild!;

  // ---------- music: the title has its theme, the lobby its own tune, and the speaker in the room changes it ----------
  const trackName = $("#lb-trackName"), nowPlaying = $("#lb-nowPlaying");
  function tune(name: TrackName) {
    trackName.textContent = TRACKS[name];
    if (currentTrack() === name) return;
    setTrack(name);
    again(nowPlaying, "swap");
  }

  // ---------- the cut between scenes: the app's one "딸깍!" overlay ----------
  let scene: Scene = "title", inMs = 0;
  let introOn = false, waiting: (() => void) | null = null;
  let inGame = false, resting = false;
  let making = false;   // a Unity project is being made: nothing else starts and no scene is left
  const busy = () => introOn || !!waiting || !!getCut()?.busy || !!st?.busy || making;
  function longCut(o: CutSteps, title?: string) {
    const c = getCut();
    inMs = calm || !c ? 0 : 750;
    if (c) return c.long({ ...o, at: "lobby", title: title ?? st?.series ?? "나의 게임 개발 기록" });
    o.covered?.();
    o.mid();
    o.done?.();
  }
  function quickCut(mid: () => void, done?: () => void) {
    const c = getCut();
    inMs = calm || !c ? 0 : 300;
    if (c) return c.quick(mid, done);
    mid();
    done?.();
  }
  /** The studio opens once the app has its data; until then the press is remembered. */
  function whenReady(f: () => void) {
    if (st?.ready) return f();
    waiting = f;
    startText.textContent = "작업실을 여는 중이에요…";
    skipText.textContent = "작업실을 여는 중이에요…";
  }
  function go(next: Scene, then?: () => void) {
    if (busy() || inGame || scene === next) return;
    quickCut(() => enter(next), then);
  }
  /** Into the studio. The first time of a run "이렇게 기록돼요" shows how a recording is made while it opens; either way it
   *  ends on 딸깍!, with `title` on the slate. */
  function openStudio(title?: string, then?: () => void) {
    const open = (covered?: () => void) => whenReady(() => longCut({ covered, mid: () => enter("lobby"), done: then }, title));
    if (!introSeen && !calm) playIntro(open); else open();
  }
  /** The title's press: the save files when there is a series to choose, else straight into the studio. */
  function start() {
    if (busy() || inGame || scene !== "title") return;
    whenReady(() => {
      startText.textContent = "화면을 눌러 시작";
      if (st?.slots.length) quickCut(() => enter("select")); else openStudio();
    });
  }

  // ---------- "이렇게 기록돼요": four moving pictures in order, once, while the studio opens ----------
  const intro = $("#lb-intro"), inScreen = $("#lb-inScreen"), inSteps = $("#lb-inSteps"), inNum = $("#lb-inNum"), inCap = $("#lb-inCap"), inPct = $("#lb-inPct"),
    inBar = $("#lb-inBar");
  const skipText = $("#lb-inSkip").firstChild!;
  const inStar = Star($("#lb-inStar"), "laptop");
  inScreen.insertAdjacentHTML("beforeend", HOW.map((h) => `<video muted loop playsinline preload="metadata" poster="${img(`${h[0]}-lg.jpg`)}" src="${video(`${h[0]}-lg.mp4`)}"></video>`).join(""));
  inSteps.innerHTML = HOW.map((h, i) => `<li><b>${i + 1}</b><span>${h[2]}</span></li>`).join("");
  const inVids = $$<HTMLVideoElement>("video", inScreen), inItems = [...inSteps.children];
  let introStep = -1, introEnd: ((covered: () => void) => void) | null = null, introArmed = 0;
  function introShow(n: number) {
    introStep = n;
    inVids.forEach((v, i) => {
      v.classList.toggle("on", i === n);
      if (i === n) {
        try { v.currentTime = 0; } catch { /* not loaded yet */ }
        v.play().catch(() => undefined);
      } else later(500, () => { if (introStep !== i) v.pause(); });
    });
    inItems.forEach((li, i) => {
      li.classList.toggle("on", i === n);
      li.classList.toggle("done", i < n);
    });
    inNum.textContent = String(n + 1);
    again(inNum, "swap");
    swap(inCap, HOW[n][2]);
    inStar.show(HOW[n][1]);
    if (n) play(n === HOW.length - 1 ? "ding" : "pop1");
  }
  // end(covered): what happens when it is over or skipped. covered() takes the intro away once something else hides the stage.
  function playIntro(end: (covered: () => void) => void) {
    introSeen = true;
    introOn = true;
    introEnd = end;
    if (scene === "lobby") {
      clearInterval(idleTimer);
      hush();
    }
    intro.hidden = false;
    inStar.wake();
    introShow(0);
    play("whoosh1");
    const t0 = performance.now(), total = STEP_MS * HOW.length;
    introArmed = t0 + 350;   // the press that opened it must not skip it
    const frame = (t: number) => {
      if (!introOn || !alive) return;
      const k = clamp((t - t0) / total, 0, 1);
      inBar.style.setProperty("--p", k.toFixed(3));
      inPct.textContent = `${Math.round(k * 100)}%`;
      const n = Math.min(HOW.length - 1, Math.floor(k * HOW.length));
      if (n !== introStep) introShow(n);
      if (k >= 1) return void later(300, endIntro);
      requestAnimationFrame(frame);
    };
    frame(t0);
  }
  function closeIntro() {
    intro.hidden = true;
    inVids.forEach((v) => v.pause());
    inStar.rest();
  }
  function endIntro() {
    if (!introOn) return;
    introOn = false;
    const end = introEnd;
    introEnd = null;
    end?.(closeIntro);
  }
  intro.addEventListener("click", () => { if (performance.now() > introArmed) endIntro(); });
  $("#lb-howBtn").addEventListener("click", () => {
    if (busy() || inGame || resting) return;
    if (calm) return tell("게임을 만들면 알아서 찍고, 목소리와 자막을 입혀 영상으로 만들어요!");
    // seen again from the lobby: it ends on 딸깍! as well, and the lobby moves in afresh
    playIntro((covered) => longCut({ covered, mid: () => {
      stage.dataset.scene = "none";
      void stage.offsetWidth;
      enter("lobby");
    } }));
  });

  // ---------- lobby: 별바람 talks, reacts to the menu, and can be poked ----------
  const star = Star($("#lb-star"), "hello");
  const sayBox = $("#lb-say"), sayText = $("#lb-sayText");
  let view: "menu" | "room" = "menu", sayTimer = 0, greetTimer = 0, pepTimer = 0, quietUntil = 0;
  function say(text: string, ms = 0, keep = false) {
    clearTimeout(sayTimer);
    clearTimeout(greetTimer);
    if (!keep) clearTimeout(pepTimer);
    sayText.textContent = text;
    sayBox.classList.remove("quiet");
    again(sayBox, "pop");
    if (ms) sayTimer = later(ms, () => sayBox.classList.add("quiet"));
  }
  function hush() {
    clearTimeout(sayTimer);
    clearTimeout(pepTimer);
    sayBox.classList.add("quiet");
  }
  const tell = (text: string, keep = false) => say(text, view === "room" ? 4200 : 0, keep);   // while looking around the room the bubble steps aside again
  const hold = (ms: number) => { quietUntil = Math.max(quietUntil, performance.now() + ms); };   // no small talk for a while
  // Two lines in a row: a light one first, then a word of encouragement. Each is [pose, line, mirrored].
  function pep(a: Say, b: Say, gap = 2700) {
    star.act(a[0], gap + 300, a[2]);
    tell(a[1]);
    hold(gap + 5600);
    pepTimer = later(gap, () => {
      star.act(b[0], 3800, b[2]);
      tell(b[1], true);
      if (!calm) star.hop();
    });
  }
  let idleAt = 0, idleTimer = 0, hovering = false, asleep = false;
  type Drag = { id: number; x0: number; y0: number; x: number; y: number; t: number; on: boolean; vx: number; a: number; w: number; gx: number; gy: number; ox: number; oy: number };
  let drag: Drag | null = null;
  function idle() {
    if (hovering || asleep || inGame || resting || drag || busy() || stage.dataset.rec === "on" || stage.dataset.party === "on" || performance.now() < quietUntil) return;
    idleAt = (idleAt + 1) % IDLE.length;
    star.act(IDLE[idleAt][0], 4400);
    tell(IDLE[idleAt][1]);
  }

  const record = $<HTMLButtonElement>('[data-act="record"]');
  for (const m of $$(".m")) {
    const act = m.dataset.act ?? "";
    const r = REACT[act];
    const on = () => {
      if (drag) return;
      hovering = true;
      star.hold(r[0], r[1]);
      star.root.style.setProperty("--lean", "2.5deg");
      tell(act === "record" ? RECORD_LINE[st?.primary.kind ?? "connect"] : r[2]);
    };
    const off = () => {
      if (!hovering) return;
      hovering = false;
      star.release();
      star.root.style.setProperty("--lean", "0deg");
    };
    m.addEventListener("pointerenter", on);
    m.addEventListener("pointerleave", off);
    m.addEventListener("focus", on);
    m.addEventListener("blur", off);
    m.addEventListener("pointermove", (e) => {   // a light under the pointer
      const b = m.getBoundingClientRect();
      m.style.setProperty("--px", `${(((e.clientX - b.left) / b.width) * 100).toFixed(1)}%`);
      m.style.setProperty("--py", `${(((e.clientY - b.top) / b.height) * 100).toFixed(1)}%`);
    });
  }
  // "기록 시작하기": the app connects a game, makes an episode or opens the one in the making, and the work screen takes over.
  record.addEventListener("click", () => {
    if (busy()) return;
    const kind = st?.primary.kind ?? "connect";
    if (kind === "connect" && st?.unity.available) {   // a project can be made on this PC: the form, with the folder picker one press away
      if (inGame || resting) return;
      selOpen = "unity";
      return go("select");
    }
    if (kind === "connect") {
      star.act("question", 3000);
      tell("먼저 내 게임 폴더를 골라 주세요!");
    } else {
      star.act("celebrate", 3000);
      star.hop();
      const [x, y] = centre(record);
      burst(stage, x, y, 30);
      tell("좋아요! 딸깍, 기록을 시작해요!");
    }
    api.primary();
  });
  $('[data-act="simple"]').addEventListener("click", () => {
    if (busy()) return;
    star.act("idea", 2800);
    tell("어떤 게임을 만들까요? 이름부터 지어요!");
    api.simple();
  });
  $('[data-act="past"]').addEventListener("click", () => {
    if (busy()) return;
    star.act("thumbsup", 2800);
    tell("그동안 만든 편을 모아 뒀어요!");
    api.past();
  });
  $('[data-act="manual"]').addEventListener("click", () => go("manual"));
  const settingsBtn = $("#lb-settings");
  settingsBtn.addEventListener("click", () => api.settings());
  $("#lb-series").addEventListener("click", () => {
    if (!busy() && !inGame && !resting) play("click");
    go("select");
  });
  $("#lb-noteBtn").addEventListener("click", () => (st?.note?.setup ? api.setup() : api.settings()));

  const poke = $("#lb-poke");
  let pokes = 0, dragged = false;
  poke.addEventListener("click", (e) => {
    if (dragged) {   // that was a carry, not a poke
      dragged = false;
      return;
    }
    const [x, y] = e.detail ? point(e) : centre(poke);
    play("pop2");
    star.hop();
    if (asleep) {
      nap(false);
      star.act("question", 2600);
      tell("으음… 저 안 잤어요!");
      nap(true, 9000);
      hearts(x, y - 30, 2);
      return;
    }
    const [pose, line] = POKES[pokes++ % POKES.length];
    star.act(pose, 2600);
    tell(line);
    hearts(x, y - 40, pokes % 5 === 0 ? 10 : 3);
  });
  timers.add(rotate($("#lb-tip"), TIPS, 6));

  // ---------- lobby: looking around the room ----------
  const lobby = $(".lobby"), plate = $("#lb-plate"), menu = $("#lb-menu"), roomBtn = $("#lb-roomBtn"), roombar = $(".roombar");
  const hots = $$<HTMLButtonElement>(".hot");
  for (const h of hots) h.tabIndex = -1;   // the menu comes first for the keyboard; the room's things join in while looking around
  if (!calm) {
    for (let i = 0; i < 14; i++) {   // dust in the sunlight (fireflies at night)
      const m = document.createElement("i");
      m.className = "mote";
      m.style.cssText = `left:${rand(180, 1260).toFixed(0)}px;top:${rand(140, 780).toFixed(0)}px;animation-duration:${rand(7, 13).toFixed(1)}s;animation-delay:${
        (-rand(0, 12)).toFixed(1)}s`;
      lobby.insertBefore(m, $(".viewfinder"));
    }
  }
  function setView(next: "menu" | "room", silent = false) {
    if (view === next) return;
    view = next;
    stage.dataset.view = next;
    const room = next === "room";
    roomBtn.setAttribute("aria-pressed", String(room));
    $("span", roomBtn).textContent = room ? "메뉴로 돌아가기" : "방 구경하기";
    roomBtn.querySelector("use")!.setAttribute("href", room ? "#i-list" : "#i-eye");
    for (const el of [plate, menu]) el.inert = room;
    for (const h of hots) h.tabIndex = room ? 0 : -1;
    if (!room) {   // back between the panels
      closeGames();
      walkTo(walk);
    }
    play("whoosh1");
    if (silent) return;
    if (room) say("천천히 구경해요! 반짝이는 걸 눌러 봐요.", 4600); else say(IDLE[idleAt][1]);
  }
  roomBtn.addEventListener("click", () => setView(view === "room" ? "menu" : "room"));

  // how many kinds of things have been pressed
  const KINDS = [...new Set(hots.map((h) => h.dataset.hot ?? ""))];
  const tally = $("#lb-tally"), tallyDots = $("i", tally);
  $("#lb-tallyAll").textContent = String(KINDS.length);
  tallyDots.innerHTML = KINDS.map(() => "<u></u>").join("");
  function showTally() {
    for (const h of hots) h.classList.toggle("found", got.has(h.dataset.hot ?? ""));
    $("b", tally).textContent = String(got.size);
    [...tallyDots.children].forEach((d, i) => d.classList.toggle("on", i < got.size));
  }
  showTally();
  function found(kind: string) {
    if (got.has(kind)) return;
    got.add(kind);
    showTally();
    again(tally, "pop");
    if (got.size === KINDS.length) {
      later(6400, () => {
        if (resting || inGame || scene !== "lobby") return;
        burst(stage, 720, 320, 70);
        play("success");
        star.act("celebrate", 4200);
        say("방 안 장난을 전부 찾았어요! 대단해요!", 5200);
      });
    }
  }
  function label(b: HTMLElement, text: string, name = "") {
    $(".hot-tag", b).textContent = text;
    b.setAttribute("aria-label", (name ? `${name}: ` : "") + text);
  }
  function jump(b: HTMLElement) {
    again(b, "jump");
    later(620, () => b.classList.remove("jump"));
  }

  // night: after a while 별바람 dozes off
  let napTimer = 0;
  function nap(yes: boolean, after = 6500) {
    clearTimeout(napTimer);
    if (!yes) {
      if (asleep) {
        asleep = false;
        star.setBase("hello");
      }
      return;
    }
    napTimer = later(after, () => {
      if (stage.dataset.time !== "night" || inGame || resting || drag) return;
      asleep = true;
      star.setBase("sleepy");
      hush();
    });
  }
  function setTime(night: boolean, b: HTMLElement = $('[data-hot="window"]')) {
    stage.dataset.time = night ? "night" : "day";
    label(b, night ? "낮으로 바꾸기" : "밤으로 바꾸기", "창문");
    if (night) {
      play("sparkle");
      pep(["hello", "밤이 됐어요. 오늘도 수고 많았어요!"], ["thumbsup", "밤샘은 조금만! 내일의 당신이 고마워할 거예요."]);
      nap(true, 11000);
    } else {
      nap(false);
      play("ding");
      pep(["hello", "좋은 아침! 새 하루예요."], ["celebrate", "오늘의 한 걸음이 한 편이 돼요!"]);
    }
  }

  // the projector screen: the pictures 별바람 has taken, one after another
  const cloth = $(".ps-cloth"), slideEls = [$<HTMLImageElement>("#lb-slideA"), $<HTMLImageElement>("#lb-slideB")];
  let slideAt = 0, slideOn = 0, slideTimer = 0;
  function nextSlide() {
    slideAt = (slideAt + 1) % SLIDES.length;
    const next = slideEls[1 - slideOn];
    next.src = img(`${SLIDES[slideAt]}.jpg`);
    if (!calm) again(cloth, "change");
    slideEls[slideOn].classList.remove("on");
    next.classList.add("on");
    slideOn = 1 - slideOn;
  }

  const print1 = $("#lb-print1"), recTime = $("#lb-recTime"), speaker = $("#lb-speaker");
  let p1 = 0, recTick = 0, partyTimer = 0;
  function reprint(el: HTMLElement, url: string) {
    again(el, "flip");
    later(calm ? 0 : 240, () => { el.style.backgroundImage = `url(${url})`; });
  }

  // What the things in the room do. Most of them have no use at all, so 별바람 answers with a word of encouragement.
  const HOT: Record<string, (b: HTMLElement, x: number, y: number) => void> = {
    window(b) { setTime(stage.dataset.time !== "night", b); },
    ringlight(b) {
      const on = stage.dataset.ring !== "on";
      stage.dataset.ring = on ? "on" : "off";
      label(b, on ? "링 조명 끄기" : "링 조명 켜기");
      play(on ? "pop2" : "pop1");
      if (on) pep(["thumbsup", "조명 켜졌어요! 주인공은 당신이에요."], ["celebrate", "서툰 과정도 다 빛나는 장면이 될 거예요!"]); else tell("조명을 껐어요.");
    },
    lamp(b) {
      const on = stage.dataset.lamp !== "on";
      stage.dataset.lamp = on ? "on" : "off";
      label(b, on ? "스탠드 끄기" : "스탠드 켜기");
      play(on ? "pop2" : "pop1");
      if (on) pep(["writing", "밤늦게까지 고생이 많아요."], ["thumbsup", "이 불빛 아래 시간들이 전부 실력으로 쌓여요!"]); else tell("스탠드를 껐어요.");
    },
    camera() {
      if (stage.dataset.rec === "on") return;
      stage.dataset.rec = "on";
      play("click");
      star.act("filming", 3600);
      tell("카메라 앞에 서는 건 처음은 두렵죠!");
      hold(9000);
      const t0 = performance.now();
      recTick = every(66, () => {
        const s = (performance.now() - t0) / 1000;
        recTime.textContent = `00:0${Math.floor(s)}:${String(Math.floor((s % 1) * 30)).padStart(2, "0")}`;
      });
      later(3300, () => {
        clearInterval(recTick);
        stage.dataset.rec = "off";
        if (!calm) drop("snap", 0, 0, 400);
        play("success");
        const [x, y] = centre(poke);
        burst(stage, x, y - 120, 30);
        star.act("celebrate", 3800);
        if (!calm) star.hop();
        tell("하지만 곧 익숙해질 겁니다! 당신은 슈퍼스타니까!");
      });
    },
    clapper(b, x, y) {
      play("click");
      jump(b);
      drop("mini-clack", x + 50, y - 96, 1000, "딸깍!");
      burst(stage, x, y - 40, 16);
      pep(["clapper", "딸깍! 시작이 반이에요."], ["thumbsup", "오늘 한 컷이 내일의 포트폴리오가 돼요!"]);
    },
    trophy(b, x, y) {
      jump(b);
      burst(stage, x, y, 40);
      play("success");
      pep(["question", "이 트로피요? 아직 주인이 없어요."], ["celebrate", "첫 편을 완성하는 날, 당신 이름을 새길게요!"]);
    },
    robot(b, x, y) {
      jump(b);
      word(x, y + 92, "삐빅!");
      play("pop2");
      pep(["writing", "삐빅! 어려운 건 AI한테 맡겨요."], ["idea", "당신은 만들고 싶은 것만 생각하면 돼요!"]);
    },
    cat(b, x, y) {
      jump(b);
      word(x, y + 84, "야옹~", true);
      play("pop1");
      pep(["question", "야옹~ 오늘은 좀 지쳤나요?"], ["thumbsup", "한 줄만 고쳐도 어제보다 앞서 있는 거예요!"]);
    },
    dino(b, x, y) {
      jump(b);
      word(x, y + 80, "크앙!");
      play("pop2");
      pep(["question", "크앙! 버그는 누구한테나 무서워요."], ["idea", "하지만 잡을 때마다 실력은 쑥쑥 자라요!"]);
    },
    poster1() {
      p1 = (p1 + 1) % PRINT1.length;
      reprint(print1, img(`pose-${PRINT1[p1]}.webp`));
      play("whoosh1");
      star.act(PRINT1[p1], 3000);
      tell("포스터랑 똑같이 따라 해 볼게요!");
    },
    screen() {
      nextSlide();
      clearInterval(slideTimer);
      slideTimer = every(10000, nextSlide);
      play("whoosh1");
      pep(["pointing", "이 장면들, 전부 당신이 만든 거예요.", true], ["thumbsup", "지나고 보면 꽤 멀리 왔죠?"]);
    },
    bulbs() {
      clearTimeout(partyTimer);
      stage.dataset.party = "on";
      play("success");
      star.act("celebrate", 8000);
      tell("파티 타임! 가끔은 신나게 놀아요!");
      pepTimer = later(3200, () => tell("잘 쉬고 잘 노는 사람이 끝까지 만들어요!", true));
      partyTimer = later(8000, () => { stage.dataset.party = "off"; });
    },
    speaker(_b, x, y) {
      lobbyTrack = ORDER[(ORDER.indexOf(lobbyTrack) + 1) % ORDER.length];
      if (!sound()) setSound(true);
      tune(lobbyTrack);
      play("pop2");
      again(speaker, "bump");
      word(x, y - 96, `♪ ${TRACKS[lobbyTrack]}`, true);
      pep(["recording", `♪ 지금 곡은 ‘${TRACKS[lobbyTrack]}’예요.`], ["thumbsup", "좋아하는 음악이랑 같이 만들면 더 즐겁죠!"]);
    },
    chair() { startRest(); },
    monitor() { openMonitor(); },
  };
  $(".room-art").addEventListener("click", (e) => {
    const b = (e.target as Element).closest<HTMLElement>(".hot");
    const kind = b?.dataset.hot;
    if (!b || !kind || resting) return;
    if (asleep && kind !== "window") {   // a noise in the room wakes 별바람 for a while
      nap(false);
      nap(true, 12000);
    }
    found(kind);
    const [x, y] = centre(b);
    HOT[kind]?.(b, x, y);
  });
  offs.push(onBeat(() => {   // party lights: confetti on every beat
    if (scene === "lobby" && stage.dataset.party === "on") burst(stage, rand(140, 1300), rand(110, 260), 10);
  }));

  // ---------- lobby: rest mode. A chair starts it: the room dims, a lullaby plays, 별바람 sits down with a warm drink. ----------
  const restStar = Star($("#lb-restStar"), "rest"), restSay = $("#lb-restSay"), restTime = $("#lb-restTime");
  let restTick = 0, restSayTimer = 0;
  function restTell(text: string, ms = 0) {
    restSay.textContent = text;
    restSay.classList.remove("quiet");
    again(restSay, "pop");
    clearTimeout(restSayTimer);
    if (ms) restSayTimer = later(ms, () => restSay.classList.add("quiet"));
  }
  function startRest() {
    if (resting || inGame || busy()) return;
    resting = true;
    nap(false);
    hush();
    closeGames();
    stage.dataset.rest = "on";
    for (const el of [plate, menu, roombar]) el.inert = true;
    for (const h of hots) h.tabIndex = -1;
    star.rest();
    restStar.wake();
    play("sparkle");
    tune("lullaby");
    const t0 = performance.now();
    let line = 0;
    restTime.textContent = "00:00";
    restSay.classList.add("quiet");
    later(900, () => { if (resting) restTell(REST[0]); });
    restTick = every(1000, () => {
      const s = Math.floor((performance.now() - t0) / 1000);
      restTime.textContent = `${two(s / 60)}:${two(s % 60)}`;
      if (s % 9 === 0) {
        line = (line + 1) % REST.length;
        restTell(REST[line]);
      }
    });
  }
  function endRest(silent = false) {
    if (!resting) return;
    resting = false;
    clearInterval(restTick);
    clearTimeout(restSayTimer);
    stage.dataset.rest = "off";
    restSay.classList.add("quiet");
    restStar.rest();
    const room = view === "room";
    plate.inert = menu.inert = room;
    roombar.inert = false;
    for (const h of hots) h.tabIndex = room ? 0 : -1;
    if (silent) return;
    star.wake();
    tune(lobbyTrack);
    play("ding");
    star.act("celebrate", 3200);
    if (!calm) star.hop();
    tell("충전 완료! 다시 달려 볼까요?");
    hold(6000);
  }
  $("#lb-restEnd").addEventListener("click", () => endRest());
  $("#lb-restVeil").addEventListener("click", (e) => {
    const [x, y] = point(e);
    if (!e.detail || (Math.abs(x - 285) < 150 && Math.abs(y - 500) < 200)) endRest();   // on 별바람 and the chair: enough rest
    else restTell("다 쉬었으면 저를 눌러 주세요.", 3400);
  });

  // ---------- lobby: 별바람 can be picked up and carried. Let go and 별바람 drops to the floor there. ----------
  const move = $(".star-move", star.root);
  const chairHot = $('[data-hot="chair"]'), monitorHot = $('[data-hot="monitor"]');
  let walk = 0, drops = 0;
  const reach = () => (view === "room" ? [150, 1290] : [560, 850]);   // how far the middle of 별바람 may stand
  function walkTo(offset: number) {
    const [a, b] = reach();
    walk = clamp(HOME_X + offset, a, b) - HOME_X;
    star.root.style.setProperty("--walk", `${walk.toFixed(0)}px`);
  }
  const over = (spot: number[], x: number, y: number) => x > spot[0] && x < spot[2] && y > spot[1] && y < spot[3];
  function aim(x: number, y: number) {   // the chair or the monitor under the pointer lights up
    const which = !drag?.on ? "" : over(SPOT.chair, x, y) ? "chair" : over(SPOT.monitor, x, y) ? "monitor" : "";
    chairHot.classList.toggle("aim", which === "chair");
    monitorHot.classList.toggle("aim", which === "monitor");
    return which;
  }
  function carry(d: Drag) {
    d.gx = clamp(d.x - d.ox - 483 - walk, 110 - HOME_X - walk, 1330 - HOME_X - walk);
    d.gy = clamp(d.y - d.oy - 248, -250, 0);
    const s = star.root.style;
    s.setProperty("--gx", `${d.gx.toFixed(1)}px`);
    s.setProperty("--gy", `${d.gy.toFixed(1)}px`);
    s.setProperty("--lift", (-d.gy / 250).toFixed(2));
  }
  function swing() {   // the body trails behind the hand like a pendulum
    const d = drag;
    if (!d?.on || !alive) return;
    d.w += (clamp(d.vx * 30, -30, 30) - d.a) * 0.1;
    d.w *= 0.88;
    d.a += d.w;
    d.vx *= 0.9;
    star.root.style.setProperty("--swing", `${d.a.toFixed(2)}deg`);
    requestAnimationFrame(swing);
  }
  poke.addEventListener("pointerdown", (e) => {
    dragged = false;
    if (e.button || inGame || resting || busy() || scene !== "lobby") return;
    const [x, y] = point(e);
    drag = { id: e.pointerId, x0: x, y0: y, x, y, t: performance.now(), on: false, vx: 0, a: 0, w: 0, gx: 0, gy: 0, ox: 0, oy: 0 };
    try { poke.setPointerCapture(e.pointerId); } catch { /* the pointer is gone already */ }
  });
  poke.addEventListener("pointermove", (e) => {
    const d = drag;
    if (!d || e.pointerId !== d.id) return;
    const [x, y] = point(e);
    if (!d.on) {
      if (Math.hypot(x - d.x0, y - d.y0) < 8) return;
      // picked up: remember where on the body the hand is, so 별바람 hangs and swings from that point
      const r = move.getBoundingClientRect(), s = stage.getBoundingClientRect(), k = stage.offsetWidth / s.width;
      d.ox = clamp(d.x0 - (r.left - s.left) * k, 60, 384);
      d.oy = clamp(d.y0 - (r.top - s.top) * k, 30, 560);
      d.on = true;
      dragged = true;
      hovering = false;
      nap(false);
      hush();
      closeGames();
      move.style.transformOrigin = `${d.ox.toFixed(0)}px ${d.oy.toFixed(0)}px`;
      star.root.style.setProperty("--lean", "0deg");
      star.root.classList.add("held");
      star.hold("held");
      play("pop1");
      if (!calm) requestAnimationFrame(swing);
    }
    const now = performance.now(), dt = Math.max(8, now - d.t);
    d.vx = d.vx * 0.6 + ((x - d.x) / dt) * 0.4;
    d.x = x;
    d.y = y;
    d.t = now;
    carry(d);
    aim(x, y);
  });
  function letGo(e: PointerEvent) {
    const d = drag;
    if (!d || e.pointerId !== d.id) return;
    const which = aim(d.x, d.y);
    drag = null;
    aim(0, 0);
    try { poke.releasePointerCapture(d.id); } catch { /* already released */ }
    if (!d.on) return;   // a plain press: the click pokes
    const s = star.root.style;
    star.root.classList.remove("held");
    star.root.classList.add("drop");
    walkTo(walk + d.gx);
    s.setProperty("--gx", "0px");
    s.setProperty("--gy", "0px");
    s.setProperty("--swing", "0deg");
    s.setProperty("--lift", "0");
    const landed = () => {   // hangs until the feet are down
      star.release();
      star.root.classList.remove("drop");
      move.style.transformOrigin = "";
    };
    if (which === "chair") {
      landed();
      found("chair");
      return startRest();
    }
    if (which === "monitor") {
      landed();
      found("monitor");
      return openMonitor();
    }
    later(calm ? 0 : 400, () => {
      landed();
      play("pop2");
      const [x, y] = centre(poke);
      burst(stage, x, y + 250, 12);
      const [pose, line] = DROPS[drops++ % DROPS.length];
      star.act(pose, 2800);
      tell(line);
      hold(5000);
      if (stage.dataset.time === "night") nap(true, 9000);
    });
  }
  poke.addEventListener("pointerup", letGo);
  poke.addEventListener("pointercancel", letGo);

  // ---------- lobby: the monitor. The user's own game loops on it; until there is one, 별바람 plays a little game there. ----------
  const small = miniGame($("#lb-game"), stage);
  const clip = $<HTMLVideoElement>("#lb-clip"), monNote = $("#lb-monNote");
  const gamesBox = $("#lb-games"), gamesList = $("#lb-gamesList"), gamesSay = $("#lb-gamesSay");
  // into the screen: 별바람 shrinks onto the first ledge of the game, and comes back out the same way
  let diving: Animation | null = null;
  function dive(then: () => void) {
    star.hold("celebrate");
    star.hop();
    later(1000, () => play("whoosh1"));
    diving = move.animate([
      { transform: "translate(0px, 0px) scale(1) rotate(0deg)", opacity: 1 },
      { transform: "translate(8px, -210px) scale(.5) rotate(200deg)", opacity: 1, offset: 0.55 },
      { transform: "translate(19px, -125px) scale(.04) rotate(360deg)", opacity: 1, offset: 0.96 },
      { transform: "translate(19px, -125px) scale(.02) rotate(360deg)", opacity: 0 },
    ], { duration: 720, delay: 1100, easing: "cubic-bezier(.5, 0, .75, .5)", fill: "forwards" });
    later(1100, () => star.root.classList.add("away"));
    later(1820, then);
  }
  function surface(line: string, pose: Pose = "celebrate") {
    diving?.cancel();
    diving = null;
    star.root.classList.remove("away");
    if (!calm) {
      move.animate([
        { transform: "translate(19px, -125px) scale(.02) rotate(-300deg)", opacity: 0 },
        { transform: "translate(17px, -122px) scale(.1) rotate(-260deg)", opacity: 1, offset: 0.08 },
        { transform: "translate(6px, -90px) scale(1.1) rotate(0deg)", opacity: 1, offset: 0.65 },
        { transform: "translate(0px, 0px) scale(1) rotate(0deg)", opacity: 1 },
      ], { duration: 620, easing: "cubic-bezier(.22, 1, .36, 1)" });
    }
    play("pop2");
    star.act(pose, 3200);
    say(line, 5200);
    hold(6000);
    inGame = false;
    if (stage.dataset.time === "night") nap(true, 9000);
  }
  // No game of your own on the monitor yet: 별바람 jumps into the one drawn there and plays a round.
  function playGame() {
    if (inGame) return;
    inGame = true;
    if (view !== "room") setView("room", true);   // the menu would hide the goal flag
    nap(false);
    walkTo(0);
    small.ready();
    const after = st?.game ? "클리어! 내 게임을 찍으면 여기에 내 게임이 나와요." : "클리어! 첫 게임을 만들면 여기서 바로 해 볼 수 있어요.";
    if (calm) {   // no jumping about: straight to the end of the round
      small.finish();
      small.cleared();
      tell(after);
      later(2200, () => {
        small.reset();
        inGame = false;
      });
      return;
    }
    say(st?.game ? "아직 찍어 둔 장면이 없으니, 제가 먼저 들어가 볼게요!" : "아직 만든 게임이 없으니, 제가 먼저 들어가 볼게요!", 1100);
    dive(() => {
      play("pop1");
      small.play(() => {
        small.cleared();
        later(1500, () => {
          small.reset();
          surface(after);
        });
      });
    });
  }
  function closeGames() { gamesBox.hidden = true; }
  const row = (act: string, icon: string, title: string, note: string, go: string) =>
    `<button class="g" data-do="${act}" data-hover="pop1"><span class="g-ico">${ic(icon)}</span><span class="g-txt"><b>${title}</b><small>${note}</small></span><span class="g-play">${
      ic(act === "play" ? "play" : "arrow", act === "play" ? "solid" : "")}${go}</span></button>`;
  function drawGames() {
    const g = st?.game;
    if (!g) return closeGames();
    gamesList.innerHTML = (g.play ? row("play", "pad", "게임 해보기", "게임 창이 따로 열려요", "해보기") : "") +
      (g.shoot ? row("shoot", "film", g.shoot, "모니터에 띄울 장면을 찍어요", "찍기") : "") +
      (g.again ? row("again", "redo", "새로 찍기", "다른 장면으로 다시 찍어요", "찍기") : "");
    gamesSay.textContent = g.shooting ? "내 게임을 찍고 있어요. 끝나면 모니터에 나와요." : g.text ?? (g.clip ? "모니터에 나오는 건 내 게임을 찍은 장면이에요." : "");
  }
  function openMonitor() {
    if (inGame || resting || busy()) return;
    const g = st?.game;
    // nothing of the user's to show or to do there yet: the little game
    if (!g || (!g.clip && !g.shoot && !g.shooting && !g.play)) return playGame();
    if (view !== "room") setView("room", true);
    nap(false);
    drawGames();
    gamesBox.hidden = false;
    play("pop2");
    walkTo(-300);   // out from behind the list, pointing at it
    star.act("pointside", 6000, true);
    tell(g.clip ? "내 게임이 모니터에 나오고 있어요!" : g.shooting ? "지금 내 게임을 찍고 있어요!" : "내 게임을 찍어서 모니터에 띄워 볼까요?");
    hold(9000);
  }
  // [해보기]: 별바람 jumps into the monitor and the game opens in its own window.
  function startGame() {
    if (inGame) return;
    inGame = true;
    closeGames();
    walkTo(0);
    const run = () => {
      api.play().then(
        () => later(700, () => surface("게임 창이 열렸어요! 노는 장면도 영상으로 남길 수 있어요.")),
        (e: Error) => surface(firstLine(e.message), "question"),
      );
    };
    if (calm) return run();
    say("내 게임 속으로 들어가요!", 1100);
    dive(run);
  }
  gamesList.addEventListener("click", (e) => {
    const act = (e.target as Element).closest<HTMLElement>(".g")?.dataset.do;
    if (!act) return;
    if (act === "play") return startGame();
    api.shoot(act === "again");
    star.act("filming", 3600);
    tell("내 게임을 찍어 올게요. 잠깐만요!");
  });
  $("#lb-gamesClose").addEventListener("click", () => {
    closeGames();
    walkTo(0);
    star.release();
    tell("언제든 모니터를 눌러요!");
  });
  function showGame(g: LobbyGame | null, was: LobbyGame | null) {
    if ((g?.clip ?? null) !== (was?.clip ?? null)) {
      clip.hidden = !g?.clip;
      if (g?.clip) {
        clip.src = g.clip;
        if (scene === "lobby" && !calm) clip.play().catch(() => undefined);
      } else clip.removeAttribute("src");
    }
    const note = !g ? "" : g.shooting ? "찍는 중…" : g.clip ? "" : g.text ?? "";
    monNote.hidden = !note;
    monNote.textContent = note;
    label(monitorHot, g?.clip || g?.shoot || g?.shooting ? "내 게임 보기" : "게임 속으로 들어가기", "모니터");
    if (!gamesBox.hidden) drawGames();
    if (g?.fresh && !was?.fresh && scene === "lobby") {   // the first clip of the game has just arrived
      const [x, y] = centre(clip);
      burst(stage, x, y, 40);
      play("success");
      star.act("celebrate", 3600);
      tell("내 게임이 모니터에 나왔어요!");
      hold(7000);
    }
  }

  // ---------- the guide ----------
  const guide = mountGuide(stage, { later, drop, shown: () => scene === "manual", finish: finishGuide });
  function finishGuide() {
    go("lobby", () => {
      guide.rewind();
      star.act("clapper", 3600);
      say("준비됐죠? 첫 편을 만들어 봐요!", view === "room" ? 4200 : 0);
      if (!calm) {
        record.animate([{ transform: "skewX(-7deg)" }, { transform: "skewX(-7deg) translateX(-26px) scale(1.06)" }, { transform: "skewX(-7deg) translateX(-6px)" }, { transform: "skewX(-7deg)" }],
          { duration: 900, iterations: 2, easing: "cubic-bezier(.22, 1, .36, 1)", delay: 500 });
      }
    });
  }
  $("#lb-mnClose").addEventListener("click", () => go("lobby"));
  $("#lb-mnBook").addEventListener("click", () => api.book());

  // ---------- select: every series is a save file; choosing one opens its studio ----------
  const selBox = $(".select"), files = $("#lb-selFiles"), selTitle = $("#lb-selTitle"), selAlert = $("#lb-selAlert"), selSay = $("#lb-selSay"), selSayText = $("#lb-selSayText");
  const selTip = $("#lb-selTip");
  const selStar = Star($("#lb-selStar"), "hello");
  let picking = false, drawn = "";
  function selTell(text: string) {
    selSayText.textContent = text;
    selSay.classList.remove("quiet");
    again(selSay, "pop");
  }
  const shownFiles = () => $$(".file", selBox).filter((f) => f.offsetParent !== null);
  /** The file the cursor is on: it stays lit until another one is pointed at, and 별바람 says a word about it. */
  function mark(btn: HTMLElement | null, quiet = false) {
    for (const f of $$(".file", selBox)) f.classList.toggle("on", f === btn);
    if (!btn || quiet || picking) return;
    const opt = btn.dataset.new, s = st?.slots.find((x) => x.id === btn.dataset.id);
    if (opt) {
      const line = NEW_LINES[opt === "connect" && st?.unity.available ? "make" : opt];
      selStar.hold(line[0]);
      selTell(line[1]);
    } else if (!s) {
      selStar.hold("idea");
      selTell("새 게임 이야기를 시작해 볼까요?");
    } else if (s.resume) {
      selStar.hold("clapper");
      selTell(`«${brief(s.resume)}» 편, 이어서 찍을까요?`);
    } else if (!s.count) {
      selStar.hold("thumbsup");
      selTell("첫 편을 만들 차례예요. 같이 시작해요!");
    } else {
      selStar.hold("filming");
      selTell(`벌써 ${s.count}편이나 만들었네요! 다음 편을 찍으러 가요.`);
    }
  }
  function drawFiles(slots: SeriesSlot[]) {
    const key = JSON.stringify(slots);
    if (key === drawn || picking) return;   // a file that was just chosen keeps its place and its stamp until the cut hides it
    const lit = $(".file.on", files)?.dataset.id, focused = (document.activeElement as HTMLElement | null)?.closest<HTMLElement>(".sel-files .file")?.dataset.id;
    const fresh = !drawn;
    drawn = key;
    const made = slots.map((s, i) => {
      const b = document.createElement("button");
      // The first file is the series to go on with (the one in use, else the one worked on last): it is larger and says so.
      const recent = i === 0;
      b.className = recent ? "file recent" : "file";
      b.dataset.id = s.id;
      b.dataset.hover = "pop1";
      b.style.setProperty("--i", String(Math.min(i, 6)));
      b.innerHTML = `<span class="file-no"><small>FILE</small><b>${two(s.no)}</b></span><span class="file-main"><span class="file-name"><b></b><em class="file-kind"></em></span>` +
        `<span class="file-line"></span><span class="file-meta"><span>${ic("film")}${s.count}편</span>${s.finished ? `<span>${ic("check")}완성 ${s.finished}편</span>` : ""}` +
        `${s.last ? '<span class="file-when"></span>' : ""}</span></span>` +
        (recent ? `<span class="file-cta">${ic("play", "solid")}<span></span></span><i class="file-last">${ic("star")}가장 최근에 하던 시리즈</i>` : ic("arrow", "go"));
      $(".file-name b", b).textContent = s.name;
      $(".file-kind", b).textContent = s.kindLabel;
      $(".file-line", b).textContent = s.line;
      if (s.last) $(".file-when", b).textContent = `마지막 작업 ${s.last}`;
      if (recent) $(".file-cta span", b).textContent = s.resume !== null ? "이어서 하기" : s.count ? "다음 편 만들기" : "첫 편 만들기";
      b.setAttribute("aria-label", `${s.name}, ${s.kindLabel}, ${s.line}${recent ? ", 가장 최근에 하던 시리즈" : ""}`);
      return b as HTMLElement;
    });
    if (made.length > 1) {
      const sep = document.createElement("p");
      sep.className = "sel-sep";
      sep.textContent = `다른 시리즈 ${made.length - 1}개`;
      made.splice(1, 0, sep);
    }
    files.replaceChildren(...made);
    files.insertAdjacentHTML("beforeend", `<button class="file add" data-id="" data-hover="pop1" style="--i:${Math.min(slots.length, 7)}" aria-label="새 시리즈 만들기. 새 기록을 처음부터 시작해요"><span class="file-no">${ic("plus")}</span>` +
      `<span class="file-main"><span class="file-name"><b>새 시리즈 만들기</b></span><span class="file-line">새 기록을 처음부터 시작해요</span></span>${ic("arrow", "go")}</button>`);
    if (fresh) return;
    // drawn again while it is looked at (a date turned, a game was connected): nothing moves in again, and the cursor stays
    for (const f of $$(".file", files)) f.style.animation = "none";
    const all = $$(".file", files);
    mark(all.find((f) => f.dataset.id === lit) ?? all[0] ?? null, true);
    if (focused !== undefined) all.find((f) => f.dataset.id === focused)?.focus({ preventScroll: true });
  }
  function setSelView(v: SelView, silent = false) {
    selBox.dataset.view = v;
    selTitle.innerHTML = SELECT_TITLE[v];
    selTip.textContent = SELECT_TIP[v];
    if (v === "new") {
      for (const f of $$(".sel-new .file", selBox)) f.style.animation = "";   // the kinds move in again
      setCat("game", true);
    }
    const first = shownFiles()[0] ?? null;
    mark(first, true);
    if (silent) return;
    again(selTitle, "swap");
    if (v === "unity") {
      selStar.hold("laptop");
      selTell(UNITY_HELLO);
      uniName.focus({ preventScroll: true });
      return;
    }
    if (v === "new") {
      selStar.hold("idea");
      selTell("새 이야기네요! 어떤 걸로 시작할까요?");
    } else {
      selStar.release();
      selTell("어느 시리즈를 이어서 할까요?");
    }
    first?.focus({ preventScroll: true });
  }
  function pickFile(btn: HTMLElement, s: SeriesSlot) {
    if (busy() || picking) return;
    picking = true;
    selBox.classList.add("busy");
    mark(btn, true);
    btn.classList.add("picked");
    play("success");
    const [x, y] = centre(btn);
    burst(stage, x, y, 26);
    selStar.hold("clapper");
    selTell(`«${brief(s.name)}» 작업실을 열게요. 레디~`);
    const fail = () => {
      if (!alive) return;
      picking = false;
      selBox.classList.remove("busy");
      btn.classList.remove("picked");
      drawFiles(st?.slots ?? []);
    };
    const t0 = performance.now();
    api.pick(s.id).then((ok) => {
      if (!alive) return;
      if (!ok) return fail();
      later(Math.max(0, 560 - (performance.now() - t0)), () => openStudio(s.name));   // the stamp on the file is seen for a moment
    }, fail);
  }
  files.addEventListener("click", (e) => {
    const btn = (e.target as Element).closest<HTMLElement>(".file");
    if (!btn || busy() || picking) return;
    const s = st?.slots.find((x) => x.id === btn.dataset.id);
    if (s) return pickFile(btn, s);
    play("click");
    setSelView("new");
  });
  for (const type of ["pointerover", "focusin"] as const) {
    selBox.addEventListener(type, (e) => {
      const btn = (e.target as Element).closest<HTMLElement>(".file");
      if (btn && !btn.classList.contains("on")) mark(btn);
    });
  }
  for (const o of $$("[data-new]", selBox)) {
    o.addEventListener("click", () => {
      if (busy() || picking) return;
      const kind = o.dataset.new;
      if (kind === "connect" && st?.unity.available) {
        setSelView("unity");
        return loadUnity();
      }
      if (kind === "connect") {
        selStar.act("question", 3000);
        selTell("먼저 내 게임 폴더를 골라 주세요!");
        return api.connect();
      }
      backToSelect = true;
      if (kind === "simple") api.simple(); else api.plain();
    });
  }
  $("#lb-selBack").addEventListener("click", () => {
    play("click");
    setSelView("list");
  });

  // ---- the fields: only games are recorded for now; the others are tabs that say they are on their way ----
  const cats = $$<HTMLButtonElement>(".cat", selBox), paneGame = $('[data-pane="game"]', selBox), paneSoon = $("#lb-soonPane");
  const soonName = $("#lb-soonName"), soonLine = $("#lb-soonLine"), soonIcon = $("#lb-soonIcon");
  const connectBtn = $('[data-new="connect"]', selBox), connectName = $("#lb-connectName"), connectLine = $("#lb-connectLine");
  let cat = "game";
  function setCat(next: string, silent = false) {
    cat = next;
    for (const c of cats) {
      const on = c.dataset.cat === next;
      c.classList.toggle("on", on);
      c.setAttribute("aria-selected", String(on));
      c.tabIndex = on ? 0 : -1;
    }
    const soon = CATS[next];
    paneGame.hidden = !!soon;
    paneSoon.hidden = !soon;
    if (soon) {
      soonName.textContent = soon.name;
      soonLine.textContent = soon.line;
      soonIcon.innerHTML = ic(soon.icon);
    }
    mark(shownFiles()[0] ?? null, true);
    if (silent) return;
    for (const f of $$(".sel-new .file", selBox)) f.style.animation = "none";   // a tab changes at once: the pane moves, not each kind
    again(soon ? paneSoon : paneGame, "pane-in");
    selStar.hold(soon ? "writing" : "idea");
    selTell(soon ? soon.say : "게임 개발이네요! 어떤 걸로 시작할까요?");
  }
  for (const c of cats) {
    c.addEventListener("click", () => {
      if (busy() || picking || c.dataset.cat === cat) return;
      play("click");
      setCat(c.dataset.cat!);
    });
  }
  /** Left and right move over the fields. */
  function stepCat(by: number) {
    const next = cats[clamp(cats.findIndex((c) => c.dataset.cat === cat) + by, 0, cats.length - 1)];
    if (busy() || picking || next.dataset.cat === cat) return;
    play("pop1");
    // The focus follows only when it was on a tab; otherwise it is let go, so Enter opens the kind the cursor is on.
    const held = document.activeElement as HTMLElement | null;
    setCat(next.dataset.cat!);
    if (held?.classList.contains("cat")) next.focus({ preventScroll: true });
    else if (held && selBox.contains(held)) held.blur();
  }
  /** With the Unity CLI on this PC the Unity kind makes a new project; without it, it asks for a game folder as before. */
  function nameConnect(make: boolean) {
    connectName.textContent = make ? "유니티 게임으로 시작하기" : "내 유니티 게임 연결하기";
    connectLine.textContent = make ? "새 프로젝트를 만들거나, 만들던 게임 폴더를 연결해요" : "게임 폴더만 고르면 개발 과정을 알아서 찍어요";
    connectBtn.setAttribute("aria-label", `${connectName.textContent}. ${connectLine.textContent}`);
  }
  nameConnect(false);

  // ---------- a new Unity project: a name, a starter, an Editor version and a place; the Unity CLI makes it ----------
  const uniForm = $<HTMLFormElement>("#lb-uniForm"), uniName = $<HTMLInputElement>("#lb-uniName"), uniFolder = $<HTMLInputElement>("#lb-uniFolder");
  const uniTemplates = $("#lb-uniTemplates"), uniVersions = $("#lb-uniVersions"), uniPath = $("#lb-uniPath"), uniMake = $<HTMLButtonElement>("#lb-uniMake");
  const uniPick = $("#lb-uniPick"), uniStop = $<HTMLButtonElement>("#lb-uniStop"), uniProg = $("#lb-uniProg"), uniBar = $("#lb-uniBar"), uniProgText = $("#lb-uniProgText");
  let uniOptions: UnityOptions | null = null, uniChoice: UnityPick | null = null, uniError = "", uniTurn = 0;
  function radios(box: HTMLElement, items: { id: string; label: string; note: string; title?: string }[], chosen: string | undefined) {
    box.replaceChildren(...items.map((it) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "uni-opt";
      b.dataset.id = it.id;
      b.dataset.hover = "pop1";
      b.disabled = making;
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(it.id === chosen));
      if (it.title) b.title = it.title;
      const label = document.createElement("b"), note = document.createElement("small");
      label.textContent = it.label;
      note.textContent = it.note;
      b.append(label, note);
      return b;
    }));
  }
  const wait = (text: string) => `<span class="uni-wait">${text}</span>`;
  function drawStarters() {
    const o = uniOptions;
    if (!o || !o.versions.length) return void (uniTemplates.innerHTML = wait(o ? "고를 수 있는 것이 없어요" : "유니티를 확인하는 중…"));
    radios(uniTemplates, templatesOf(o, uniChoice).map((t) => ({ id: t.id, label: t.label, note: t.note || t.unity, title: `유니티에서 부르는 이름: ${t.unity}` })), uniChoice?.template);
  }
  function drawVersions() {
    const o = uniOptions;
    if (!o || !o.versions.length) return void (uniVersions.innerHTML = wait(o ? "설치된 유니티 에디터가 없어요" : "유니티를 확인하는 중…"));
    radios(uniVersions, o.versions.map((v) => ({ id: v.version, label: v.label, note: v.version })), uniChoice?.version);
  }
  /** The line under the form (the folder that will be made, or what is wrong) and whether the button can be pressed. */
  function drawAsk() {
    const { ask, problem } = unityAsk(uniOptions, uniChoice, uniName.value, uniFolder.value);
    const bad = uniError || problem;
    uniPath.textContent = bad || (ask ? `«${targetPath(ask.folder, ask.name)}» 폴더가 만들어져요.` : uniOptions ? "이름을 쓰면 그 이름의 폴더가 만들어져요." : "");
    uniPath.classList.toggle("bad", !!bad && bad !== UNITY_STOPPED);   // a stop the user asked for is not a fault
    uniMake.disabled = !ask || making;
  }
  /** Ask what this PC's Unity has, each time the form opens. */
  function loadUnity() {
    const mine = ++uniTurn;
    uniOptions = null;
    uniChoice = null;
    uniError = "";
    drawStarters();
    drawVersions();
    drawAsk();
    const got = (o: UnityOptions) => {
      if (!alive || mine !== uniTurn) return;
      uniOptions = o;
      uniChoice = firstPick(o);
      if (!uniFolder.value.trim()) uniFolder.value = o.folder;
      drawStarters();
      drawVersions();
      drawAsk();
      if (!uniChoice && scene === "select" && selBox.dataset.view === "unity") {
        selStar.act("question", 3600);
        selTell("앗, 유니티를 쓸 수 없어요. 안내를 봐 주세요.");
      }
    };
    api.unityOptions().then(got, (e: Error) => got({ available: false, versions: [], folder: "", message: e.message }));
  }
  const checkIn = (box: HTMLElement, id: string) => {
    for (const b of $$(".uni-opt", box)) b.setAttribute("aria-checked", String(b.dataset.id === id));
  };
  uniTemplates.addEventListener("click", (e) => {
    const b = (e.target as Element).closest<HTMLElement>(".uni-opt");
    if (!b || !uniOptions || !uniChoice || making) return;
    play("click");
    uniChoice = { ...uniChoice, template: b.dataset.id! };
    uniError = "";
    checkIn(uniTemplates, uniChoice.template);
    drawAsk();
    const chosen = templatesOf(uniOptions, uniChoice).find((t) => t.id === uniChoice?.template);
    selStar.hold("idea");
    selTell(STARTER_SAY[chosen?.label ?? ""] ?? `유니티의 «${chosen?.unity ?? ""}»로 시작해요.`);
  });
  uniVersions.addEventListener("click", (e) => {
    const b = (e.target as Element).closest<HTMLElement>(".uni-opt");
    if (!b || !uniOptions || !uniChoice || making) return;
    play("click");
    uniChoice = pickVersion(uniOptions, uniChoice, b.dataset.id!);
    uniError = "";
    checkIn(uniVersions, uniChoice.version);
    drawStarters();   // each Editor has its own starters; the kind chosen (2D, 3D) is kept when it has it
    drawAsk();
    selStar.hold("thumbsup");
    selTell(`${uniOptions.versions.find((v) => v.version === uniChoice?.version)?.label ?? "유니티"}로 만들게요!`);
  });
  for (const field of [uniName, uniFolder]) {
    field.addEventListener("input", () => {
      uniError = "";
      drawAsk();
    });
  }
  uniPick.addEventListener("click", () => {
    if (making) return;
    play("click");
    void api.unityFolder().then((path) => {
      if (!alive || !path) return;
      uniFolder.value = path;
      uniError = "";
      drawAsk();
    }, () => undefined);
  });
  function setMaking(on: boolean) {
    making = on;
    selBox.classList.toggle("making", on);
    uniName.disabled = uniFolder.disabled = on;
    for (const b of $$<HTMLButtonElement>(".uni-opt", uniForm)) b.disabled = on;
    uniStop.hidden = !on;
    uniStop.disabled = false;
    uniMake.hidden = on;
    drawAsk();
  }
  uniForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const { ask } = unityAsk(uniOptions, uniChoice, uniName.value, uniFolder.value);
    if (!ask || busy() || picking) return;
    const [x, y] = centre(uniMake);
    uniError = "";
    setMaking(true);
    play("success");
    burst(stage, x, y, 22);
    selStar.hold("laptop");
    selTell("프로젝트를 만들고 있어요. 1분쯤 걸려요!");
    api.unityCreate(ask).then(() => {
      if (!alive) return;
      setMaking(false);   // the new game's studio opens from update(), as for a connected game
      uniName.value = "";
      drawAsk();
    }, (err: Error) => {
      if (!alive) return;
      setMaking(false);
      uniError = err.message;
      drawAsk();
      selStar.act("question", 3600);
      selTell(err.message === UNITY_STOPPED ? "멈췄어요. 언제든 다시 만들 수 있어요." : "앗, 잘 안 됐어요. 아래 안내를 봐 주세요.");
      uniName.focus({ preventScroll: true });
    });
  });
  uniStop.addEventListener("click", () => {
    play("click");
    uniStop.disabled = true;
    api.unityStop();
  });
  $("#lb-uniBack").addEventListener("click", () => {
    if (making) return;
    play("click");
    setSelView("new");
  });
  $("#lb-uniExisting").addEventListener("click", () => {
    if (busy() || picking) return;
    selStar.act("question", 3000);
    selTell("먼저 내 게임 폴더를 골라 주세요!");
    api.connect();
  });
  /** Up and down move the cursor over the files in view. */
  function stepFile(by: number) {
    const all = shownFiles();
    if (!all.length || picking) return;
    const at = all.findIndex((f) => f.classList.contains("on"));
    const next = all[clamp(at + by, 0, all.length - 1)];
    next.focus({ preventScroll: true });
    next.scrollIntoView({ block: "nearest" });
    if (at < 0 || next !== all[at]) play("pop1");
    mark(next);
  }

  // ---------- scenes ----------
  function greet() {
    if (hovering || asleep || drag) return;
    if (st?.flash) {
      star.act("celebrate", 3600);
      if (!calm) star.hop();
      say(st.flash, view === "room" ? 5200 : 0);
      hold(7000);
    } else say(IDLE[idleAt][1], view === "room" ? 4200 : 0);
  }
  function enter(next: Scene) {
    if (scene === "lobby") {
      clearInterval(idleTimer);
      clearInterval(slideTimer);
      clearTimeout(greetTimer);
      clearTimeout(pepTimer);
      endRest(true);
      closeGames();
      star.rest();
      clip.pause();
    }
    if (scene === "manual") guide.leave();
    if (scene === "select") {
      picking = false;
      selBox.classList.remove("busy");
      for (const f of $$(".file.picked", selBox)) f.classList.remove("picked");
      selSay.classList.add("quiet");
      selStar.rest();
      uniTurn += 1;   // an answer about Unity that is still on its way is for a form no longer shown
    }
    scene = next;
    stage.dataset.scene = next;
    if (next === "title") tune("theme");
    if (next === "select") {
      tune("theme");
      drawFiles(st?.slots ?? []);
      files.scrollTop = 0;
      for (const f of $$(".file", selBox)) f.style.animation = "";   // the files move in again
      const first = selOpen;
      selOpen = "list";
      setSelView(first, true);
      if (first === "unity") loadUnity();
      selStar.setBase("hello");
      selStar.wake();
      selStar.warm(["clapper", "thumbsup", "filming", "idea", "laptop", "writing"]);
      later(inMs + 650, () => {
        if (scene !== "select" || picking || !selSay.classList.contains("quiet")) return;
        if (selBox.dataset.view !== "unity") return selTell("어서 와요! 어느 시리즈를 이어서 할까요?");
        selStar.hold("laptop");
        selTell(UNITY_HELLO);
        uniName.focus({ preventScroll: true });
      });
    }
    if (next === "lobby") {
      reached = true;
      tune(lobbyTrack);
      star.wake();
      star.warm(["clapper", "laptop", "popcorn", "pointing", "celebrate", "held"]);
      hush();
      greetTimer = later(inMs + 1100, greet);
      idleTimer = every(8000, idle);
      slideTimer = every(10000, nextSlide);
      if (st?.game?.clip && !calm) clip.play().catch(() => undefined);
    }
    if (next === "manual") {
      if (view === "room") setView("menu", true);
      guide.enter(inMs + 250);
    }
  }
  $(".title").addEventListener("click", () => {
    if (st?.error && !st.ready) return window.location.reload();   // the studio could not open: try again from the start
    start();
  });
  $("#lb-home").addEventListener("click", () => go("title"));
  const keys = (e: KeyboardEvent) => {
    if (document.querySelector(".ep-dialog, .ep-manual")) return;   // a sheet of the app is open over the lobby
    const target = e.target as Element | null;
    const plain = !target?.closest?.("button, a, input, textarea, select");   // Enter and Space on a button belong to that button
    const press = (e.key === "Enter" || e.key === " ") && plain;
    if (introOn) {   // any of the three keys skips it, wherever the focus was left
      if (e.key === "Enter" || e.key === " " || e.key === "Escape") {
        e.preventDefault();
        if (!e.repeat && performance.now() > introArmed) endIntro();
      }
      return;
    }
    if (scene === "title") {
      if (press) {
        e.preventDefault();
        start();
      }
    } else if (scene === "select") {
      const shown = selBox.dataset.view;
      if (shown === "unity") {   // a form: its keys are its own, and Esc goes back to the kinds
        if (e.key === "Escape" && !making) setSelView("new");
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        stepFile(e.key === "ArrowDown" ? 1 : -1);
      } else if (shown === "new" && (e.key === "ArrowRight" || e.key === "ArrowLeft")) {
        e.preventDefault();
        stepCat(e.key === "ArrowRight" ? 1 : -1);
      } else if (press) {   // the file the cursor is on, when no button has the focus
        e.preventDefault();
        if (!e.repeat) shownFiles().find((f) => f.classList.contains("on"))?.click();
      } else if (e.key === "Escape") {
        if (shown === "new") setSelView("list"); else go("title");
      }
    } else if (scene === "manual") {
      if (e.key === "ArrowRight" || press) {
        e.preventDefault();
        guide.advance();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        guide.back();
      } else if (e.key === "Escape") go("lobby");
    } else if (e.key === "Escape") {
      if (!gamesBox.hidden) closeGames();
      else if (resting) endRest();
      else if (view === "room") setView("menu");
    }
  };
  addEventListener("keydown", keys);
  offs.push(() => removeEventListener("keydown", keys));

  // ---------- what the app knows ----------
  const primTitle = $("#lb-primTitle"), primSub = $("#lb-primSub"), seriesChip = $("#lb-series"), seriesName = $("#lb-seriesName");
  const note = $("#lb-note"), noteText = $("#lb-noteText"), noteBtn = $("#lb-noteBtn");
  function update(next: LobbyState) {
    const was = st;
    st = next;
    drawFiles(next.slots);
    selAlert.hidden = !next.error;
    selAlert.textContent = next.error;
    selBox.classList.toggle("alerted", !!next.error);
    if (!was && backToSelect) {   // back from the questions that make a series: its studio if one was made, else the files again
      backToSelect = false;
      inMs = calm ? 0 : 300;
      enter(next.flash || !next.slots.length ? "lobby" : "select");
    }
    primTitle.textContent = next.primary.title;
    primSub.textContent = next.primary.sub;
    record.setAttribute("aria-busy", String(next.busy));
    seriesChip.hidden = !next.series;
    $("#lb-tagline").hidden = !!next.series;
    seriesName.textContent = next.series ?? "";
    settingsBtn.classList.toggle("dot", next.warn);
    settingsBtn.title = next.warn ? "설정 · 확인할 것이 있어요" : "설정";
    const text = next.error || next.note?.text || "";
    note.hidden = !text;
    noteText.textContent = text;
    noteBtn.hidden = !!next.error || !next.note;
    noteBtn.textContent = next.note?.button ?? "";
    titleAlert.hidden = !next.error;
    titleAlert.textContent = next.error;
    showGame(next.game, was?.game ?? null);
    if (next.unity.available !== was?.unity.available) nameConnect(next.unity.available);
    uniPick.hidden = !next.unity.picker;
    uniProg.hidden = !next.unity.job;
    if (next.unity.job) {
      uniBar.style.width = `${Math.round(clamp(next.unity.job.fraction, 0, 1) * 100)}%`;
      uniProgText.textContent = next.unity.job.message;
    }
    if (scene === "lobby" && next.error && next.error !== was?.error) {
      star.act("question", 3600);
      tell("앗, 잘 안 됐어요. 왼쪽 안내를 봐 주세요.");
      hold(7000);
    } else if (scene === "lobby" && next.flash && next.flash !== was?.flash && !getCut()?.busy) greet();
    if (scene === "select" && !picking) {
      if (next.flash && next.flash !== was?.flash && was) {   // a game was connected from here: its studio opens
        picking = true;
        selBox.classList.add("busy");
        openStudio(next.series ?? undefined);
      } else if (next.error && next.error !== was?.error) {
        selStar.act("question", 3600);
        selTell("앗, 잘 안 됐어요. 위쪽 안내를 봐 주세요.");
      }
    }
    if (waiting && next.ready) {
      const f = waiting;
      waiting = null;
      f();
    } else if (waiting && next.error) {   // the studio could not open: back to the title, which says why
      waiting = null;
      introOn = false;
      closeIntro();
      startText.textContent = "화면을 눌러 다시 시도";
    }
  }

  // Coming back from the work screen opens on the lobby (the app's cut is passing); the first time the title is shown.
  // Back from the questions that make a series, the first update says where to stand.
  if (backToSelect) tune("theme");
  else if (reached) {
    inMs = calm ? 0 : 300;
    enter("lobby");
  } else tune("theme");

  return {
    update,
    destroy() {
      alive = false;
      for (const id of timers) clearTimeout(id);
      for (const off of offs) off();
      small.stop();
      guide.destroy();
      for (const s of [star, inStar, restStar, selStar]) s.destroy();
      diving?.cancel();
      host.innerHTML = "";
    },
  };
}
