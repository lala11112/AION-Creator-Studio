import { useEffect, useRef } from "react";
import type { Mood } from "../Mascot";

const EVENT = "aion:confetti";
const COLORS = ["#ffd84d", "#ff8fb1", "#7ed9b5", "#8ec9ff", "#6a58ea", "#37d6c6"];
type Piece = { x: number; y: number; vx: number; vy: number; w: number; h: number; turn: number; spin: number; color: string; age: number };

/** Throw confetti from both lower corners: a new series, a confirmed script, a finished MP4.
 *  별바람 hears the same event on the stage and cheers along (stage/WorkStage). */
export const celebrate = (mood?: Mood) => window.dispatchEvent(new CustomEvent(EVENT, { detail: mood }));

/** One canvas over the whole app; it draws only while pieces are in the air and stays still under reduced motion. */
export default function Confetti() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext("2d");
    if (!el || !ctx) return;
    let pieces: Piece[] = [];
    let frame = 0;
    const tick = () => {
      ctx.clearRect(0, 0, el.width, el.height);
      pieces = pieces.filter((p) => p.y < el.height + 40 && p.age < 240);
      for (const p of pieces) {
        p.vy += 0.34;
        p.vx *= 0.99;
        p.x += p.vx;
        p.y += p.vy;
        p.turn += p.spin;
        p.age += 1;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.turn);
        ctx.globalAlpha = Math.max(0, 1 - p.age / 240);
        ctx.fillStyle = p.color;
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
        ctx.restore();
      }
      frame = pieces.length ? requestAnimationFrame(tick) : 0;
    };
    const burst = () => {
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      el.width = window.innerWidth;
      el.height = window.innerHeight;
      for (let i = 0; i < 150; i++) {
        const left = i % 2 === 0;
        pieces.push({
          x: left ? -10 : el.width + 10, y: el.height * (0.55 + Math.random() * 0.25),
          vx: (left ? 1 : -1) * (5 + Math.random() * 12), vy: -(9 + Math.random() * 13),
          w: 6 + Math.random() * 8, h: 8 + Math.random() * 10, turn: Math.random() * Math.PI, spin: (Math.random() - 0.5) * 0.4,
          color: COLORS[i % COLORS.length], age: 0,
        });
      }
      if (!frame) frame = requestAnimationFrame(tick);
    };
    window.addEventListener(EVENT, burst);
    return () => {
      window.removeEventListener(EVENT, burst);
      cancelAnimationFrame(frame);
    };
  }, []);
  return <canvas ref={canvas} className="ep-confetti" aria-hidden />;
}
