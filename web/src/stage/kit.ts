// What every screen of the stage shares: the window fit, the icon sprite, music with its beat, small sounds,
// confetti, and 별바람 (one looping cut-out clip per pose).
import { BEATS } from "./beats";

export type TrackName = keyof typeof BEATS;
export type Sfx = "click" | "pop1" | "pop2" | "whoosh1" | "sparkle" | "ding" | "success";
/** The poses 별바람 has a clip for (public/stage/video/pose-*.webm), all drawn in the same frame. */
export type Pose = "hello" | "celebrate" | "clapper" | "laptop" | "popcorn" | "sleepy" | "filming" | "pointing" | "pointside" | "idea"
  | "writing" | "recording" | "thumbsup" | "question" | "held" | "rest";
export const POSES: Pose[] = ["hello", "celebrate", "clapper", "laptop", "popcorn", "sleepy", "filming", "pointing", "pointside", "idea",
  "writing", "recording", "thumbsup", "question", "held", "rest"];

const has = typeof window !== "undefined" && typeof document !== "undefined";
export const calm = has && matchMedia("(prefers-reduced-motion: reduce)").matches;
// Safari plays the cut-out clips without their see-through background: there the still of each pose is shown instead.
export const stills = has && /AppleWebKit/.test(navigator.userAgent) && !/Chrome|Chromium/.test(navigator.userAgent);
export const img = (name: string) => `/stage/img/${name}`;
export const video = (name: string) => `/stage/video/${name}`;
const audio = (name: string) => `/stage/audio/${name}.mp3`;

export const rand = (a: number, b: number) => a + Math.random() * (b - a);
export const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));
/** Start a CSS animation again by taking its class off and putting it back. */
export function again(el: Element, name: string) {
  el.classList.remove(name);
  void (el as HTMLElement).offsetWidth;
  el.classList.add(name);
}

// ---- the window fit: everything is drawn for a 1440 x 900 window and scaled to the real one ----
// --fit is the scale; --sw and --sh are the size of the whole window in stage pixels (never under 1440 x 900).
function fit() {
  const k = Math.min(innerWidth / 1440, innerHeight / 900);
  const s = document.documentElement.style;
  s.setProperty("--fit", k.toFixed(4));
  s.setProperty("--sw", `${(innerWidth / k).toFixed(1)}px`);
  s.setProperty("--sh", `${(innerHeight / k).toFixed(1)}px`);
}

// ---- icons: <svg class="ic"><use href="#i-arrow"/></svg> ----
const ICONS: Record<string, string> = {
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  book: '<path d="M12 6.5C10 5 7.4 4.5 4 4.5v13c3.4 0 6 .5 8 2 2-1.5 4.6-2 8-2v-13c-3.4 0-6 .5-8 2zM12 6.5v13"/>',
  sliders: '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.6"/><circle cx="8" cy="17" r="2.6"/>',
  mute: '<path d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4z"/><path d="M16.5 9.5l4.5 5M21 9.5l-4.5 5"/>',
  pad: '<rect x="2.5" y="7" width="19" height="11" rx="5.5"/><path d="M7.5 10.8v3.4M5.8 12.5h3.4M15.3 11.3h.01M18 13.7h.01"/>',
  film: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7.5 4v16M16.5 4v16M3 9h4.5M3 15h4.5M16.5 9H21M16.5 15H21"/>',
  play: '<path d="M8 5.5v13l11-6.5z"/>',
  plug: '<path d="M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  clap: '<path d="M4 10h16v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19zM4 10l-.8-3.3 14.6-3.5.8 3.3zM8.2 5.6l2.3 3.4M13 4.4l2.3 3.4"/>',
  star: '<path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.2 1.2 6-5.5-3-5.5 3 1.2-6-4.5-4.2 6.1-.8z"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
  home: '<path d="M4 11.2l8-7 8 7v8.3a1 1 0 0 1-1 1h-4.5V14h-5v6.5H5a1 1 0 0 1-1-1z"/>',
  list: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  music: '<path d="M9 17.5V6l10-2v11.5"/><circle cx="6.5" cy="17.5" r="2.5"/><circle cx="16.5" cy="15.5" r="2.5"/>',
  folder: '<path d="M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2.5h8a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
  redo: '<path d="M19 5v5h-5M19 10a7.5 7.5 0 1 0 1.5 5.5"/>',
  cup: '<path d="M5 9h11v5.5a4.5 4.5 0 0 1-4.5 4.5h-2A4.5 4.5 0 0 1 5 14.5zM16 10.5h1.5a2.5 2.5 0 0 1 0 5H16M8 3.5c-.8 1 .8 1.6 0 2.8M12 3.5c-.8 1 .8 1.6 0 2.8"/>',
  code: '<path d="M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5M13.6 5l-3.2 14"/>',
  pencil: '<path d="M4 20l1.1-4.6L16.4 4.1a2.1 2.1 0 0 1 3 0l.5.5a2.1 2.1 0 0 1 0 3L8.6 18.9zM14.3 6.2l3.5 3.5"/>',
  cube: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"/>',
};
/** The markup of one icon, for pieces written as HTML. */
export const ic = (name: string, cls = "") => `<svg class="ic${cls ? ` ${cls}` : ""}" aria-hidden="true"><use href="#i-${name}"/></svg>`;

// ---- sound ----
// The user's switch is `on`. Music also stops while something asks for quiet (`hush`): the voice step records from the
// microphone and a finished video has its own sound, so nothing of the app's may play over them.
const LOUD: Partial<Record<TrackName, number>> = { lullaby: 0.36 }; // every other tune plays at half volume
const STORE = "ddk-sound";
const tracks: Partial<Record<TrackName, HTMLAudioElement>> = {};
const sfx: Partial<Record<Sfx, HTMLAudioElement>> = {};
const quiet = new Set<string>();
const soundListeners = new Set<() => void>();
let track: TrackName = "theme";
let on = false;
let gain = 1;
let fade = 0;
let lastBeat = -1;

function load(name: TrackName) {
  let a = tracks[name];
  if (!a) {
    a = new Audio(audio(name));
    a.loop = true;
    a.volume = 0;
    a.preload = "auto";
    tracks[name] = a;
  }
  return a;
}
const goal = (name: TrackName) => (on && !quiet.size && name === track ? (LOUD[name] ?? 0.5) * gain : 0);
/** Every tune moves to the volume it should have now: the one in use fades in, the others fade out and stop. */
function settle() {
  const now = load(track);
  if (goal(track) > 0 && now.paused) now.play().catch(() => setSound(false, false));
  clearInterval(fade);
  fade = window.setInterval(() => {
    let moving = false;
    for (const k of Object.keys(tracks) as TrackName[]) {
      const a = tracks[k]!, to = goal(k);
      if (Math.abs(a.volume - to) > 0.03) {
        a.volume = clamp(a.volume + Math.sign(to - a.volume) * 0.03, 0, 1);
        moving = true;
      } else {
        a.volume = to;
        if (!to) a.pause();
      }
    }
    if (!moving) clearInterval(fade);
  }, 40);
}
export function play(name: Sfx) {
  const a = sfx[name];
  if (!on || quiet.size || !a) return;
  try {
    a.currentTime = 0;
    a.play().catch(() => undefined);
  } catch { /* not loaded yet */ }
}
/** Turn sound on or off. `keep` remembers the choice for the next run (a browser refusing to play does not count). */
export function setSound(next: boolean, keep = true) {
  on = next;
  document.documentElement.classList.toggle("sound-on", on);
  document.querySelectorAll("[data-sound]").forEach((b) => b.setAttribute("aria-pressed", String(on)));
  if (keep) {
    try { localStorage.setItem(STORE, on ? "on" : "off"); } catch { /* storage is closed here */ }
  }
  settle();
  soundListeners.forEach((f) => f());
}
export const sound = () => on;
export const currentTrack = () => track;
/** Another tune: it starts from the top and fades in while the old one fades out. */
export function setTrack(name: TrackName) {
  if (name === track) return;
  track = name;
  lastBeat = -1;
  const a = load(name);
  try { a.currentTime = 0; } catch { /* not loaded yet: it starts from the top anyway */ }
  settle();
}
/** How loud the music is against its usual volume: the work screens keep it low. */
export function setGain(next: number) {
  if (next === gain) return;
  gain = next;
  settle();
}
/** Ask for silence (music and small sounds) for a reason, or take the request back. */
export function hush(reason: string, yes: boolean) {
  if (yes === quiet.has(reason)) return;
  if (yes) quiet.add(reason); else quiet.delete(reason);
  settle();
}
export function onSound(f: () => void) {
  soundListeners.add(f);
  return () => void soundListeners.delete(f);
}

// ---- beat clock: --beat jumps to 1 on every beat and decays, --level follows the loudness of the tune ----
// The two values go only to the elements that ask for them, so a long page beside them is not restyled every frame.
const beatHosts = new Set<HTMLElement>();
const beatListeners = new Set<(index: number, playing: boolean) => void>();
export function beatOn(el: HTMLElement) {
  beatHosts.add(el);
  return () => void beatHosts.delete(el);
}
export function onBeat(f: (index: number, playing: boolean) => void) {
  beatListeners.add(f);
  return () => void beatListeners.delete(f);
}
function tick() {
  const music = tracks[track];
  const beat = BEATS[track];
  const playing = on && !!music && !music.paused && music.volume > 0;
  const t = playing ? music!.currentTime : performance.now() / 1000;
  const pos = (t - (playing ? beat.offset : 0)) / (60 / beat.bpm);
  const index = Math.floor(pos);
  if (beatHosts.size) {
    const pulse = calm ? "0" : Math.exp(-(pos - index) * 4.5).toFixed(3);
    const level = (playing ? (+beat.env[Math.floor(t * beat.fps)] || 0) / 9 : 0.35 + 0.15 * Math.sin(t * 2)).toFixed(3);
    for (const el of beatHosts) {
      el.style.setProperty("--beat", pulse);
      el.style.setProperty("--level", level);
    }
  }
  if (index !== lastBeat) {
    lastBeat = index;
    for (const f of beatListeners) f(index, playing);
  }
  requestAnimationFrame(tick);
}

// ---- looping clips play only while they are on screen ----
let seen: IntersectionObserver | null = null;
export function watch(scope: ParentNode) {
  const clips = [...scope.querySelectorAll<HTMLVideoElement>("video[data-loop]")];
  for (const v of clips) {
    v.muted = true;
    v.loop = true;
    v.playsInline = true;
    seen?.observe(v);
  }
  return () => clips.forEach((v) => seen?.unobserve(v));
}

// ---- pointer parallax: --mx / --my run from -1 to 1 over `host`, written to `target` ----
export function parallax(host: HTMLElement, target: HTMLElement = host) {
  if (calm) return () => undefined;
  const move = (e: PointerEvent) => {
    const r = host.getBoundingClientRect();
    target.style.setProperty("--mx", (((e.clientX - r.left) / r.width) * 2 - 1).toFixed(3));
    target.style.setProperty("--my", (((e.clientY - r.top) / r.height) * 2 - 1).toFixed(3));
  };
  host.addEventListener("pointermove", move);
  return () => host.removeEventListener("pointermove", move);
}

// ---- confetti at a point of a board (in the board's own pixels) ----
const COLORS = ["#ffd84d", "#6a58ea", "#ff8fb1", "#37d6c6", "#8ec9ff", "#7ed9b5"];
export function burst(host: HTMLElement, x: number, y: number, count = 26) {
  if (calm) return;
  for (let i = 0; i < count; i++) {
    const bit = document.createElement("i");
    const angle = Math.random() * Math.PI * 2, far = 90 + Math.random() * 190;
    bit.className = "confetti";
    bit.style.cssText = `left:${x}px;top:${y}px;background:${COLORS[i % COLORS.length]};--dx:${(Math.cos(angle) * far).toFixed(0)}px;--dy:${
      (Math.sin(angle) * far - 70).toFixed(0)}px;--rot:${(Math.random() * 720 - 360).toFixed(0)}deg`;
    if (i % 3 === 0) bit.style.borderRadius = "50%";
    host.appendChild(bit);
    setTimeout(() => bit.remove(), 950);
  }
}
/** The middle of an element, in the pixels of the board it stands on. */
export function boardPoint(host: HTMLElement, el: Element): [number, number] {
  const r = el.getBoundingClientRect(), s = host.getBoundingClientRect(), k = host.offsetWidth / s.width;
  return [(r.left + r.width / 2 - s.left) * k, (r.top + r.height / 2 - s.top) * k];
}
/** A pointer's place, in the pixels of the board. */
export function pointerPoint(host: HTMLElement, e: { clientX: number; clientY: number }): [number, number] {
  const r = host.getBoundingClientRect();
  return [(e.clientX - r.left) * host.offsetWidth / r.width, (e.clientY - r.top) * host.offsetHeight / r.height];
}

let toastTimer = 0;
export function toast(host: HTMLElement, text: string) {
  let t = host.querySelector<HTMLElement>(":scope > .toast");
  if (!t) {
    t = document.createElement("div");
    t.className = "toast";
    t.setAttribute("role", "status");
    host.appendChild(t);
  }
  t.textContent = text;
  again(t, "show");
  clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => t!.classList.remove("show"), 2800);
}

// ---- lines that take turns (speech bubble, tips) ----
export function swap(el: Element, text: string) {
  el.textContent = text;
  again(el, "swap");
}
export function rotate(el: Element, lines: string[], seconds = 5) {
  let i = 0;
  return window.setInterval(() => {
    i = (i + 1) % lines.length;
    swap(el, lines[i]);
  }, seconds * 1000);
}

// ---- 별바람: one looping cut-out per pose, all drawn in the same frame so they can swap in place ----
// Markup: <div class="star"><i class="star-shadow"></i><div class="star-move"><div class="star-body"></div></div></div>
type Clip = HTMLVideoElement | HTMLImageElement;
export type StarHandle = {
  root: HTMLElement;
  readonly pose: Pose;
  show(pose: Pose, flip?: boolean): void;
  /** A pose for a moment, then back to the usual one. */
  act(pose: Pose, ms?: number, flip?: boolean): void;
  hold(pose: Pose, flip?: boolean): void;
  release(): void;
  /** The usual pose from now on. */
  setBase(pose: Pose, flip?: boolean): void;
  warm(list: Pose[]): void;
  wake(): void;
  rest(): void;
  hop(): void;
  /** Stop and take the clips away (the element may be used for a new one). */
  destroy(): void;
};
export function Star(root: HTMLElement, first: Pose): StarHandle {
  const body = root.querySelector<HTMLElement>(".star-body")!;
  const clips: Partial<Record<Pose, Clip>> = {};
  let base = first, baseFlip = false, now: Pose | "" = "", live = false, back = 0;
  const run = (c: Clip | undefined) => { if (c instanceof HTMLVideoElement) c.play().catch(() => undefined); };
  const stop = (c: Clip | undefined) => { if (c instanceof HTMLVideoElement) c.pause(); };
  function clip(pose: Pose) {
    let v = clips[pose];
    if (!v) {
      if (stills) {
        v = new Image();
        v.src = img(`pose-${pose}.webp`);
        v.alt = "";
      } else {
        v = document.createElement("video");
        v.muted = true;
        v.loop = true;
        v.playsInline = true;
        v.preload = "auto";
        v.poster = img(`pose-${pose}.webp`);
        v.src = video(`pose-${pose}.webm`);
      }
      v.setAttribute("aria-hidden", "true");
      body.appendChild(v);
      clips[pose] = v;
    }
    return v;
  }
  function show(pose: Pose, flip?: boolean) {
    root.classList.toggle("flip", !!flip);
    if (pose === now) return;
    const next = clip(pose), prev = now ? clips[now] : undefined;
    if (next instanceof HTMLVideoElement) {
      try { next.currentTime = 0; } catch { /* not loaded yet: it starts from the top anyway */ }
    }
    next.classList.add("on");
    if (live) run(next);
    if (prev) {
      prev.classList.remove("on");
      stop(prev);
    }
    now = pose;
    root.dataset.pose = pose;
    again(body, "swap");
  }
  show(first);
  return {
    root,
    get pose() { return now as Pose; },
    show,
    act(pose, ms = 2600, flip) {
      clearTimeout(back);
      show(pose, flip);
      back = window.setTimeout(() => show(base, baseFlip), ms);
    },
    hold(pose, flip) {
      clearTimeout(back);
      show(pose, flip);
    },
    release() {
      clearTimeout(back);
      show(base, baseFlip);
    },
    setBase(pose, flip) {
      base = pose;
      baseFlip = !!flip;
      clearTimeout(back);
      show(pose, flip);
    },
    warm(list) { list.forEach(clip); },
    wake() {
      live = true;
      if (now) run(clips[now]);
    },
    rest() {
      live = false;
      clearTimeout(back);
      for (const k of Object.keys(clips) as Pose[]) stop(clips[k]);
    },
    hop() {
      body.classList.remove("swap");
      again(body, "hop");
    },
    destroy() {
      live = false;
      clearTimeout(back);
      body.replaceChildren();
    },
  };
}

// ---- once, when the app starts ----
let started = false;
export function startKit() {
  if (started || !has) return;
  started = true;
  addEventListener("resize", fit);
  fit();
  document.body.insertAdjacentHTML("afterbegin", '<svg width="0" height="0" style="position:absolute" aria-hidden="true">' +
    Object.keys(ICONS).map((k) => `<symbol id="i-${k}" viewBox="0 0 24 24">${ICONS[k]}</symbol>`).join("") + "</svg>");
  for (const name of ["click", "pop1", "pop2", "whoosh1", "sparkle", "ding", "success"] as Sfx[]) {
    const a = new Audio(audio(name));
    a.preload = "auto";
    a.volume = 0.55;
    sfx[name] = a;
  }
  load("theme");
  seen = new IntersectionObserver((entries) => {
    for (const en of entries) {
      const v = en.target as HTMLVideoElement;
      if (en.isIntersecting) v.play().catch(() => undefined); else v.pause();
    }
  }, { rootMargin: "60px" });
  // Sound may only start from a press, so the first press anywhere turns the music on (unless it was switched off before).
  let wanted = true;
  try { wanted = localStorage.getItem(STORE) !== "off"; } catch { /* storage is closed here */ }
  let armed = true;
  addEventListener("pointerdown", (e) => {
    if (!armed) return;
    armed = false;
    document.documentElement.classList.add("touched");
    if (wanted && !(e.target as Element).closest?.("[data-sound]")) setSound(true, false);
  }, true);
  document.addEventListener("click", (e) => {
    const t = e.target as Element;
    if (t.closest?.("[data-sound]")) return setSound(!on);
    const s = t.closest?.<HTMLElement>("[data-sfx]");
    if (s) play((s.dataset.sfx || "click") as Sfx);
  });
  document.addEventListener("pointerover", (e) => {
    const t = (e.target as Element).closest?.<HTMLElement>("[data-hover]");
    if (t && !t.contains(e.relatedTarget as Node | null)) play((t.dataset.hover || "pop1") as Sfx);
  });
  // A clip or a recording with its own sound is playing somewhere on the page: the music steps aside until it ends.
  const loud = new Set<EventTarget>();
  const heard = (e: Event) => {
    const m = e.target;
    if (!(m instanceof HTMLMediaElement)) return;
    if (e.type === "play" && !m.muted) loud.add(m); else if (e.type !== "play") loud.delete(m);
    for (const el of loud) if (!(el as HTMLMediaElement).isConnected) loud.delete(el);
    hush("media", loud.size > 0);
  };
  for (const type of ["play", "pause", "ended", "emptied"]) document.addEventListener(type, heard, true);
  requestAnimationFrame(tick);
}
