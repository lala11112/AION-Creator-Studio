// What the manual says, page by page. build.mjs turns this into web/public/guide (pNN.jpg, guide.pdf, index.json).
//
// A page: { layout, chip, h, lead, step?, key?, starts?, pics, calls, note?, foot? }
//   layout  'side' (pictures on the left, callouts beside them) or 'row' (pictures in a row, callouts under them);
//           'cover', 'overview', 'prep', 'sounds', 'help', 'facts' are one page each
//   step    which of the five steps is lit in the corner (0: none yet, 6: all done); left out: no steps shown
//   key     the app opens the manual at the first page with the key of the step it is on (CHAPTERS)
//   starts  steps that have a page of their own inside a chapter
// A picture: { shot, crop, marks } - shot is a name shoot.mjs took; crop is 'full', a rectangle key of marks-*.json,
//   { of: keys, pad }, or [x, y, w, h] in the app window's 1440x900; { image, size } is a file of assets/ instead.
// A mark: [number, rectangle key | keys | [x, y, w, h], kind, where the number sits]  kind: 'do' the thing to press,
//   'opt' used only when needed, 'see' something to look at. A callout: [number, kind, title, text].
export const EDITION = 4;
export const DATE = '2026년 12월 7일';
/** The chapter chips of the manual in the app: [key the app asks for, label]. Each key is a page's `key` below. */
export const CHAPTERS = [['series', '로비'], ['topic', '1 주제'], ['outline', '2 줄거리'], ['board', '3 제작'], ['voice', '4 목소리'],
  ['final', '5 완성'], ['python', '간단한 게임'], ['help', '막혔을 때']];

const full = (shot, marks = [], more = {}) => ({ shot, crop: 'full', marks, ...more });
/** The film strip and the paper under it: what a step looks like. */
const stage = (shot, marks = [], more = {}) => ({ shot, crop: { of: ['reel', 'paper'], pad: 14 }, marks, ...more });
const paper = (shot, marks = [], more = {}) => ({ shot, crop: 'paper', marks, ...more });
/** The top of the paper only: its heading, the button and the links under it. */
const card = (shot, height, marks = [], more = {}) => ({ shot, crop: [578, 164, 810, height], marks, ...more });
const part = (shot, of, pad, marks = [], more = {}) => ({ shot, crop: { of, pad }, marks, ...more });

export const pages = [
  { layout: 'cover', title: '표지', h: '사용 가이드',
    lead: '클릭 한번으로 당신의 모든 과정을\n영상으로 기록하세요!', sub: '주제 한 줄에서 MP4까지, 그림으로 보는 한 편 만드는 길',
    pills: ['그림 {pics}장 · {pages}쪽', '새 화면: 로비 · 무대 · 별바람', 'AI 고르기 · 유니티 없이 게임 만들기', 'PC 목소리(무료) · 두 가지 설명서'],
    fine: `그림은 연습 화면이에요. 그림 속 AI와 유니티는 대역이에요. 시간은 실제 게임으로 한 편을 만들며 잰 값이에요. · ${DATE} 판 (${EDITION}판)`,
    pics: [full('lobby-game')] },

  { layout: 'overview', chip: '한눈에', h: '다섯 단계면 한 편이에요', lead: '단계마다 진한 버튼은 하나예요. 그 버튼만 따라가면 돼요.',
    cards: [
      ['주제', '13-idea', '만들 기능을 한 줄로 써요', '원하면 주제를 추천해요', '추천은 30초~1분'],
      ['줄거리', '15-writing', '세 줄을 읽고 [이대로 만들기]', '줄거리와 대사를 써요', '1분쯤'],
      ['제작', '03-fixing', '장면 영상을 보고 골라요', '게임을 고치거나 만들고 찍어 와요', '장면마다 8~16분'],
      ['목소리', '05-recording', '한 줄씩 녹음하거나 [녹음 대신 TTS]', 'PC 목소리(무료)나 TTS(유료)로 읽어요', 'TTS는 12줄에 1분쯤'],
      ['완성', '11-celebrate', '[MP4 만들기]를 눌러요', '화면·목소리·자막을 묶어요', '30초 안'],
    ],
    sum: '한 편 = 장면 3개 · 대사 10~12줄 · 영상 1분 안팎',
    fine: '시간은 12월 4일과 6일에 실제 게임으로 만들며 잰 값이에요(주제 추천만 화면에 나오는 안내). 유니티 없이 만드는 간단한 게임은 장면마다 2~4분이에요. 몇 번 잰 것이라 달라질 수 있어요.' },

  { layout: 'prep', chip: '준비', h: '시작하기 전에', lead: '게임 종류에 따라 챙길 것이 달라요. 유니티 없이 만드는 간단한 게임은 AI 하나면 돼요.',
    items: [
      ['앱 켜기: AION Creator Studio.exe', '켜면 화면에는 ‘딸깍 PD’라고 나와요.'],
      ['AI 하나에 로그인해 두기', 'Claude Code · Codex · Gemini 중 하나. 로비의 [설정] → ‘🤖 AI’에서 골라요.'],
      ['유니티 게임이면: 유니티에서 게임을 열어 두기', 'AI가 고친 게임을 유니티가 테스트하고 찍어요. 유니티 게임은 아직 Claude Code만 고쳐요.'],
      ['유니티 게임이면: 게임의 변경을 커밋해 두기', '깨끗한 상태여야 제작이 시작돼요. 장면마다 커밋이 남아서 되돌릴 수 있어요.'],
      ['간단한 게임(파이썬)이면: 더 없어요', '유니티도 OBS도 필요 없어요. 앱과 AI 하나면 돼요.'],
      ['목소리: 녹음, PC 목소리(무료), TTS(유료) 중 하나', 'TTS를 쓸 때만 fal.ai 키를 [설정]에 넣어요.'],
    ],
    pics: [part('board-list', ['fold', 'rows', 'ready'], [14, 12, 14, 16])],
    cap: '제작 화면의 [장면 목록]을 펼치면 준비 상태가 이렇게 보여요.',
    note: '빠진 것이 있으면 앱이 한 줄로 알려 줘요. 처음 한 번만 챙기면 돼요.' },

  { layout: 'row', chip: '처음', h: '앱을 켜면 이렇게 시작해요', lead: '타이틀 화면을 누르면 ‘이렇게 기록돼요’가 한 번 나오고, 딸깍! 하며 로비가 열려요.',
    picH: 272,
    pics: [full('title', [[1, 'start', 'do', 'r']]), full('intro', [[2, [922, 150, 446, 316], 'see', 'l'], [3, 'skip', 'opt', 'l']])],
    calls: [
      [1, 'do', '[▶ 화면을 눌러 시작]', '화면 아무 곳이나 눌러도, 아무 키나 눌러도 돼요.'],
      [2, 'see', '이렇게 기록돼요', '앱이 해 주는 일 네 가지를 차례로 보여 줘요. 앱을 켤 때마다 한 번 나와요.'],
      [3, 'opt', '누르면 바로 건너뛰어요', '다시 보려면 로비의 [이렇게 기록돼요 다시 보기]를 눌러요.'],
    ],
    note: '마지막에는 딸깍! 하고 슬레이트가 닫히면서 로비가 열려요.' },

  { layout: 'side', key: 'series', chip: '로비', step: 0, h: '로비에서 시작해요', lead: '로비에서는 별바람이 맞아 줘요. 진한 버튼 하나가 지금 할 일이에요.',
    pics: [full('lobby-first', [[1, 'record', 'do', 'l'], [2, 'simple', 'opt', 'l'], [3, 'past', 'opt', 'l'], [4, 'manual', 'opt', 'l'],
      [5, 'settings', 'opt', 'l'], [6, 'say', 'see', 'l']])],
    calls: [
      [1, 'do', '[기록 시작하기]', '처음에는 내 게임 폴더를 물어봐요. 유니티 프로젝트 폴더를 고르면 연결돼요.'],
      [2, 'opt', '[유니티 없이 게임 만들기]', '유니티가 없어도 돼요. ‘간단한 게임’ 쪽에 있어요.'],
      [3, 'opt', '[지난 편 보기]', '그동안 기록한 편을 모아 봐요.'],
      [4, 'opt', '[설명서]', '별바람이 하나씩 직접 알려 줘요. 그 안의 [글로 읽기]가 이 가이드예요.'],
      [5, 'opt', '[설정]', 'AI, 시리즈, 목소리. 두 쪽 뒤부터 있어요.'],
      [6, 'see', '별바람의 말풍선', '지금 할 일을 한 줄로 알려 줘요.'],
    ],
    note: '별바람을 마우스로 집어서 옮길 수 있어요. 의자에 내려놓아 보세요.' },

  { layout: 'row', chip: '로비', step: 0, h: '로비의 모니터에는 내 게임이', lead: '게임을 연결하면 앱이 게임을 8초쯤 찍어서 로비의 모니터에 틀어 줘요.',
    picH: 272,
    pics: [full('lobby-game', [[1, 'monitor', 'see', 't'], [2, 'record', 'do', 'l'], [3, 'room', 'opt', 'r']]),
      part('monitor-unity', ['panel'], [150, 86, 150, 250], [[4, 'again', 'opt', 'r']])],
    calls: [
      [1, 'see', '모니터에 내 게임이 나와요', '앱이 찍어 온 8초 영상이에요. 소리 없이 계속 돌아요.'],
      [2, 'do', '[기록 시작하기]', '게임이 연결되면 그 게임의 첫 편을 만들러 가요.'],
      [3, 'opt', '[방 구경하기]', '메뉴를 치우고 방을 둘러봐요. 모니터와 스피커를 누를 수 있어요.'],
      [4, 'opt', '모니터를 누르면 [새로 찍기]', '모니터 영상을 다시 찍어요. 유니티 게임은 유니티에 열려 있어야 해요.'],
    ],
    note: '방을 구경할 때 스피커를 누르면 로비 음악이 바뀌어요. 지금 곡 이름은 화면 위쪽에 보여요.' },

  { layout: 'row', chip: '설정', step: 0, h: '설정에 있는 것', lead: '로비의 [설정]이나 작업 화면의 설정 버튼으로 열어요. 처음 한 번 AI를 고르면, 평소에는 열 일이 거의 없어요.',
    picH: 268, cols: 3,
    pics: [part('settings-top', ['series', 'ai', 'fold'], [28, 64, 28, 16], [[1, 'series', 'see', 'inr'], [2, 'ai', 'do', 'tr']]),
      part('settings-tts', ['sect', 'game', 'save'], [28, 16, 28, 24], [[3, 'sect', 'see', 'inr'], [4, 'game', 'opt', 'l'], [5, 'save', 'do', 't']])],
    calls: [
      [1, 'see', '시리즈', '[이 시리즈 설정]에서 이름, 내 이름, 게임 종류를 바꿔요.'],
      [2, 'do', '🤖 AI: 하나 골라요', '처음에는 아무것도 골라져 있지 않아요. 다음 쪽에 있어요.'],
      [3, 'see', 'AI 목소리 (TTS)', '목소리 모델, 목소리 이름, fal.ai 키. ‘PC 목소리 (무료)’도 여기서 골라요.'],
      [4, 'opt', '[게임 시리즈 전용]', 'OBS 비밀번호와 미리보기 확인.'],
      [5, 'do', '[저장]', '바꾼 뒤에 눌러야 남아요. 아래에 늘 보여요.'],
    ],
    note: 'fal.ai 키는 옆의 [키 저장]으로 따로 저장해요. 예전 화면은 맨 아래 [이전 화면 열기].' },

  { layout: 'row', chip: 'AI 고르기', step: 0, h: 'AI 고르기 ① 하나 고르면 다 해요', lead: '고른 AI가 주제, 줄거리, 대본, 게임 만들기를 다 해요.',
    picH: 200,
    pics: [part('ai-none', ['cards', 'fold'], [28, 64, 28, 16], [], { cap: '처음에는 아무것도 골라져 있지 않아요.' }),
      part('ai-cards', ['cards', 'fold'], [28, 64, 28, 16], [[1, 'card', 'do', 't'], [2, 'lines', 'see', 'inr'], [3, 'fold', 'opt', 'inr']])],
    calls: [
      [1, 'do', '카드 하나를 눌러요', 'Claude Code · Codex · Gemini. 카드 아래에 연결 상태가 보여요.'],
      [2, 'see', '누가 무엇을 하는지 한 줄'],
      [3, 'opt', '[고급 설정]', '일마다 다른 AI를 쓸 때만. 다음 쪽에 있어요.'],
    ],
    note: '고른 뒤에 [저장]을 눌러요. 앱이 대신 AI를 바꾸는 일은 없어요.' },

  { layout: 'row', chip: 'AI 고르기', step: 0, h: 'AI 고르기 ② 일마다 다른 AI', lead: '유니티 게임 고치기는 아직 Claude Code만 돼요.',
    picH: 296,
    pics: [part('ai-advanced', ['fold', 'rows'], [28, 16, 28, 16], [[1, 'rows', 'see', 'tl'], [2, 'pick', 'opt', 'inr'], [3, 'model', 'opt', 'inr']]),
      part('ai-game-codex', ['rows'], [44, 16, 44, 62], [[4, 'warn', 'see', 'b']])],
    calls: [
      [1, 'see', '일 셋', '주제 고르기 · 줄거리·대본 · 게임 만들기. 줄을 누르면 펼쳐져요.'],
      [2, 'opt', 'AI', '‘메인 따름’이면 위에서 고른 AI가 해요.'],
      [3, 'opt', '모델 · 추론 강도', '‘자동’이면 충분해요. 높을수록 오래 생각해요.'],
      [4, 'see', '못 하는 일은 알려 줘요', '게임 만들기에 Codex나 Gemini를 고르면 한 줄이 붙어요. 간단한 게임(파이썬)은 돼요.'],
    ] },

  { layout: 'side', chip: 'AI 고르기', step: 0, h: 'AI 고르기 ③ 연결 안 됨이면', lead: '로그인은 각 AI의 앱에서 해요. 그다음 [다시 확인]을 눌러요.',
    picW: 590, split: [0.44, 0.56],
    pics: [part('ai-help', ['cards', 'help'], [28, 64, 28, 20], [[1, 'words', 'see', 'r'], [2, 'recheck', 'do', 'r']]),
      stage('ai-needed', [[3, 'open', 'do', 'b']])],
    calls: [
      [1, 'see', '‘로그인 필요’ · ‘설치 필요’', '카드 아래에 이렇게 보이면 아직 못 써요.'],
      [2, 'do', '[다시 확인]', '설치하고 로그인한 뒤에 눌러요.'],
      [3, 'do', '단계 화면에서는 [설정 열기]', '고른 AI가 연결돼 있지 않으면 이 한 줄이 나와요. 누르면 설정으로 가요.'],
    ] },

  { layout: 'row', chip: '설정', step: 0, h: '시리즈의 게임 종류는 셋', lead: '[설정] → [이 시리즈 설정] → 자세한 설정 안에 있어요.',
    picH: 262,
    pics: [part('series-unity', ['kinds', 'unity', 'save'], [45, 24, 28, 24], [[1, 'kinds', 'do', 'r'], [2, 'unity', 'see', 'r']]),
      part('series-python', ['kinds', 'line', 'save'], [45, 24, 28, 24], [[3, 'line', 'see', 'r'], [4, 'save', 'do', 't']])],
    calls: [
      [1, 'do', '게임 없음 · 간단한 게임(파이썬) · 유니티 게임', '하나를 골라요.'],
      [2, 'see', '유니티 게임일 때만', '게임 폴더와 OBS 장면 칸이 보여요.'],
      [3, 'see', '간단한 게임(파이썬)', 'AI가 게임을 만들고 앱이 찍어요.'],
      [4, 'do', '[저장]', '게임 파일과 편은 그대로예요. 유니티 폴더 연결은 풀려서, 돌아오면 다시 골라요.'],
    ] },

  { layout: 'side', chip: '설정', step: 0, h: 'AI 꾸미기 켜기', lead: '처음엔 꺼져 있어요. [설정]에서 켜 두면 영상을 만들 때 AI가 알아서 넣어요.',
    pics: [part('settings-fx', ['expert', 'panel', 'save'], [28, 20, 28, 24], [[1, 'sound', 'do', 'inr'], [2, 'screen', 'do', 'inr'], [3, 'save', 'do', 't']])],
    calls: [
      [1, 'do', '효과음 넣기', '알맞은 자리에 효과음을 넣어요.'],
      [2, 'do', '화면 효과 넣기', '페이드, 장면 전환, 줌, 튀어나오는 글자를 넣어요.'],
      [3, 'do', '[저장]을 눌러요'],
    ],
    note: '효과가 들어간 영상은 ‘5 완성 · AI 꾸미기’ 쪽에 있어요.' },

  { layout: 'side', chip: '설명서', step: 0, h: '설명서 ① 별바람이 직접 알려 줘요', lead: '로비의 [설명서]를 누르면 별바람이 실제 화면을 짚어 가며 하나씩 알려 줘요.',
    pics: [full('guide-star', [[1, 'next', 'do', 't'], [2, 'back', 'opt', 't'], [3, 'talk', 'see', 't'], [4, 'book', 'opt', 'b'], [5, 'close', 'opt', 'b']])],
    calls: [
      [1, 'do', '[다음]', '한 장씩 넘겨요. 말풍선을 눌러도 넘어가요.'],
      [2, 'opt', '[이전]'],
      [3, 'see', '별바람의 말', '화면의 어디를 보면 되는지 동그라미로 짚어 줘요.'],
      [4, 'opt', '[글로 읽기]', '이 가이드가 열려요. 다음 쪽에 있어요.'],
      [5, 'opt', '[로비로]', '언제든 닫을 수 있어요.'],
    ] },

  { layout: 'side', chip: '설명서', step: 0, h: '설명서 ② 글로 읽는 설명서', lead: '작업 화면의 책 버튼을 누르면 지금 단계의 쪽부터 보여요. 별바람 설명의 [글로 읽기]도 같아요.',
    pics: [full('manual-sheet', [[1, 'chips', 'opt', 'b'], [2, 'pdf', 'opt', 'b'], [3, 'next', 'do', 't'], [4, 'close', 'opt', 'b'], [5, 'prev', 'opt', 't']])],
    calls: [
      [1, 'opt', '단계 칩', '누르면 그 단계의 첫 쪽으로 가요.'],
      [2, 'opt', '[PDF로 열기]', '이 가이드를 PDF 프로그램으로 열어요.'],
      [3, 'do', '[다음 쪽 →]', '← → 키도 돼요.'],
      [4, 'opt', '[닫기]', 'Esc도 돼요. 아래 화면은 그대로예요.'],
      [5, 'opt', '[← 앞 쪽]'],
    ],
    note: '설명서를 열어도 돌던 작업은 멈추지 않아요.' },

  { layout: 'side', chip: '작업 화면', step: 1, h: '작업 화면은 무대예요', lead: '[기록 시작하기]를 누르면 무대로 가요. 다섯 단계 내내 같은 자리에 같은 것이 있어요.',
    pics: [full('topic', [[1, 'reel', 'see', 'l'], [2, 'paper', 'do', 'inbr'], [3, 'talk', 'see', 't'], [4, 'rec', 'see', 'l'], [5, 'book', 'opt', 'b'],
      [6, 'gear', 'opt', 'b'], [7, 'lobbyBtn', 'opt', 'b']])],
    calls: [
      [1, 'see', '필름 다섯 칸', '지금 단계가 노랗게 켜져요. 끝난 칸을 누르면 그 단계를 다시 봐요.'],
      [2, 'do', '종이', '지금 할 일은 늘 이 종이에 있어요. 진한 버튼 하나만 누르면 돼요.'],
      [3, 'see', '별바람', '지금 무슨 일이 벌어지는지 말풍선으로 알려 줘요.'],
      [4, 'see', '자동 촬영 표시', 'AI가 게임을 만드는 동안 ‘자동 촬영 중’으로 바뀌어요.'],
      [5, 'opt', '책 버튼', '글로 읽는 설명서가 지금 단계의 쪽부터 열려요.'],
      [6, 'opt', '설정 버튼'],
      [7, 'opt', '[로비로]', '언제든 나가도 돼요. 하던 편은 그대로 남아요.'],
    ] },

  { layout: 'side', key: 'topic', chip: '1 주제', step: 1, h: '만들 기능을 한 줄로 써요', lead: '이번 편에서 게임에 넣을 기능 하나면 돼요.',
    pics: [stage('topic', [[1, 'input', 'do', 'b'], [2, 'go', 'do', 'b'], [3, 'suggest', 'opt', 'r']])],
    calls: [
      [1, 'do', '만들 기능을 한 줄로 써요', '예: 2단 점프 넣기'],
      [2, 'do', '[줄거리 받기]를 눌러요', 'AI가 줄거리를 쓰기 시작해요.'],
      [3, 'opt', '[주제 추천받기]', '생각이 안 날 때 눌러요. 30초~1분 걸려요.'],
    ],
    note: 'AI는 버튼을 눌렀을 때만 일해요. 화면을 여는 것만으로는 아무것도 시작되지 않아요.' },

  { layout: 'side', chip: '1 주제', step: 1, h: '주제를 추천받을 수도 있어요', lead: 'AI가 주제 카드를 몇 장 가져와요.',
    pics: [stage('topic-cards', [[1, 'card', 'do', 'tl'], [2, 'more', 'opt', 'r']])],
    calls: [
      [1, 'do', '마음에 드는 카드를 눌러요', '누르면 그 주제로 바로 줄거리를 받아요.'],
      [2, 'opt', '[다른 주제 보기]', '카드를 새로 받아요.'],
    ] },

  { layout: 'side', key: 'outline', chip: '2 줄거리', step: 2, h: 'AI가 줄거리를 쓰는 동안', lead: '기다리기만 하면 돼요. 실제로 재 보니 1분쯤 걸렸어요.',
    pics: [stage('outline-wait', [[1, 'bar', 'see', 'tl'], [2, 'stop', 'opt', 'r']])],
    calls: [
      [1, 'see', '진행 막대', '지금 하는 일과 흐른 시간이 보여요.'],
      [2, 'opt', '[그만두기]', '멈출 수 있어요. 다시 받으면 돼요.'],
    ],
    note: '로비에 다녀와도 계속 쓰고 있어요. 실패하면 이 화면에 이유가 한 줄로 남아요.' },

  { layout: 'side', chip: '2 줄거리', step: 2, h: '세 줄만 읽으면 돼요', lead: '장면마다 한 줄이에요. 대본을 다 읽지 않아도 돼요.',
    pics: [stage('outline', [[1, 'list', 'see', 'tl'], [2, 'go', 'do', 'r'], [3, 'again', 'opt', 'l'], [4, 'lines', 'opt', 'r']])],
    calls: [
      [1, 'see', '장면 셋, 한 줄씩', '이 편에서 일어나는 일이에요.'],
      [2, 'do', '[이대로 만들기]', '누르면 AI가 게임을 고치기 시작해요.'],
      [3, 'opt', '[다시 받기]', '새로 받아요. 고친 대사가 있으면 먼저 물어봐요.'],
      [4, 'opt', '[대본 보기]', '대사를 한 줄씩 봐요. 원할 때만.'],
    ] },

  { layout: 'side', starts: ['lines', 'script'], chip: '2 줄거리', step: 2, h: '대본 보기: 한 번에 한 줄', lead: '원할 때만 들어와요. 대사가 한 줄씩 나와요.',
    pics: [stage('lines', [[1, 'now', 'see', 'inr'], [2, 'next', 'do', 'r'], [3, 'prev', 'opt', 'l'], [4, 'pos', 'see', 'l'], [5, 'detail', 'opt', 'r']])],
    calls: [
      [1, 'see', '지금 줄', '위의 흐린 줄은 바로 앞 대사예요.'],
      [2, 'do', '[다음 줄]', 'Enter나 → 키도 돼요.'],
      [3, 'opt', '[← 앞 줄]', '← 키도 돼요.'],
      [4, 'see', '2 / 9', '전체 9줄 중 2번째 줄이에요.'],
      [5, 'opt', '[자세히 고치기]', '장면을 더하거나 빼는 화면이에요.'],
    ] },

  { layout: 'row', chip: '2 줄거리', step: 2, h: '고칠 줄은 그 자리에서', lead: '줄의 글을 누르면 바로 고칠 수 있어요.',
    picH: 300,
    pics: [paper('line-edit', [[1, 'input', 'do', 't'], [2, 'save', 'do', 'r'], [3, 'remove', 'opt', 'b'], [4, 'insert', 'opt', 'r']]),
      paper('line-insert', [[5, 'who', 'opt', 'l'], [null, 'input', 'see']])],
    calls: [
      [1, 'do', '글을 눌러 고쳐 써요'],
      [2, 'do', '[저장]', 'Enter도 돼요. 그만두려면 Esc.'],
      [3, 'opt', '[이 줄 빼기]'],
      [4, 'opt', '[아래에 줄 넣기]', '새 줄 칸이 바로 아래에 열려요.'],
      [5, 'opt', '말하는 사람', '눌러서 고를 수 있어요.'],
    ], cols: 5 },

  { layout: 'row', chip: '2 줄거리', step: 2, h: '되돌리기, 그리고 끝 카드', lead: '잘못 고쳤으면 되돌리고, 다 봤으면 만들러 가요.',
    picH: 270,
    pics: [paper('line-undo', [[1, 'undo', 'opt', 'r']]), paper('lines-end', [[2, 'go', 'do', 'r'], [3, 'again', 'opt', 'r'], [4, 'back', 'opt', 'r']])],
    calls: [
      [1, 'opt', '[되돌리기]', '고친 바로 뒤에 보여요. 다음 줄로 가면 사라져요.'],
      [2, 'do', '[이대로 만들기]', '마지막 줄 다음에 나와요.'],
      [3, 'opt', '[처음부터 다시 보기]'],
      [4, 'opt', '[← 줄거리로]', '언제든 돌아갈 수 있어요.'],
    ],
    note: '끝 카드에서는 Enter가 듣지 않아요. 줄을 넘기다가 실수로 제작을 시작하지 않게요.' },

  { layout: 'side', key: 'board', chip: '3 제작', step: 3, h: 'AI가 게임을 고쳐요', lead: '장면 하나씩. 고치고, 테스트하고, 영상을 찍어 와요.',
    pics: [part('board-running', ['rec', 'reel', 'paper', 'lobbyBtn'], [14, 14, 14, 14], [[1, 'bar', 'see', 'tl'], [2, 'stop', 'opt', 'r'], [3, 'list', 'opt', 'inr'], [4, 'rec', 'see', 'l']])],
    calls: [
      [1, 'see', '진행 막대', '화면에 ‘보통 장면마다 8~16분 걸려요’라고 나와요. 두 장면을 만든 뒤에는 이 PC에서 걸린 시간으로 바뀌어요.'],
      [2, 'opt', '[■ 멈추기]', '언제든 멈출 수 있어요.'],
      [3, 'opt', '[장면 목록]', '장면별 상태와 준비 상태를 펼쳐 봐요.'],
      [4, 'see', '자동 촬영 중', 'AI가 게임을 만드는 과정을 찍어 둬요. 그대로 영상 소재가 돼요.'],
    ],
    note: '유니티 게임이면 이 동안 유니티는 만지지 말아 주세요. AI가 유니티로 테스트하고 촬영해요.' },

  { layout: 'side', chip: '3 제작', step: 3, h: '장면 목록을 펼치면', lead: '무엇이 끝났고 무엇이 남았는지 한눈에 보여요.',
    pics: [paper('board-list', [[1, 'rows', 'see', 'tl'], [2, 'ready', 'see', 'inr']])],
    calls: [
      [1, 'see', '장면마다 한 줄', '지금 상태: 완료 · 장면 확인 · 대기.'],
      [2, 'see', '준비 상태', '빠진 것이 있으면 여기에 한 줄로 나와요.'],
    ] },

  { layout: 'side', chip: '3 제작', step: 3, h: '장면 영상을 보고 골라요', lead: 'AI가 고친 게임을 영상으로 보여 줘요.',
    pics: [stage('scene-check', [[1, 'video', 'see', 'in'], [2, 'summary', 'see', 'r'], [3, 'accept', 'do', 'r'], [4, 'links', 'opt', 'r']])],
    calls: [
      [1, 'see', '고친 게임을 찍은 영상', '그 장면의 대사 길이만큼 찍어요(8~30초). 소리 없이 계속 돌아요.'],
      [2, 'see', 'AI가 한 일 한 줄'],
      [3, 'do', '[이대로 쓰고 다음 장면]', '받아들이면 다음 장면을 바로 만들기 시작해요.'],
      [4, 'opt', '아래 링크 셋', '마음에 안 들 때 써요. 다음 두 쪽에 있어요.'],
    ],
    note: '마지막 장면에서는 버튼이 [이대로 쓰고 목소리 넣기]로 바뀌어요.' },

  { layout: 'row', chip: '3 제작', step: 3, h: '게임 글자를 넣거나 빼서 다시 찍기', lead: '처음에는 게임 화면의 글자 없이 찍어요. 필요하면 넣어서 다시 찍어요.',
    picH: 312,
    pics: [paper('reshoot-busy', [[1, 'busy', 'see', 'r'], [2, 'stop', 'opt', 'r']]), paper('reshoot-ui', [[3, 'video', 'see', 'in'], [4, 'back', 'opt', 'r']])],
    calls: [
      [1, 'see', '[글자 넣어 다시 찍기]를 누르면', 'AI는 부르지 않고 촬영만 다시 해요. 실제로 8초 영상에 15초쯤 걸렸어요.'],
      [2, 'opt', '[■ 멈추기]'],
      [3, 'see', '게임 글자가 들어간 영상', '체력 막대, 안내문 같은 화면 글자 전부예요.'],
      [4, 'opt', '[글자 빼고 다시 찍기]', '원래대로 돌아가요.'],
    ] },

  { layout: 'row', chip: '3 제작', step: 3, h: '장면이 마음에 안 들 때', lead: '바꿀 점을 한 줄로 말하거나, 그 장면을 되돌려요.',
    picH: 300,
    pics: [part('scene-check', ['paper'], [12, 12, 12, 40], [[1, 'redo', 'opt', 'b'], [4, 'revert', 'opt', 'b']]),
      part('redo', ['paper'], [12, 12, 12, 40], [[2, 'input', 'do', 't'], [3, 'again', 'do', 't']])],
    calls: [
      [1, 'opt', '[다시 만들기] 링크', '누르면 한 줄 칸이 열려요.'],
      [2, 'do', '바꿀 점을 한 줄로 써요', '예: 발판을 조금 더 높게'],
      [3, 'do', '[다시 만들기]', 'AI가 그 장면을 다시 만들어요.'],
      [4, 'opt', '[되돌리기]', '그 장면이 바꾼 게임을 되돌려요. 가장 최근 장면부터 돼요.'],
    ],
    note: '게임을 바꾸지 않은 장면에는 [되돌리기] 대신 [이 장면 건너뛰기]가 나와요.' },

  { layout: 'side', key: 'voice', chip: '4 목소리', step: 4, h: '내 대사를 한 줄씩 녹음해요', lead: '대본 전체가 아니라, 지금 말할 한 줄만 보여요.',
    pics: [stage('voice', [[1, 'now', 'see', 'inr'], [2, 'rec', 'do', 'r'], [3, 'clip', 'see', 'r'], [4, 'skip', 'opt', 'b'], [5, 'pos', 'see', 'l'], [6, 'tts', 'opt', 'r']])],
    calls: [
      [1, 'see', '지금 말할 한 줄', '연필을 누르면 고칠 수 있어요.'],
      [2, 'do', '[● 녹음]을 누르고 말해요'],
      [3, 'see', '그 장면의 영상', '어떤 장면인지 보면서 말해요.'],
      [4, 'opt', '[건너뛰기 →]', '나중에 녹음해도 돼요.'],
      [5, 'see', '1 / 6', '내 대사 6줄 중 1번째예요.'],
      [6, 'opt', '[녹음 대신 TTS]', '녹음 없이 만드는 길이에요. ‘녹음 없이 만들기’ 쪽에 있어요.'],
    ] },

  { layout: 'row', chip: '4 목소리', step: 4, h: '녹음 → 정지 → 다음 줄', lead: '한 줄에 버튼 세 번이에요.',
    picH: 312,
    pics: [paper('voice-recording', [[1, 'stop', 'do', 'r']]), paper('voice-recorded', [[2, 'take', 'see', 'r'], [3, 'next', 'do', 'r'], [4, 'again', 'opt', 'r']])],
    calls: [
      [1, 'do', '[■ 정지]', '다 말했으면 눌러요.'],
      [2, 'see', '들어 보기', '방금 녹음한 소리예요.'],
      [3, 'do', '[다음 줄]', '마지막 줄에서는 [다 했어요]로 바뀌어요.'],
      [4, 'opt', '[다시 녹음]', '마음에 안 들면 다시 해요.'],
    ] },

  { layout: 'side', chip: '4 목소리', step: 4, h: '전체 대사, 녹음 파일 붙이기', lead: '접혀 있어요. 필요할 때만 펼쳐요.',
    pics: [paper('voice-folds', [[1, 'list', 'see', 'inr'], [2, ['attach', 'choose'], 'opt', 'inr']])],
    calls: [
      [1, 'opt', '[전체 대사]', '모든 줄과 상태가 보여요. 내 줄을 누르면 그 줄로 가요.'],
      [2, 'opt', '[녹음 파일 붙이기]', '다른 곳에서 녹음한 파일을 지금 줄에 붙여요. [파일 고르기]를 눌러요.'],
    ],
    note: '대본을 다 고친 뒤에 녹음하세요. 줄을 넣거나 빼면 줄 번호(S1-L3)가 밀려요.' },

  { layout: 'side', chip: '4 목소리', step: 4, h: '다른 목소리는 PC 목소리나 TTS로', lead: '내가 말하지 않는 줄이에요. 무료 PC 목소리도, 유료 TTS도 돼요.',
    picW: 590,
    pics: [card('tts-ask', 300, [[1, 'sum', 'see', 'r'], [2, 'make', 'do', 'r'], [3, 'pc', 'opt', 'r'], [4, 'skip', 'opt', 'r']]),
      card('tts-pay', 300, [[5, 'pay', 'do', 'r'], [6, 'cancel', 'opt', 'r']])],
    calls: [
      [1, 'see', '값을 먼저 보여 줘요', '몇 줄에 얼마인지.'],
      [2, 'do', '[TTS 만들기]', '아직 결제되지 않아요.'],
      [3, 'opt', '[무료 PC 목소리로 바꾸기]', '결제 없이 이 PC의 목소리로 읽어요.'],
      [4, 'opt', '[그냥 완성하러 가기]', '목소리 없이 넘어가요.'],
      [5, 'do', '[$○ 결제하고 만들기]', '한 번 더 눌러야 결제돼요.'],
      [6, 'opt', '[취소]'],
    ],
    note: 'TTS는 fal.ai로 만들어요. 키는 [설정]의 ‘AI 목소리 (TTS)’에 넣어요.' },

  { layout: 'row', chip: '4 목소리', step: 4, h: '목소리가 끝나면', lead: '다 했으면 완성하러 가요. 빠뜨린 줄은 앱이 알려 줘요.',
    picH: 230, arrow: false,
    pics: [paper('voice-done', [[1, 'go', 'do', 'r']]), paper('voice-missing', [[2, 'missing', 'opt', 'r']])],
    calls: [
      [1, 'do', '[완성하러 가기]', '목소리가 다 들어갔을 때.'],
      [2, 'opt', '[녹음 안 한 줄로 가기]', '빠뜨린 줄이 몇 개인지 알려 주고, 그 줄로 데려가요.'],
    ], cols: 2 },

  { layout: 'side', chip: '4 목소리 · 녹음 없이', step: 4, h: '녹음 없이 만들기 ① [녹음 대신 TTS]', lead: '녹음하기 싫은 날에는 내 대사도 PC 목소리나 TTS로 만들어요.',
    picW: 580, split: [0.45, 0.55],
    pics: [part('voice', ['now', 'rec', 'prev', 'tts'], [22, 14, 30, 18], [[1, 'tts', 'do', 'r']]),
      card('notts-card', 286, [[2, 'sum', 'see', 'r'], [3, 'pc', 'opt', 'r'], [4, 'open', 'opt', 'r']])],
    calls: [
      [1, 'do', '[녹음 대신 TTS]를 눌러요', '녹음 안 한 내 대사가 모두 이 카드로 와요. 녹음한 줄은 그대로 써요.'],
      [2, 'see', '몇 줄에 얼마인지', '유료 TTS로 만들 때의 값이에요.'],
      [3, 'opt', '[무료 PC 목소리로 바꾸기]', '돈 없이 바로 만들어요. 다음 쪽에 있어요.'],
      [4, 'opt', '[설정 열기]', '유료 TTS로 할 때, 처음 한 번 내 목소리 이름을 정해요.'],
    ] },

  { layout: 'side', chip: '4 목소리 · 녹음 없이', step: 4, h: '녹음 없이 만들기 ② PC 목소리 (무료)', lead: '결제 없이 이 PC의 목소리로 읽어요.',
    picW: 470, split: [0.34, 0.38, 0.28],
    pics: [card('notts-pc', 270, [[1, 'make', 'do', 'r']]), card('notts-reading', 290, [[2, 'bar', 'see', 'tl']]), card('voice-done', 216, [[3, 'go', 'do', 'r']])],
    calls: [
      [1, 'do', '[PC 목소리로 만들기]', '‘무료예요’라고 쓰여 있어요. 누르면 바로 만들어요.'],
      [2, 'see', '한 줄씩 읽는 중', '인터넷도 키도 필요 없어요.'],
      [3, 'do', '[완성하러 가기]', '녹음 없이 목소리가 다 들어갔어요.'],
    ],
    note: '[설정]의 목소리 모델에서 ‘PC 목소리 (무료)’를 골라도 같아요. 버튼이 흐리면 Windows에 한국어 목소리가 없는 거예요.' },

  { layout: 'side', chip: '4 목소리 · 녹음 없이', step: 4, h: '녹음 없이 만들기 ③ 유료 TTS: 내 목소리 이름', lead: '[설정]의 아랫부분이에요. 한 번 저장해 두면 다음 편에도 그대로 써요.',
    pics: [part('settings-tts', ['sect', 'game', 'save'], [28, 16, 28, 24], [[1, 'model', 'do', 'inr'], [2, 'mine', 'do', 'tr'], [3, 'others', 'opt', 'tl'], [4, ['key', 'keySave'], 'do', 'inr'], [5, 'save', 'do', 't']])],
    calls: [
      [1, 'do', '목소리 모델', '모델마다 값과 목소리 이름이 달라요. ‘PC 목소리 (무료)’도 여기 있어요.'],
      [2, 'do', '내 이름의 목소리를 써요', '그 모델에 있는 목소리 이름이에요. 예: Liam'],
      [3, 'opt', '다른 사람 목소리', '대본에 나오는 다른 이름마다 한 칸이에요.'],
      [4, 'do', 'fal.ai 키', 'TTS를 만들어 주는 곳의 키예요. 한 번만 넣고 [키 저장]을 눌러요.'],
      [5, 'do', '[저장]', '창이 닫히고 [TTS 만들기]가 나와요.'],
    ] },

  { layout: 'side', chip: '4 목소리 · 녹음 없이', step: 4, h: '녹음 없이 만들기 ④ 값을 보고 결제', lead: '값을 먼저 보여 주고, 한 번 더 눌러야 결제돼요.',
    picW: 590,
    pics: [card('notts-ask', 286, [[1, 'sum', 'see', 'r'], [2, 'make', 'do', 'r']]), card('notts-pay', 286, [[3, 'pay', 'do', 'r'], [4, 'cancel', 'opt', 'r']])],
    calls: [
      [1, 'see', '몇 줄에 얼마인지', '12월 4일 실제 편에서는 ‘12줄 · 약 $0.023’으로 나왔어요.'],
      [2, 'do', '[TTS 만들기]', '아직 결제되지 않아요.'],
      [3, 'do', '[$○ 결제하고 만들기]', '여기서 결제돼요. 실제로 12줄에 1분쯤 걸렸어요.'],
      [4, 'opt', '[취소]'],
    ],
    note: '결제는 내 fal.ai 계정에서 돼요. 누르기 전에는 아무것도 보내지 않아요.' },

  { layout: 'row', key: 'final', chip: '5 완성', step: 5, h: 'MP4로 묶어요', lead: '버튼 하나면 화면, 목소리, 자막이 한 파일이 돼요.',
    picH: 250,
    pics: [stage('final-ready', [[1, 'go', 'do', 'r'], [2, 'cuts', 'opt', 'inr']]), stage('final-rendering', [[3, 'bar', 'see', 'tl']])],
    calls: [
      [1, 'do', '[🎬 MP4 만들기]'],
      [2, 'opt', '[화면 소재 보기]', '장면 영상을 다른 파일로 바꿀 수 있어요.'],
      [3, 'see', '묶는 중', 'AI는 쓰지 않아요. 실제로 30초 안에 끝났어요.'],
    ] },

  { layout: 'side', chip: '5 완성', step: 5, h: '한 편이 완성됐어요', lead: '바로 보고, 파일로 저장해요.',
    pics: [stage('final-video', [[1, 'video', 'see', 'in'], [2, 'save', 'do', 'l'], [3, 'folder', 'opt', 'r'], [4, 'again', 'opt', 'r'], [5, 'home', 'opt', 'l']])],
    calls: [
      [1, 'see', '완성된 영상', '자막까지 들어간 한 편이에요.'],
      [2, 'do', '[⬇ 파일로 저장]', 'MP4 파일로 내려받아요.'],
      [3, 'opt', '[📁 폴더 열기]', '파일이 있는 폴더를 열어요.'],
      [4, 'opt', '[↻ 다시 만들기]', '대사나 목소리를 고친 뒤 다시 묶어요.'],
      [5, 'opt', '[홈으로]', '로비로 돌아가요.'],
    ] },

  { layout: 'row', chip: '5 완성 · AI 꾸미기', step: 5, h: '효과가 들어간 영상', lead: '영상을 만들 때 AI가 먼저 자리를 골라요. 2분 안팎 걸려요.',
    picH: 312, arrow: false,
    pics: [card('final-promise', 250, [[1, 'line', 'see', 'b']]), paper('final-fx', [[2, ['fold', 'rows'], 'see', 'inr'], [3, 'again', 'opt', 'r']])],
    calls: [
      [1, 'see', 'AI 꾸미기를 켜 두면', '[↻ 다시 만들기] 옆에 이 한 줄이 보여요. 다시 만들면 효과가 들어가요.'],
      [2, 'see', '‘넣은 효과’를 펼치면', '어디에 무엇을 넣었는지 보여요.'],
      [3, 'opt', '[↻ 효과 다시 골라 만들기]', '마음에 안 들 때 눌러요. 대본이 그대로면 [↻ 다시 만들기]는 같은 효과를 써요.'],
    ],
    note: 'AI가 고르지 못해도 영상은 효과 없이 만들어져요.' },

  { layout: 'sounds', chip: '5 완성 · AI 꾸미기', step: 5, h: '효과음 12가지', lead: '딸깍 PD에 들어 있는 소리예요. 저작권 걱정이 없어요.', foot: '',
    items: [
      ['휙', '빠르게 지나가거나 화면이 바뀔 때'], ['휘익', '크게 움직이거나 장면이 넘어갈 때'], ['뿅', '무언가 나타나거나 가볍게 강조할 때'], ['뽁', '작게 터지거나 사라질 때'],
      ['띵', '좋은 생각이 났거나 알아챘을 때'], ['성공', '해냈을 때, 잘 됐을 때'], ['실패', '틀렸거나 망했을 때'], ['딸깍', '버튼을 누르거나 무언가 정했을 때'],
      ['쿵', '무겁게 떨어지거나 충격이 있을 때'], ['고조', '기대를 끌어올릴 때, 결과 직전'], ['반짝', '예쁘거나 새로 생긴 것을 보여 줄 때'], ['획득', '무언가 얻거나 점수가 오를 때'],
    ] },

  { layout: 'side', chip: '로비', step: 6, h: '다시 로비로', lead: '만든 편은 [지난 편 보기]에 모이고, 모니터에는 새 영상이 걸려요.',
    pics: [full('lobby-done', [[1, 'monitor', 'see', 't'], [2, 'past', 'opt', 'l'], [3, 'record', 'do', 'l']])],
    calls: [
      [1, 'see', '모니터가 바뀌었어요', '받아들인 장면 영상이 걸려요(글자 없이 찍은 것).'],
      [2, 'opt', '[지난 편 보기]', '만든 편이 모여 있어요. 다음 쪽에 있어요.'],
      [3, 'do', '[새 편 기록하기]', '다음 편도 같은 길이에요.'],
    ] },

  { layout: 'row', chip: '로비', step: 6, h: '지난 편 보기, 이어서 기록하기', lead: '하다 만 편은 로비의 진한 버튼이 기억해요.',
    picH: 272,
    pics: [full('lobby-resume', [[1, 'record', 'do', 'l'], [2, 'past', 'opt', 'l']]),
      part('past', ['dialog'], 16, [[3, 'cards', 'opt', 'tr'], [4, 'add', 'opt', 'tl']])],
    calls: [
      [1, 'do', '[이어서 기록하기]', '하던 편이 있으면 버튼이 이렇게 바뀌어요. 하던 단계에서 열려요.'],
      [2, 'opt', '[지난 편 보기]', '이 시리즈의 편이 모두 보여요.'],
      [3, 'opt', '지난 편 카드', '누르면 그 편이 열려요. 다시 열어도 저절로 시작되는 일은 없어요.'],
      [4, 'opt', '[새 편 만들기]', '하던 편을 두고 새 편을 시작해요. 먼저 물어봐요.'],
    ] },

  { layout: 'side', key: 'python', chip: '간단한 게임', h: '간단한 게임 ① 유니티 없이 시작', lead: '유니티도 OBS도 필요 없어요. 앱과 AI 하나면 돼요.',
    pics: [full('lobby-first', [[1, 'simple', 'do', 'l'], [2, 'record', 'opt', 'l']])],
    calls: [
      [1, 'do', '[유니티 없이 게임 만들기]', '로비의 둘째 버튼이에요. 별도의 세팅 없이 바로 게임을 만들어요.'],
      [2, 'opt', '[기록 시작하기]', '유니티 게임이 있을 때 쓰는 길이에요.'],
    ],
    note: '시리즈가 이미 있어도 같은 버튼으로 와요. [설정] → [간단한 게임 만들기]도 같아요.' },

  { layout: 'row', chip: '간단한 게임', h: '간단한 게임 ② 두 가지만 물어봐요', lead: '게임 이름과, 어떤 게임인지 한두 문장이요.',
    picH: 230,
    pics: [paper('wizard-name', [[1, 'input', 'do', 't'], [2, 'next', 'do', 'l']]), paper('wizard-about', [[3, 'input', 'do', 't'], [4, 'start', 'do', 'l']])],
    calls: [
      [1, 'do', '어떤 게임을 만들까요?', '게임 이름을 써요. 예: 별 모으기 점프 게임'],
      [2, 'do', '[다음 →]'],
      [3, 'do', '어떤 게임인가요?', '한두 문장이면 돼요. AI가 이걸 읽고 게임을 만들어요.'],
      [4, 'do', '[시작하기]', '폴더를 고를 일은 없어요.'],
    ] },

  { layout: 'row', chip: '간단한 게임', h: '간단한 게임 ③ 주제, 줄거리, 만들기', lead: '유니티 게임과 같은 길이에요. 주제 한 줄, 줄거리 세 줄, 그리고 [이대로 만들기].',
    picH: 230,
    pics: [paper('py-topic', [[1, 'input', 'do', 'b'], [2, 'go', 'do', 'b']]), paper('py-outline', [[3, 'list', 'see', 'tl'], [4, 'go', 'do', 'r']])],
    calls: [
      [1, 'do', '만들 기능을 한 줄로', '예: 점프해서 별 모으기'],
      [2, 'do', '[줄거리 받기]'],
      [3, 'see', '장면 셋, 한 줄씩'],
      [4, 'do', '[이대로 만들기]', '누르면 AI가 게임을 만들기 시작해요.'],
    ] },

  { layout: 'row', chip: '간단한 게임', h: '간단한 게임 ④ 장면 영상과 직접 해보기', lead: 'AI가 게임을 만들고, 앱이 저절로 찍어 와요.',
    picH: 316,
    pics: [paper('py-running', [[1, 'bar', 'see', 'tl']]), paper('py-scene', [[2, 'video', 'see', 'in'], [3, 'accept', 'do', 'r'], [4, 'play', 'opt', 'l']])],
    calls: [
      [1, 'see', 'AI가 게임을 만드는 중', '준비 확인은 AI 한 줄뿐이에요.'],
      [2, 'see', '만든 게임을 찍은 영상', '앱이 혼자 찍어요. 창은 뜨지 않아요.'],
      [3, 'do', '[이대로 쓰고 다음 장면]'],
      [4, 'opt', '[▶ 직접 해보기]', '게임이 창으로 떠요. 방향키와 스페이스로 해 봐요. Esc로 닫아요.'],
    ] },

  { layout: 'row', chip: '간단한 게임', h: '간단한 게임 ⑤ 로비 모니터에서 해보기', lead: '목소리와 완성은 유니티 게임과 같아요. 장면을 받아들이면 로비의 모니터에 게임이 걸려요.',
    picH: 272,
    pics: [full('lobby-python', [[1, 'monitor', 'see', 't'], [2, 'record', 'do', 'l']]),
      part('monitor-python', ['panel'], [150, 86, 150, 250], [[3, 'play', 'do', 'r']])],
    calls: [
      [1, 'see', '모니터에 내 게임', '받아들인 장면 영상이 걸려요.'],
      [2, 'do', '[이어서 기록하기]', '하던 편을 이어서 해요. 게임은 편마다 이어서 자라요.'],
      [3, 'do', '모니터를 누르면 [게임 해보기]', '[방 구경하기]로 방을 둘러볼 때 모니터를 눌러요. 만든 게임이 창으로 떠요.'],
    ] },

  { layout: 'row', chip: '간단한 게임', h: '간단한 게임 ⑥ 이렇게 나와요', lead: '실제로 만든 한 편(42초)의 두 장면이에요. 장면 하나에 4분 안쪽이 걸렸어요.',
    foot: '그림은 실제로 만든 영상이에요', picH: 280,
    pics: [{ image: 'real-video.jpg', size: [1876, 560] }],
    calls: [
      [1, 'see', 'AI가 만든 게임을 앱이 찍은 영상', '예: 네모 점프. 도형과 한글만으로 만들어요.'],
      [2, 'see', '대사가 자막으로', '내 대사와 AI의 대사가 그대로 들어가요.'],
      [3, 'see', '장면마다 게임이 자라요', '2장면에는 도약·착지 표시가 붙었어요.'],
    ],
    note: '이 쪽 그림만 연습 화면이 아니라 실제로 만든 영상이에요.' },

  { layout: 'help', key: 'help', chip: '도움', h: '막혔을 때', lead: '대부분 버튼 하나로 풀려요.', sticker: '30-question', foot: '',
    items: [
      ['AI가 너무 오래 걸려요', '줄거리는 [그만두기], 제작은 [■ 멈추기]. 다시 시작할 수 있어요.'],
      ['AI가 연결돼 있지 않대요', '한 줄 옆의 [설정 열기] → 🤖 AI에서 로그인된 AI를 골라요.'],
      ['줄거리가 마음에 안 들어요', '[다시 받기]. 고친 대사나 만든 장면이 있으면 먼저 물어봐요.'],
      ['장면이 마음에 안 들어요', '[다시 만들기]에 바꿀 점 한 줄. 아니면 [되돌리기].'],
      ['시작이 안 돼요', '화면에 이유가 한 줄로 나와요. 유니티나 OBS가 꺼져 있으면 그 옆의 [유니티 열기]·[OBS 열기]를 누르면 앱이 켜 줘요. 커밋 안 한 변경이 있을 때도 시작이 안 돼요.'],
      ['녹음하기 싫어요', '목소리 화면의 [녹음 대신 TTS] → [무료 PC 목소리로 바꾸기]. 결제 없이 돼요.'],
      ['하다가 앱을 껐어요', '로비의 [이어서 기록하기]. 하던 단계에서 열려요. 돌던 작업은 다시 누르면 돼요.'],
      ['장면을 더하거나 빼고 싶어요', '대본 보기의 [자세히 고치기].'],
    ] },

  { layout: 'facts', chip: '알아 둘 것', h: '꼭 알아 둘 네 가지', lead: '이것만 기억하면 돼요.', sticker: '10-thumbsup', foot: '',
    items: [
      ['AI는 내가 누를 때만 일해요', '화면을 열거나 편을 다시 여는 것만으로는 아무것도 시작되지 않아요.'],
      ['따로 결제되는 것은 TTS 하나예요', '값을 먼저 보여 주고, 한 번 더 눌러야 결제돼요. PC 목소리는 무료예요.'],
      ['유니티 게임이 바뀐 것은 장면마다 커밋으로 남아요', '[되돌리기]로 되돌릴 수 있어요. 시작 전에 내 변경은 커밋해 두세요.'],
      ['막히면 별바람에게, 아니면 책 버튼', '로비의 [설명서]는 별바람이 직접 알려 줘요. 작업 화면의 책 버튼은 지금 단계의 쪽부터 보여 줘요.'],
    ] },
];

// The cover says how much there is to read.
const pictures = pages.reduce((n, p) => n + (p.layout === 'cover' ? 0 : (p.pics || []).length), 0);
pages[0].pills = pages[0].pills.map((s) => s.replace('{pics}', pictures).replace('{pages}', pages.length));
