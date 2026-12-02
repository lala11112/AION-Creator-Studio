import Mascot, { type Mood } from "./Mascot";
import { HeroArt } from "./ui/Art";
import { Arrow, Mini } from "./ui/StepHero";

const HOW: { mood: Mood; title: string; text: string }[] = [
  { mood: "idea", title: "주제 고르기", text: "AI가 주제와 대본을 써 줘요" },
  { mood: "phone", title: "찍은 파일 넣기", text: "다른 컴퓨터·휴대폰 파일도 좋아요" },
  { mood: "popcorn", title: "MP4 완성", text: "목소리와 자막까지 한 번에" },
];

/** First run: what the app does in one sentence and one picture, and a single way forward. */
export default function Welcome({ onStart }: { onStart: () => void }) {
  return (
    <main className="ep-welcome">
      <div className="ep-welcome-copy">
        <span className="ep-eyebrow">✨ AION Creator Studio</span>
        <h1>찍어 둔 영상이<br /><span className="ep-mark">한 편의 이야기</span>가 돼요</h1>
        <p>주제만 정하면 AI가 대본을 쓰고, 내가 찍은 영상·사진·목소리를 모아 자막까지 넣은 MP4로 만들어 줘요.</p>
        <button className="ep-btn big cta" autoFocus onClick={onStart}>시작하기 <Arrow /></button>
        <small className="ep-muted">1분이면 준비가 끝나요.</small>
      </div>
      <div className="ep-welcome-art">
        <HeroArt />
        <Mascot mood="tada" size={150} />
      </div>
      <ol className="ep-how" aria-label="만드는 순서">
        {HOW.map((h, i) => (
          <li key={h.title}>
            <Mini mood={h.mood} height={78} />
            <span><strong>{i + 1}. {h.title}</strong><small>{h.text}</small></span>
          </li>
        ))}
      </ol>
    </main>
  );
}
