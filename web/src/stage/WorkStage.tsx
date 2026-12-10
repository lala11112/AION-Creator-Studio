import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Mood } from "../episode/Mascot";
import { Star, again, beatOn, burst, calm, hush, img, onSound, parallax, play, setGain, sound, type Pose, type StarHandle } from "./kit";
import "./work.css";

/** What a step screen asks 별바람 to do on the stage: a mood and one sentence. */
type Line = { mood: Mood; text?: string };
type Voice = { put: (id: symbol, line: Line | null) => void };
const VoiceContext = createContext<Voice | null>(null);

/** The step on screen tells 별바람 its mood and the one sentence to say. Outside a stage it does nothing. */
export function useStageSay(mood: Mood, text?: string) {
  const voice = useContext(VoiceContext);
  const id = useRef<symbol>(undefined);
  id.current ??= Symbol("line");
  useEffect(() => {
    const mine = id.current!;
    voice?.put(mine, { mood, text });
    return () => voice?.put(mine, null);
  }, [voice, mood, text]);
}
/** The same for a screen that draws its states inside one component: put it in the branch that is on screen. */
export function StageSay({ mood, text }: Line) {
  useStageSay(mood, text);
  return null;
}

/** The sticker moods, in the sixteen poses 별바람 has a clip for. Pointing is done sideways, at the paper. */
const POSE: Record<Mood, Pose> = {
  hello: "hello", thinking: "question", fixing: "laptop", filming: "filming", recording: "recording", waiting: "popcorn", check: "thumbsup",
  oops: "question", rewind: "pointside", thumbsup: "thumbsup", celebrate: "celebrate", sleepy: "sleepy", idea: "idea", mix: "writing",
  writing: "writing", clapper: "clapper", folder: "pointside", search: "pointside", trophy: "celebrate", pointing: "pointside", laptop: "laptop",
  walk: "hello", run: "laptop", sorry: "question", heart: "celebrate", phone: "filming", megaphone: "clapper", listening: "recording",
  tada: "celebrate", question: "question", popcorn: "popcorn", artist: "writing", reel: "popcorn", play: "popcorn",
};

/** Which screen the stage holds: a step of an episode, or the questions that make a series. */
export type Scene = "wizard" | "topic" | "outline" | "recipe" | "script" | "lines" | "prep" | "board" | "voice" | "final";
export type Frame = { id: string; label: string; enabled: boolean };
type SetName = "plan" | "make" | "voice" | "done";
const SETS: Record<Scene, SetName> = { wizard: "plan", topic: "plan", outline: "plan", recipe: "plan", script: "plan", lines: "plan", prep: "plan", board: "make", voice: "voice", final: "done" };
/** What 별바람 says when the screen has nothing of its own to say. */
const DEFAULT_SAY: Record<Scene, string> = {
  wizard: "차근차근 물어볼게요. 금방 끝나요!",
  topic: "이번 편엔 뭘 만들까요? 한 줄이면 충분해요!",
  outline: "줄거리를 같이 볼까요?",
  recipe: "어떤 분위기가 좋을까요? 마음 가는 대로 골라 봐요.",
  script: "대본은 한 장면씩 편하게 고치면 돼요.",
  lines: "대사를 한 줄씩 넘겨 봐요.",
  prep: "만들기 전에 재료부터 같이 골라요.",
  board: "만드는 과정은 제가 전부 찍어 둘게요!",
  voice: "이제 목소리를 입혀요. 한 줄씩 편하게 읽어 주세요!",
  final: "자막이랑 효과음은 제가 붙여 놨어요. 버튼 하나면 끝!",
};

function SoundButton() {
  const [on, setOn] = useState(sound());
  useEffect(() => onSound(() => setOn(sound())), []);
  return (
    <button className="icon-btn sound" data-sound aria-pressed={on} aria-label="배경 음악 켜고 끄기" title="배경 음악">
      <svg className="ic off" aria-hidden><use href="#i-mute" /></svg>
      <span className="bars" aria-hidden><i /><i /><i /><i /></span>
    </button>
  );
}

/** The work screen as a stage ("무대"): the backdrop changes with the step, 별바람 stands on the floor and says the one
 *  sentence of the screen, and the step itself is the sheet of paper beside it. A strip of film along the top holds
 *  one frame per step. `children` is the step's own screen. */
export default function WorkStage({ scene, at, frames, title, kicker, tip, wide = false, rec, warn = false, onHome, onGo, onManual, onSettings, children }: {
  scene: Scene;
  /** The frame of the film strip that is lit (several screens share the 줄거리 frame). */
  at: string;
  frames: Frame[] | null;
  /** Series and episode, for the chip beside the logo. */
  title: ReactNode;
  kicker: string | null;
  tip: string;
  /** A screen that needs the width (the full script): the paper widens and 별바람 steps back. */
  wide?: boolean;
  /** The line of the "자동 촬영" chip, or null for a series that films nothing by itself. */
  rec: string | null;
  warn?: boolean;
  onHome: () => void;
  onGo: (id: string) => void;
  onManual: () => void;
  onSettings: () => void;
  children: ReactNode;
}) {
  const stageEl = useRef<HTMLElement>(null);
  const bgEl = useRef<HTMLDivElement>(null);
  const topEl = useRef<HTMLElement>(null);
  const reelEl = useRef<HTMLElement>(null);
  const starEl = useRef<HTMLDivElement>(null);
  const talkEl = useRef<HTMLDivElement>(null);
  const paperEl = useRef<HTMLElement>(null);
  const scrollEl = useRef<HTMLDivElement>(null);
  const cutEl = useRef<HTMLDivElement>(null);
  const star = useRef<StarHandle | null>(null);
  const [line, setLine] = useState<Line | null>(null);
  const [sets, setSets] = useState<{ a: SetName; b: SetName; front: "a" | "b" }>(() => ({ a: SETS[scene], b: SETS[scene], front: "a" }));
  const [cutName, setCutName] = useState("");

  // 별바람, the beat, the pointer and the music of the work screen.
  useEffect(() => {
    const s = Star(starEl.current!, "hello");
    s.wake();
    s.warm(["idea", "writing", "filming", "thumbsup", "question", "laptop"]);
    star.current = s;
    const offs = [beatOn(starEl.current!), beatOn(topEl.current!), parallax(stageEl.current!, bgEl.current!)];
    setGain(0.5);
    // A finished MP4 or a confirmed script throws confetti over the app: 별바람 cheers along.
    const cheer = () => {
      if (calm) return;
      s.act("celebrate", 3400);
      s.hop();
      const el = stageEl.current!;
      [[0.7, 300], [0.5, 360], [0.86, 380], [0.22, 420]].forEach(([x, y], i) => window.setTimeout(() => burst(el, el.offsetWidth * x, y, 30), i * 180));
    };
    window.addEventListener("aion:confetti", cheer);
    return () => {
      window.removeEventListener("aion:confetti", cheer);
      offs.forEach((off) => off());
      s.destroy();
      star.current = null;
      setGain(1);
    };
  }, []);
  useEffect(() => {
    if (!reelEl.current) return;
    return beatOn(reelEl.current);
  }, [frames === null]);
  // Recording a voice and watching the finished video need silence from the app.
  useEffect(() => {
    hush("step", scene === "voice" || scene === "final");
    return () => hush("step", false);
  }, [scene]);

  // What the screens asked for, newest last. A screen that swaps another out takes its line away in the same turn, so
  // the answer is read a moment later.
  const lines = useRef(new Map<symbol, Line>());
  const voice = useMemo<Voice>(() => {
    let timer = 0;
    return {
      put(id, next) {
        lines.current.delete(id);
        if (next) lines.current.set(id, next);
        clearTimeout(timer);
        timer = window.setTimeout(() => setLine([...lines.current.values()].pop() ?? null), 0);
      },
    };
  }, []);
  const mood = line?.mood ?? "hello";
  // While the step says 별바람 is filming, the chip says so too.
  const recLine = rec && mood === "filming" ? "자동 촬영 중" : rec;
  const text = line?.text || DEFAULT_SAY[scene];
  useEffect(() => {
    const pose = POSE[mood];
    star.current?.setBase(pose, pose === "pointside"); // the paper is to the right: point that way
  }, [mood]);
  useEffect(() => {
    if (talkEl.current) again(talkEl.current, "swap");
  }, [text]);

  // Another frame of the strip: the clapper shuts over the screen and opens on the next set. Screens under the same
  // frame only turn the paper.
  const before = useRef({ at, scene });
  useEffect(() => {
    const was = before.current;
    before.current = { at, scene };
    if (was.scene === scene) return;
    const next = SETS[scene];
    const swap = () => {
      setSets((s) => (s[s.front] === next ? s : s.front === "a" ? { ...s, b: next, front: "b" } : { ...s, a: next, front: "a" }));
      scrollEl.current?.scrollTo({ top: 0 });
      if (paperEl.current) again(paperEl.current, "turn");
    };
    if (was.at === at || calm) return swap();
    setCutName(kicker ?? "");
    if (cutEl.current) again(cutEl.current, "go");
    play("whoosh1");
    const timer = window.setTimeout(() => {
      swap();
      star.current?.hop();
      play("click");
    }, 300);
    return () => clearTimeout(timer);
  }, [at, scene, kicker]);

  const lit = frames?.findIndex((f) => f.id === at) ?? -1;
  return (
    <main className="stage w w1" data-step={scene} data-wide={wide ? "yes" : "no"} ref={stageEl}>
      <div className="bg" ref={bgEl} aria-hidden>
        <img className={sets.front === "a" ? "on" : ""} src={img(`bg-${sets.a}.jpg`)} alt="" />
        <img className={sets.front === "b" ? "on" : ""} src={img(`bg-${sets.b}.jpg`)} alt="" />
      </div>
      <div className="veil" aria-hidden /><div className="beam" aria-hidden />
      <i className="spark" style={{ left: 520, top: 132 }} aria-hidden />
      <i className="spark" style={{ left: 44, top: 420, animationDelay: ".8s", scale: ".7" }} aria-hidden />
      <i className="spark" style={{ right: 30, top: 150, animationDelay: "1.4s", scale: ".8" }} aria-hidden />

      <header className="top" ref={topEl}>
        <button className="logo" data-hover="pop1" aria-label="딸깍 PD 로비로" title="로비로" onClick={onHome}>딸깍 PD</button>
        <span className="ep"><svg className="ic" aria-hidden><use href="#i-pad" /></svg>{title}</span>
        <span className="grow" />
        {recLine && <span className={`rec-chip${recLine === "자동 촬영 중" ? " on" : ""}`}><i /><span>{recLine}</span></span>}
        <button className="icon-btn" data-hover="pop1" data-sfx="click" aria-label="설명서" title="설명서" onClick={onManual}>
          <svg className="ic" aria-hidden><use href="#i-book" /></svg>
        </button>
        <button className={`icon-btn${warn ? " dot" : ""}`} data-hover="pop1" data-sfx="click" aria-label="설정"
          title={warn ? "설정 · 확인할 것이 있어요" : "설정"} onClick={onSettings}>
          <svg className="ic" aria-hidden><use href="#i-sliders" /></svg>
        </button>
        <button className="pill-btn" data-hover="pop1" data-sfx="click" onClick={onHome}><svg className="ic" aria-hidden><use href="#i-home" /></svg>로비로</button>
        <SoundButton />
      </header>

      {frames && (
        <nav className="reel" aria-label="만드는 순서" ref={reelEl}>
          {frames.map((f, i) => (
            <button key={f.id} className={`fr${i === lit ? " now" : i < lit ? " done" : ""}`} disabled={!f.enabled} aria-current={i === lit ? "step" : undefined}
              data-sfx="click" onClick={() => onGo(f.id)}>
              <b>{i + 1}</b><svg className="ic" aria-hidden><use href="#i-check" /></svg>{f.label}
            </button>
          ))}
        </nav>
      )}

      <div className="star" ref={starEl}><i className="star-shadow" aria-hidden /><div className="star-move"><div className="star-body" role="img" aria-label="별바람" /></div></div>
      <span className="floor-tag" aria-hidden>PD 별바람</span>
      <div className="talk" role="status" ref={talkEl}><span className="who">별바람</span><span>{text}</span></div>

      <section className="paper" aria-label="지금 할 일" ref={paperEl}>
        <div className="paper-scroll" ref={scrollEl}>
          {kicker && <span className="wk-kicker">{kicker}</span>}
          <VoiceContext.Provider value={voice}>{children}</VoiceContext.Provider>
        </div>
      </section>

      <div className="cut" aria-hidden ref={cutEl}><i /><i /><b>딸깍!<small>{cutName}</small></b></div>

      <footer className="tipbar"><span className="badge">TIP</span><span key={tip} className="swap">{tip}</span><span className="ver">딸깍 PD</span></footer>
    </main>
  );
}
