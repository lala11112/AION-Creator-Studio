// What the guide shows, stop by stop. The screens are pictures of the app itself (public/stage/shots/app-*.webp, 1440 x 900),
// taken with 별바람 and the speech bubble hidden: in the guide 별바람 has stepped out of the screen to explain it.
// When a screen of the app changes, take its picture again and move the boxes here with it.
import type { Pose } from "./kit";

/** tab: which part; shot: the screen; box: what is being talked about, in the screen's own pixels; zoom: how close the screen comes;
 *  stand: where 별바람 stands (r: right of it, l: left of it, up: below it pointing up, home: on the podium); tap: it is a button to press. */
export type Stop = {
  tab: number; shot: string; box?: [number, number, number, number]; zoom?: number; stand: "home" | "up" | "l" | "r"; pose?: Pose; tap?: boolean; line: string;
};
export const TABS = ["시작", "1 주제", "2 줄거리", "3 제작", "4 목소리", "5 완성", "유니티 없이"];
export const WHERE: Record<string, string> = {
  topic: "주제", cards: "주제 추천", outline: "줄거리", making: "제작 중", scene: "장면 확인", voice: "목소리", final: "완성", done: "완성한 영상", wizard: "간단한 게임 만들기",
  monitor: "로비 · 모니터", home: "로비",
};
export const TOUR: Stop[] = [
  { tab: 0, shot: "topic", stand: "home", pose: "hello", line: "안녕하세요, 별바람이에요! 진짜 앱 화면을 보면서 같이 해 봐요." },
  { tab: 0, shot: "topic", box: [447, 99, 546, 78], zoom: 1.25, stand: "up", line: "위에 필름 다섯 칸이 보이죠? 왼쪽부터 차례로 가면 한 편이 돼요." },
  { tab: 1, shot: "topic", box: [627, 299, 541, 51], zoom: 1.2, stand: "up", line: "먼저 여기! 이번 편에 만들 기능을 한 줄로 써요." },
  { tab: 1, shot: "topic", box: [627, 364, 87, 20], zoom: 1.6, stand: "l", tap: true, line: "뭘 쓸지 모르겠으면 [주제 추천받기]를 눌러요." },
  { tab: 1, shot: "cards", box: [627, 401, 712, 324], zoom: 1, stand: "home", line: "AI가 골라 준 카드예요. 마음에 드는 걸 누르면 끝!" },
  { tab: 1, shot: "topic", box: [1182, 298, 157, 53], zoom: 1.35, stand: "l", tap: true, line: "다 정했으면 [줄거리 받기]를 눌러요." },
  { tab: 2, shot: "outline", box: [627, 293, 712, 108], zoom: 1.2, stand: "l", line: "AI가 써 온 줄거리예요. 세 줄만 읽어 봐요." },
  { tab: 2, shot: "outline", box: [627, 414, 172, 53], zoom: 1.4, stand: "l", tap: true, line: "좋으면 [이대로 만들기]! 아쉬우면 밑의 [다시 받기]를 눌러요." },
  { tab: 3, shot: "making", box: [627, 297, 712, 128], zoom: 1.15, stand: "l", line: "이제 AI가 게임을 만들어요. 기다리기만 하면 돼요." },
  { tab: 3, shot: "making", box: [981, 32, 120, 33], zoom: 1.3, stand: "up", line: "만드는 과정은 제가 다 찍어요. 위에 [자동 촬영 중]이 켜져 있죠?" },
  { tab: 3, shot: "scene", box: [681, 316, 604, 340], zoom: 1, stand: "l", line: "찍어 온 장면이에요. 잘 나왔는지 보기만 하면 돼요." },
  { tab: 3, shot: "scene", box: [655, 708, 224, 52], zoom: 1.3, stand: "l", tap: true, line: "마음에 들면 [이대로 쓰고 다음 장면], 아쉬우면 [다시 만들기]!" },
  { tab: 4, shot: "voice", box: [655, 675, 105, 53], zoom: 1.4, stand: "l", tap: true, line: "이제 목소리! [● 녹음]을 누르고 대사를 한 줄씩 읽어요." },
  { tab: 4, shot: "voice", box: [818, 739, 94, 20], zoom: 1.6, stand: "r", tap: true, line: "녹음이 부담되면 [녹음 대신 TTS]를 눌러요. 대신 읽어 줘요." },
  { tab: 5, shot: "final", box: [627, 298, 192, 55], zoom: 1.4, stand: "l", tap: true, line: "마지막이에요! [MP4 만들기]를 딸깍!" },
  { tab: 5, shot: "done", box: [722, 518, 523, 294], zoom: 1, stand: "home", pose: "celebrate", line: "한 편 완성! 이 영상이 그대로 포트폴리오가 돼요." },
  { tab: 5, shot: "done", box: [627, 298, 145, 54], zoom: 1.3, stand: "l", tap: true, line: "[파일로 저장]을 누르면 영상이 내 컴퓨터에 남아요." },
  { tab: 5, shot: "done", box: [780, 298, 149, 54], zoom: 1.3, stand: "l", tap: true, line: "유튜브에 올릴 거면 [쇼츠 저장]! 세로 영상에 썸네일, 제목까지 같이 만들어 뒀어요." },
  { tab: 6, shot: "wizard", box: [627, 360, 712, 56], zoom: 1.2, stand: "l", line: "유니티가 없어도 돼요. 게임 이름만 지으면 바로 시작해요." },
  { tab: 6, shot: "monitor", box: [621, 307, 478, 80], zoom: 1, stand: "r", tap: true, line: "만든 게임은 로비의 모니터를 눌러 [게임 해보기]로 바로 해 볼 수 있어요." },
  { tab: 6, shot: "home", box: [952, 202, 456, 126], zoom: 1.15, stand: "home", pose: "thumbsup", tap: true, line: "이제 준비 끝! 로비에서 [기록 시작하기]를 눌러 첫 편을 만들어 봐요." },
];
