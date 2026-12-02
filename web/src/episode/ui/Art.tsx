import type { ReactNode } from "react";
import { SPARKLE } from "./Backdrop";

const INK = "#2b2540";
const ROUTE_A = "M178 120C236 92 280 118 326 146";
const ROUTE_B = "M142 256C212 282 272 236 326 190";
const STARS = [
  { x: 302, y: 44, scale: 1.3, color: "#ff8fb1", delay: "0s" },
  { x: 520, y: 250, scale: 1, color: "#37d6c6", delay: ".9s" },
  { x: 212, y: 180, scale: 0.8, color: "#6a58ea", delay: "1.6s" },
  { x: 468, y: 40, scale: 0.9, color: "#ffd84d", delay: "2.2s" },
];
const reduced = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A file card that travels along a dotted route into the video (parked mid-route under reduced motion). */
function Courier({ route, begin, rest, children }: { route: string; begin: string; rest: string; children: ReactNode }) {
  const still = reduced();
  return (
    <g transform={still ? rest : undefined} opacity={still ? 1 : 0}>
      <rect x="-16" y="-16" width="32" height="32" rx="10" fill="#fff" stroke={INK} strokeWidth="2.5" />
      {children}
      {!still && <animateMotion dur="3.6s" begin={begin} repeatCount="indefinite" path={route} />}
      {!still && <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.15;0.82;1" dur="3.6s" begin={begin} repeatCount="indefinite" />}
    </g>
  );
}

/** Welcome picture: what a laptop and a phone recorded travels into one finished video. */
export function HeroArt() {
  return (
    <svg className="ep-heroart" viewBox="0 0 560 340" role="img" aria-label="노트북과 휴대폰에서 찍은 파일이 한 편의 영상이 되는 그림">
      <defs>
        <linearGradient id="ep-art-screen" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#8f7ff7" />
          <stop offset="1" stopColor="#ff9dbb" />
        </linearGradient>
      </defs>
      <path d="M92 36C200-12 424-4 504 68C584 140 540 292 420 322C300 352 108 342 48 252C-12 162 18 78 92 36Z" fill="#fff0b8" />
      <path className="ep-art-route" d={ROUTE_A} fill="none" stroke={INK} strokeWidth="2.5" strokeDasharray="2 9" strokeLinecap="round" />
      <path className="ep-art-route" d={ROUTE_B} fill="none" stroke={INK} strokeWidth="2.5" strokeDasharray="2 9" strokeLinecap="round" />

      <g transform="translate(40 66)">
        <rect x="5" y="6" width="132" height="88" rx="12" fill={INK} />
        <rect width="132" height="88" rx="12" fill="#e3f2ff" stroke={INK} strokeWidth="3" />
        <rect x="11" y="11" width="110" height="60" rx="6" fill="#fff" stroke={INK} strokeWidth="2.5" />
        <circle className="ep-art-rec" cx="25" cy="25" r="5" fill="#e5484d" />
        <rect x="37" y="21" width="42" height="8" rx="4" fill="#8ec9ff" />
        <rect x="22" y="39" width="88" height="7" rx="3.5" fill="#dcd6f5" />
        <rect x="22" y="53" width="58" height="7" rx="3.5" fill="#dcd6f5" />
        <path d="M-12 88H144L134 104H-2Z" fill="#fff" stroke={INK} strokeWidth="3" strokeLinejoin="round" />
      </g>

      <g transform="translate(78 200) rotate(-8 30 53)">
        <rect x="4" y="5" width="60" height="106" rx="15" fill={INK} />
        <rect width="60" height="106" rx="15" fill="#ffe6ee" stroke={INK} strokeWidth="3" />
        <rect x="8" y="12" width="44" height="74" rx="7" fill="#fff" stroke={INK} strokeWidth="2.5" />
        <circle cx="40" cy="30" r="6" fill="#ffd84d" stroke={INK} strokeWidth="2" />
        <path d="M12 76L26 52L35 64L41 57L48 76Z" fill="#7ed9b5" stroke={INK} strokeWidth="2" strokeLinejoin="round" />
        <circle cx="30" cy="96" r="4" fill={INK} />
      </g>

      <g transform="translate(326 86)">
        <rect x="6" y="7" width="206" height="150" rx="20" fill={INK} />
        <rect width="206" height="150" rx="20" fill="url(#ep-art-screen)" stroke={INK} strokeWidth="3" />
        <g className="ep-art-play">
          <circle cx="103" cy="64" r="28" fill="#fff" stroke={INK} strokeWidth="3" />
          <path d="M95 50L119 64L95 78Z" fill="#6a58ea" stroke={INK} strokeWidth="2.5" strokeLinejoin="round" />
        </g>
        <rect x="24" y="110" width="158" height="20" rx="10" fill="#fff" stroke={INK} strokeWidth="2.5" />
        <rect className="ep-art-caption" x="35" y="117" width="104" height="6" rx="3" fill={INK} />
        <g transform="translate(148 -18) rotate(8)">
          <rect width="64" height="32" rx="11" fill="#ffd84d" stroke={INK} strokeWidth="3" />
          <text x="32" y="22" textAnchor="middle" fontWeight="900" fontSize="15" fill={INK}>MP4</text>
        </g>
      </g>

      <Courier route={ROUTE_A} begin="0s" rest="translate(252 112)">
        <path d="M-5-7L7 0L-5 7Z" fill="#ff8fb1" stroke={INK} strokeWidth="2" strokeLinejoin="round" />
      </Courier>
      <Courier route={ROUTE_B} begin="1.2s" rest="translate(236 250)">
        <path d="M-9 8L-2-3L3 3L6-1L10 8Z" fill="#7ed9b5" stroke={INK} strokeWidth="2" strokeLinejoin="round" />
      </Courier>
      <Courier route={ROUTE_A} begin="2.3s" rest="translate(300 132)">
        <path d="M-7 3V-3M-2.5 7V-7M2 4V-4M6.5 8V-8" fill="none" stroke="#6a58ea" strokeWidth="2.6" strokeLinecap="round" />
      </Courier>

      {STARS.map((s) => (
        <g key={`${s.x}-${s.y}`} transform={`translate(${s.x} ${s.y}) scale(${s.scale})`}>
          <path className="ep-art-twinkle" d={SPARKLE} transform="translate(-12 -12)" fill={s.color} stroke={INK} strokeWidth="1.6" strokeLinejoin="round"
            style={{ animationDelay: s.delay }} />
        </g>
      ))}
    </svg>
  );
}

/** Three sparkles that twinkle around a mascot. */
export function Twinkles() {
  return (
    <>
      {[0, 1, 2].map((i) => (
        <svg key={i} className="ep-twinkle" viewBox="0 0 24 24" aria-hidden>
          <path d={SPARKLE} fill="currentColor" stroke={INK} strokeWidth="1.6" strokeLinejoin="round" />
        </svg>
      ))}
    </>
  );
}
