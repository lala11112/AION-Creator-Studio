// The little game on the lobby's monitor, for when there is no game of the user's own yet: 별바람 jumps in and plays a round.
import { again, boardPoint, burst, play as sound } from "./kit";

// Positions are pixels of the screen (399 x 167): x is the middle of the feet, y the ground under them.
const COINS = [[226, 74], [253, 74], [280, 74]];
type Leg = ["run" | "jump", number, number, number, number, number, number?];
const PATH: Leg[] = [
  ["run", 12, 117, 100, 117, 820],
  ["jump", 100, 117, 124, 137, 360, 18],
  ["run", 124, 137, 178, 137, 520],
  ["jump", 178, 137, 206, 96, 460, 26],
  ["jump", 206, 96, 264, 96, 600, 36],
  ["jump", 264, 96, 344, 65, 680, 40],
  ["run", 344, 65, 352, 65, 160],
];
const INK: Record<string, string> = { W: "#ffffff", P: "#e0218a", S: "#ffe3d0", T: "#19c9b4", Y: "#ffe21f", B: "#a9d6ea", K: "#2b2540" };
function sprite(rows: string[]) {
  const c = document.createElement("canvas");
  c.width = 9;
  c.height = rows.length;
  const g = c.getContext("2d");
  if (!g) return "none";
  rows.forEach((row, y) => [...row].forEach((ch, x) => {
    if (!INK[ch]) return;
    g.fillStyle = INK[ch];
    g.fillRect(x, y, 1, 1);
  }));
  return `url(${c.toDataURL()})`;
}
const HEAD = ["....WW...", "..WWWWW..", ".WWPPWWW.", ".WWPWWWW.", ".WSTSTSW.", ".WSSSSSW."];
let sprites: string[] | null = null;
const frames = () => (sprites ??= [
  sprite([...HEAD, "..YYYYY..", ".YYYYYYY.", "..YYYYY..", "..BB.BB..", "..KK.KK.."]),
  sprite([...HEAD, "..YYYYY..", ".YYYYYYY.", "..YYYYY..", ".BB...BB.", ".KK...KK."]),
  sprite([...HEAD, "Y.YYYYY.Y", ".YYYYYYY.", "..YYYYY..", "..BB.BB..", ".KK...KK."]),   // arms up for a jump
]);

export type MiniGame = {
  reset(): void;
  /** The hero stands at the start. */
  ready(): void;
  /** One round by itself; `done` when the flag is reached. */
  play(done: () => void): void;
  cleared(): void;
  /** Straight to the end of a round (for "reduce motion"). */
  finish(): void;
  stop(): void;
};

/** `el` is the screen (class "game"); `board` the stage it stands on, for the confetti. */
export function miniGame(el: HTMLElement, board: HTMLElement): MiniGame {
  const hero = el.querySelector<HTMLElement>(".hero")!, hud = el.querySelector<HTMLElement>(".hud")!, clearEl = el.querySelector<HTMLElement>(".clear")!;
  const coinEls = [...el.querySelectorAll<HTMLElement>(".coin-off")];
  let round = 0;   // a round that was stopped must not go on
  const place = (x: number, y: number) => { hero.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; };
  function reset() {
    el.classList.remove("on");
    coinEls.forEach((c) => c.classList.remove("got"));
    hud.textContent = "COIN 0/3";
  }
  function takeCoin(i: number, count: number) {
    coinEls[i].classList.add("got");
    const p = document.createElement("i");
    p.className = "coin-pop";
    p.style.left = `${COINS[i][0]}px`;
    p.style.top = `${COINS[i][1]}px`;
    el.appendChild(p);
    setTimeout(() => p.remove(), 520);
    hud.textContent = `COIN ${count}/3`;
    sound("ding");
  }
  return {
    reset,
    ready() {
      place(12, 117);
      hero.style.backgroundImage = frames()[0];
    },
    play(done) {
      const mine = ++round;
      let seg = 0, t0 = performance.now(), coins = 0;
      const taken = [false, false, false];
      el.classList.add("on");
      const frame = (t: number) => {
        if (mine !== round || !el.isConnected) return;
        const s = PATH[seg], k = (t - t0) / s[5];
        if (k >= 1) {
          seg++;
          t0 = t;
          if (seg >= PATH.length) {
            place(352, 65);
            hero.style.backgroundImage = frames()[2];
            done();
            return;
          }
          if (PATH[seg][0] === "jump") sound("pop1");
        } else {
          const x = s[1] + (s[3] - s[1]) * k;
          let y = s[2] + (s[4] - s[2]) * k;
          if (s[0] === "jump") y -= (s[6] ?? 0) * 4 * k * (1 - k);
          place(x, y);
          hero.style.backgroundImage = s[0] === "jump" ? frames()[2] : frames()[Math.floor(t / 110) % 2];
          COINS.forEach((c, i) => {
            if (!taken[i] && Math.abs(x - c[0]) < 12 && c[1] > y - 30 && c[1] < y + 12) {
              taken[i] = true;
              takeCoin(i, ++coins);
            }
          });
        }
        requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    },
    cleared() {
      again(clearEl, "on");
      sound("success");
      const [x, y] = boardPoint(board, el);
      burst(board, x, y, 30);
    },
    finish() {
      el.classList.add("on");
      coinEls.forEach((c) => c.classList.add("got"));
      hud.textContent = "COIN 3/3";
      place(352, 65);
    },
    stop() {
      round++;
      reset();
    },
  };
}
