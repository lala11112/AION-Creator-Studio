// The lobby as markup: the title, 별바람's studio with the things that can be pressed, the guide and "이렇게 기록돼요".
// lobbyScene.ts fills it in and makes it move. Ids start with "lb-"; everything is placed in the pixels of a 1440 x 900 board.
export const LOBBY_HTML = `
<main class="stage a" data-scene="title" data-view="menu" data-time="day" data-rest="off">
  <section class="scene title" aria-label="타이틀 화면">
    <div class="dots" aria-hidden="true"></div>
    <i class="blob" style="left:-150px;top:500px;width:430px;height:430px;background:var(--pink)" aria-hidden="true"></i>
    <i class="blob" style="left:-180px;top:-200px;width:460px;height:460px;background:var(--sky);animation-delay:-4s" aria-hidden="true"></i>
    <div class="hero-art"><video data-loop muted loop playsinline poster="/stage/img/hero.jpg" src="/stage/video/hero.mp4" aria-label="옛날 TV 위에 앉아 영상을 만드는 별바람"></video></div>
    <div class="deco" style="--d:-16" aria-hidden="true">
      <i class="spark" style="left:548px;top:262px"></i>
      <i class="doodle tri" style="left:560px;top:84px;animation-delay:1.2s"></i>
      <i class="spark" style="left:1322px;top:118px;animation-delay:.4s;background:#fff"></i>
    </div>
    <div class="deco" style="--d:24" aria-hidden="true">
      <i class="spark" style="left:38px;top:86px;animation-delay:.9s;background:var(--pink)"></i>
      <i class="doodle ring" style="left:520px;top:640px"></i>
      <i class="doodle plus" style="left:40px;top:716px;animation-delay:.7s"></i>
    </div>
    <div class="title-copy">
      <div class="big-logo" role="img" aria-label="딸깍 PD"><span>딸</span><span>깍</span><span>P</span><span>D</span><i class="shine"></i></div>
      <div><span class="chip">포트폴리오 준비하는 인디게임 개발자를 위해</span></div>
      <h1><span class="hl">클릭 한번으로</span><br>당신의 모든 과정을<br>영상으로 기록하세요!</h1>
      <p>게임 만드는 데만 집중하세요. 촬영과 편집은 딸깍 PD가 맡아서, 개발 과정을 포트폴리오 영상으로 남겨 줘요.</p>
      <button class="start" id="lb-start"><svg class="ic solid" aria-hidden="true"><use href="#i-play"/></svg>화면을 눌러 시작</button>
      <div class="host"><i aria-hidden="true"></i><span>촬영과 편집은 <b>별바람</b>이 맡을게요!</span></div>
      <p class="t-alert" id="lb-titleAlert" role="alert" hidden></p>
    </div>
    <div class="band" aria-hidden="true"><div class="band-track"></div></div>
    <span class="ver" id="lb-ver"></span>
  </section>
  <section class="scene select" aria-label="시리즈 고르기" data-view="list">
    <div class="dots" aria-hidden="true"></div>
    <i class="blob" style="left:-170px;top:480px;width:430px;height:430px;background:var(--sky)" aria-hidden="true"></i>
    <i class="blob" style="left:1150px;top:-220px;width:460px;height:460px;background:var(--pink);animation-delay:-4s" aria-hidden="true"></i>
    <div class="sel-head">
      <span class="chip"><svg class="ic" aria-hidden="true"><use href="#i-film"/></svg>시리즈 고르기</span>
      <h1 id="lb-selTitle">어느 <span class="hl">시리즈</span>를<br>이어서 기록할까요?</h1>
    </div>
    <div class="star sel-star" id="lb-selStar" data-pose="hello">
      <i class="star-shadow" aria-hidden="true"></i>
      <div class="star-move">
        <div class="star-body" role="img" aria-label="별바람"></div>
        <div class="bubble quiet" id="lb-selSay" role="status"><b class="who"><svg class="ic" aria-hidden="true"><use href="#i-star"/></svg>별바람</b><span id="lb-selSayText"></span></div>
      </div>
    </div>
    <div class="sel-files" id="lb-selFiles" role="group" aria-label="시리즈 목록"></div>
    <div class="sel-new" id="lb-selNew" role="group" aria-label="새 시리즈 만들기">
      <div class="sel-cats" id="lb-selCats" role="tablist" aria-label="분야">
        <button class="cat on" role="tab" data-cat="game" aria-selected="true" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-pad"/></svg>게임 개발</button>
        <button class="cat" role="tab" data-cat="web" aria-selected="false" tabindex="-1" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-code"/></svg>웹·앱 개발<em>준비 중</em></button>
        <button class="cat" role="tab" data-cat="art" aria-selected="false" tabindex="-1" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-pencil"/></svg>그림·디자인<em>준비 중</em></button>
        <button class="cat" role="tab" data-cat="model" aria-selected="false" tabindex="-1" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-cube"/></svg>3D 모델링<em>준비 중</em></button>
        <button class="cat" role="tab" data-cat="music" aria-selected="false" tabindex="-1" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-music"/></svg>음악·사운드<em>준비 중</em></button>
      </div>
      <div class="sel-pane" data-pane="game" role="tabpanel" aria-label="게임 개발">
        <button class="file opt" data-new="connect" style="--i:0" data-hover="pop1" data-sfx="click">
          <span class="file-no sun"><svg class="ic" aria-hidden="true"><use href="#i-plug"/></svg></span>
          <span class="file-main"><span class="file-name"><b id="lb-connectName">내 유니티 게임 연결하기</b></span><span class="file-line" id="lb-connectLine">게임 폴더만 고르면 개발 과정을 알아서 찍어요</span></span>
          <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
        </button>
        <button class="file opt" data-new="simple" style="--i:1" data-hover="pop1" data-sfx="click" aria-label="유니티 없이 간단한 게임 만들기. 별도의 세팅없이 바로 게임을 만들어봐요!">
          <span class="file-no sun"><svg class="ic" aria-hidden="true"><use href="#i-pad"/></svg></span>
          <span class="file-main"><span class="file-name"><b>유니티 없이 간단한 게임 만들기</b></span><span class="file-line">별도의 세팅없이 바로 게임을 만들어봐요!</span></span>
          <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
        </button>
        <button class="file opt" data-new="plain" style="--i:2" data-hover="pop1" data-sfx="click" aria-label="게임 없이 영상만 기록하기. 이야기와 자료만으로 편을 만들어요">
          <span class="file-no sun"><svg class="ic" aria-hidden="true"><use href="#i-film"/></svg></span>
          <span class="file-main"><span class="file-name"><b>게임 없이 영상만 기록하기</b></span><span class="file-line">이야기와 자료만으로 편을 만들어요</span></span>
          <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
        </button>
      </div>
      <div class="sel-pane" data-pane="soon" role="tabpanel" id="lb-soonPane" hidden>
        <div class="soon-card" id="lb-soon">
          <span class="file-no" id="lb-soonIcon"></span>
          <span class="file-main"><span class="file-name"><b id="lb-soonName"></b><em class="file-kind">준비 중</em></span><span class="file-line" id="lb-soonLine"></span>
            <span class="file-meta">이 분야에 맞춘 기록은 아직 만드는 중이에요.</span></span>
        </div>
        <button class="file opt" data-new="plain" style="--i:1" data-hover="pop1" data-sfx="click" aria-label="지금은 영상만 기록하기로 시작하기. 이야기와 자료만으로 편을 만들어요">
          <span class="file-no sun"><svg class="ic" aria-hidden="true"><use href="#i-film"/></svg></span>
          <span class="file-main"><span class="file-name"><b>지금은 영상만 기록하기로 시작하기</b></span><span class="file-line">이야기와 자료만으로 편을 만들어요</span></span>
          <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
        </button>
      </div>
      <button class="pill-btn sel-back" id="lb-selBack" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-arrow"/></svg>시리즈 목록으로</button>
    </div>
    <div class="sel-unity" id="lb-selUnity" role="group" aria-label="유니티 프로젝트 만들기">
      <form class="uni" id="lb-uniForm" autocomplete="off" novalidate>
        <label class="uni-row"><span class="uni-key"><b>1</b>프로젝트 이름</span>
          <input id="lb-uniName" maxlength="60" spellcheck="false" placeholder="예: MoonJump" aria-describedby="lb-uniPath"></label>
        <div class="uni-row"><span class="uni-key"><b>2</b>기본 프로젝트</span><div class="uni-opts" id="lb-uniTemplates" role="radiogroup" aria-label="기본 프로젝트"></div></div>
        <div class="uni-row"><span class="uni-key"><b>3</b>유니티 버전</span><div class="uni-opts" id="lb-uniVersions" role="radiogroup" aria-label="유니티 버전"></div></div>
        <div class="uni-row"><span class="uni-key"><b>4</b>만들 위치</span>
          <div class="uni-where"><input id="lb-uniFolder" spellcheck="false" aria-label="프로젝트를 만들 위치" placeholder="예: D:\\게임">
            <button type="button" class="pill-btn" id="lb-uniPick" data-hover="pop1" hidden><svg class="ic" aria-hidden="true"><use href="#i-folder"/></svg>폴더 고르기</button></div></div>
        <p class="uni-path" id="lb-uniPath" role="status"></p>
        <div class="uni-foot">
          <div class="uni-prog" id="lb-uniProg" hidden><i aria-hidden="true"><u id="lb-uniBar"></u></i><span id="lb-uniProgText" role="status"></span></div>
          <button type="button" class="pill-btn" id="lb-uniStop" data-hover="pop1" hidden>멈추기</button>
          <button class="btn primary uni-make" id="lb-uniMake" data-hover="pop1" disabled><svg class="ic" aria-hidden="true"><use href="#i-clap"/></svg>프로젝트 만들고 시작하기</button>
        </div>
      </form>
      <div class="uni-links">
        <button class="pill-btn sel-back" id="lb-uniBack" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-arrow"/></svg>다른 종류 고르기</button>
        <button class="pill-btn" id="lb-uniExisting" data-hover="pop1" data-sfx="click"><svg class="ic" aria-hidden="true"><use href="#i-folder"/></svg>이미 만든 게임이 있어요 · 폴더 고르기</button>
      </div>
    </div>
    <p class="t-alert sel-alert" id="lb-selAlert" role="alert" hidden></p>
    <footer class="tipbar">
      <span class="badge">TIP</span>
      <span id="lb-selTip">위아래 화살표로 고르고 Enter로 들어가요. Esc를 누르면 타이틀로 돌아가요.</span>
      <span class="ver">딸깍 PD</span>
    </footer>
  </section>
  <section class="scene lobby" aria-label="로비">
    <div class="backfill" aria-hidden="true"></div>
    <div class="room">
      <div class="room-art">
        <video class="room-live" data-loop muted loop playsinline src="/stage/video/room-live.mp4" aria-hidden="true"></video>
        <i class="glint" aria-hidden="true"></i>
        <i class="print p1" id="lb-print1" style="background-image:url(/stage/img/pose-celebrate.webp)" aria-hidden="true"></i>
        <img class="projector" src="/stage/img/prop-projector.webp" alt="" aria-hidden="true">
        <div class="speaker" id="lb-speaker" aria-hidden="true">
          <i class="wave"></i><i class="wave w2"></i>
          <img src="/stage/img/prop-speaker.webp" alt="">
          <b class="note">♪</b><b class="note n2">♫</b><b class="note n3">♪</b>
        </div>
        <i class="rays" aria-hidden="true"></i>
        <i class="night" aria-hidden="true"></i>
        <span class="sky" aria-hidden="true"><i class="moon"></i><i class="twinkle" style="left:66px;top:58px"></i><i class="twinkle" style="left:170px;top:36px;animation-delay:.8s"></i><i class="twinkle" style="left:92px;top:176px;animation-delay:1.4s"></i></span>
        <i class="lit screen" style="--x:760;--y:344;--w:399;--h:167" aria-hidden="true"></i>
        <i class="lit ringlit" style="--x:524;--y:335;--w:148;--h:148" aria-hidden="true"></i>
        <i class="lit lamplit" style="--x:1198;--y:398;--w:112;--h:64" aria-hidden="true"></i>
        <div class="pscreen" id="lb-pscreen" aria-hidden="true">
          <i class="ps-case"></i>
          <div class="ps-cloth"><img id="lb-slideA" class="on" src="/stage/img/kv.jpg" alt=""><img id="lb-slideB" src="/stage/img/make.jpg" alt=""><i class="ps-flick"></i></div>
          <i class="ps-bar"></i>
        </div>
        <i class="beam" aria-hidden="true"></i>
        <div class="game" id="lb-game" aria-hidden="true">
          <i class="coin-off" style="left:226px;top:74px"></i><i class="coin-off" style="left:253px;top:74px"></i><i class="coin-off" style="left:280px;top:74px"></i>
          <i class="hero"></i>
          <b class="hud">COIN 0/3</b>
          <b class="clear">CLEAR!</b>
        </div>
        <video class="mon-clip" id="lb-clip" muted loop playsinline preload="auto" aria-hidden="true" hidden></video>
        <i class="mon-note" id="lb-monNote" hidden></i>
        <i class="glow wash" aria-hidden="true"></i><i class="glow ring" aria-hidden="true"></i>
        <i class="glow lamp" aria-hidden="true"></i><i class="glow shade2" aria-hidden="true"></i>
        <span class="bulbs" aria-hidden="true">
          <i class="bulb" style="left:398px;top:28px"></i><i class="bulb" style="left:538px;top:44px"></i><i class="bulb" style="left:642px;top:24px"></i>
          <i class="bulb" style="left:740px;top:44px"></i><i class="bulb" style="left:970px;top:32px"></i>
          <i class="bulb" style="left:1150px;top:40px"></i><i class="bulb" style="left:1290px;top:20px"></i><i class="bulb" style="left:1486px;top:52px"></i>
        </span>
        <i class="party" aria-hidden="true"></i>
        <div class="star rest-star" id="lb-restStar" data-pose="rest" aria-hidden="true">
          <div class="star-move"><div class="star-body"></div></div>
          <div class="bubble rest-say quiet" id="lb-restSay"></div>
        </div>
        <button class="hot plain below" data-hot="window" style="--x:182;--y:82;--w:332;--h:346" aria-label="창문: 밤으로 바꾸기"><span class="hot-tag">밤으로 바꾸기</span></button>
        <button class="hot" data-hot="camera" style="--x:36;--y:366;--w:192;--h:160" aria-label="카메라로 찍기"><span class="hot-tag">카메라로 찍기</span></button>
        <button class="hot" data-hot="chair" style="--x:222;--y:504;--w:206;--h:290" aria-label="의자: 쉬어 가기"><span class="hot-tag">쉬어 가기</span></button>
        <button class="hot" data-hot="clapper" style="--x:428;--y:558;--w:128;--h:188" aria-label="슬레이트 치기"><span class="hot-tag">슬레이트 치기</span></button>
        <button class="hot plain round" data-hot="ringlight" style="--x:522;--y:333;--w:152;--h:152" aria-label="링 조명 켜고 끄기"><span class="hot-tag">링 조명 켜기</span></button>
        <button class="hot plain below" data-hot="poster1" style="--x:600;--y:96;--w:160;--h:218" aria-label="포스터 바꾸기"><span class="hot-tag">포스터 바꾸기</span></button>
        <button class="hot plain below" data-hot="screen" style="--x:764;--y:124;--w:196;--h:190" aria-label="스크린: 다음 장면 비추기"><span class="hot-tag">다음 장면 비추기</span></button>
        <button class="hot plain below" data-hot="monitor" style="--x:742;--y:328;--w:432;--h:202" aria-label="모니터: 게임 속으로 들어가기"><span class="hot-tag">게임 속으로 들어가기</span></button>
        <button class="hot plain" data-hot="lamp" style="--x:1194;--y:396;--w:146;--h:186" aria-label="스탠드 켜고 끄기"><span class="hot-tag">스탠드 켜기</span></button>
        <button class="hot" data-hot="chair" style="--x:1304;--y:532;--w:142;--h:274" aria-label="의자: 쉬어 가기"><span class="hot-tag">쉬어 가기</span></button>
        <button class="hot plain" data-hot="speaker" style="--x:1166;--y:738;--w:136;--h:158" aria-label="스피커: 브금 바꾸기"><span class="hot-tag">브금 바꾸기</span></button>
        <button class="hot plain round below" data-hot="bulbs" style="--x:516;--y:22;--w:44;--h:44" aria-label="전구: 파티 조명"><span class="hot-tag">파티 조명!</span></button>
        <button class="hot plain round below" data-hot="bulbs" style="--x:718;--y:22;--w:44;--h:44" aria-label="전구: 파티 조명"><span class="hot-tag">파티 조명!</span></button>
        <button class="hot plain round below" data-hot="bulbs" style="--x:948;--y:10;--w:44;--h:44" aria-label="전구: 파티 조명"><span class="hot-tag">파티 조명!</span></button>
        <button class="hot plain round below" data-hot="bulbs" style="--x:1128;--y:18;--w:44;--h:44" aria-label="전구: 파티 조명"><span class="hot-tag">파티 조명!</span></button>
        <button class="hot below" data-hot="robot" style="--x:980;--y:46;--w:96;--h:110" aria-label="로봇 인형"><span class="hot-tag">로봇</span></button>
        <button class="hot below" data-hot="cat" style="--x:1078;--y:66;--w:78;--h:90" aria-label="고양이 인형"><span class="hot-tag">고양이</span></button>
        <button class="hot below" data-hot="dino" style="--x:1160;--y:74;--w:132;--h:82" aria-label="공룡 인형"><span class="hot-tag">공룡</span></button>
        <button class="hot below" data-hot="trophy" style="--x:1288;--y:40;--w:138;--h:114" aria-label="트로피"><span class="hot-tag">트로피</span></button>
      </div>
    </div>
    <div class="shade" aria-hidden="true"></div>
    <div class="viewfinder" aria-hidden="true"><b>REC</b><span id="lb-recTime">00:00:00</span><em>별바람이 찍는 중이에요</em></div>
    <button class="rest-veil" id="lb-restVeil" aria-label="휴식 끝내기" tabindex="-1"></button>
    <div class="rest-card" id="lb-restCard">
      <i class="breath" aria-hidden="true"><svg class="ic" aria-hidden="true"><use href="#i-cup"/></svg></i>
      <div><b>휴식 모드</b><span>별바람이랑 잠깐 쉬어 가요 · <span id="lb-restTime">00:00</span></span></div>
      <button class="pill-btn" id="lb-restEnd" data-hover="pop1">다 쉬었어요</button>
    </div>

    <div class="l-plate" id="lb-plate">
      <h1><span class="hl">클릭 한번으로</span><br>당신의 모든 과정을<br>영상으로 기록하세요!</h1>
      <button class="how-again" id="lb-howBtn" data-hover="pop1"><svg class="ic solid" aria-hidden="true"><use href="#i-play"/></svg>이렇게 기록돼요 <small>다시 보기</small></button>
    </div>

    <div class="l-note" id="lb-note" role="alert" hidden><span id="lb-noteText"></span><button class="pill-btn" id="lb-noteBtn" data-hover="pop1" data-sfx="click" hidden></button></div>

    <div class="star" id="lb-star" data-pose="hello">
      <i class="star-shadow" aria-hidden="true"></i>
      <div class="star-move">
        <div class="star-body" role="img" aria-label="별바람"></div>
        <i class="z" aria-hidden="true">Z</i><i class="z" aria-hidden="true">z</i><i class="z" aria-hidden="true">z</i>
        <div class="bubble quiet" id="lb-say" role="status"><b class="who"><svg class="ic" aria-hidden="true"><use href="#i-star"/></svg>별바람</b><span id="lb-sayText"></span></div>
        <button class="star-hit" id="lb-poke" aria-label="별바람 쓰다듬기. 마우스로 집어서 옮길 수도 있어요"></button>
      </div>
    </div>

    <nav class="menu" id="lb-menu" aria-label="메인 메뉴">
      <div class="menu-top">
        <span class="chip">무엇을 할까요?</span>
        <button class="pill-btn" id="lb-settings" data-hover="pop1" data-sfx="click"><svg class="ic" aria-hidden="true"><use href="#i-sliders"/></svg>설정</button>
      </div>
      <button class="m primary" data-act="record" style="animation-delay:calc(var(--in) + .45s)" data-hover="pop1" data-sfx="success">
        <span class="m-ico"><svg class="ic" aria-hidden="true"><use href="#i-clap"/></svg></span>
        <span class="m-txt"><b id="lb-primTitle">기록 시작하기</b><small id="lb-primSub">내 게임을 연결하고 첫 편을 만들어요</small></span>
        <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
      </button>
      <button class="m" data-act="simple" style="animation-delay:calc(var(--in) + .53s)" data-hover="pop1" data-sfx="click">
        <span class="m-ico"><svg class="ic" aria-hidden="true"><use href="#i-pad"/></svg></span>
        <span class="m-txt"><b>유니티 없이 게임 만들기</b><small>별도의 세팅없이 바로 게임을 만들어봐요!</small></span>
        <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
      </button>
      <button class="m" data-act="past" style="animation-delay:calc(var(--in) + .61s)" data-hover="pop1" data-sfx="click">
        <span class="m-ico"><svg class="ic" aria-hidden="true"><use href="#i-film"/></svg></span>
        <span class="m-txt"><b>지난 편 보기</b><small>그동안 기록한 영상을 모아 봐요</small></span>
        <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
      </button>
      <button class="m" data-act="manual" style="animation-delay:calc(var(--in) + .69s)" data-hover="pop1" data-sfx="click">
        <span class="m-ico"><svg class="ic" aria-hidden="true"><use href="#i-book"/></svg></span>
        <span class="m-txt"><b>설명서</b><small>별바람이 하나씩 직접 알려 줘요</small></span>
        <svg class="ic go" aria-hidden="true"><use href="#i-arrow"/></svg>
      </button>
    </nav>

    <div class="roombar">
      <button class="pill-btn" id="lb-roomBtn" aria-pressed="false" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-eye"/></svg><span>방 구경하기</span></button>
      <span class="tally" id="lb-tally">방 안 장난 <span><b>0</b>/<span id="lb-tallyAll">15</span></span><i aria-hidden="true"></i></span>
    </div>
    <div class="games" id="lb-games" role="dialog" aria-label="내 게임" hidden>
      <header><b>모니터 속 내 게임</b><button class="x" id="lb-gamesClose" aria-label="닫기" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-x"/></svg></button></header>
      <div class="games-list" id="lb-gamesList"></div>
      <p id="lb-gamesSay"></p>
    </div>

    <footer class="tipbar">
      <span class="badge">TIP</span>
      <span id="lb-tip">한 편씩 쌓인 영상이 그대로 개발 포트폴리오가 돼요.</span>
      <span class="ver">딸깍 PD</span>
    </footer>
  </section>
  <section class="scene manual" aria-label="설명서">
    <div class="mn-bg" aria-hidden="true"></div>
    <div class="mn-veil" aria-hidden="true"></div>

    <nav class="mn-steps" id="lb-mnSteps" aria-label="설명서 차례">
      <button class="book" id="lb-mnBook" data-hover="pop1" data-sfx="click"><svg class="ic" aria-hidden="true"><use href="#i-book"/></svg>글로 읽기</button>
      <button class="close" id="lb-mnClose" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-home"/></svg>로비로</button>
    </nav>

    <div class="mn-shot" id="lb-mnShot">
      <div class="mn-bar" aria-hidden="true"><i></i><i></i><i></i><b>딸깍 PD</b><span id="lb-mnWhere">실제 앱 화면</span></div>
      <div class="mn-view" id="lb-mnView" aria-hidden="true">
        <div class="mn-pan" id="lb-mnPan"><img class="mn-img on" id="lb-mnImgA" alt=""><img class="mn-img" id="lb-mnImgB" alt=""></div>
        <i class="mn-dim" id="lb-mnDim"></i>
        <i class="mn-ring" id="lb-mnRing"></i>
      </div>
    </div>

    <i class="mn-podium" aria-hidden="true"></i>
    <div class="mn-actor" id="lb-mnActor">
      <div class="star" id="lb-guide" data-pose="hello">
        <i class="star-shadow" aria-hidden="true"></i>
        <div class="star-move"><div class="star-body" role="img" aria-label="설명하는 별바람"></div></div>
      </div>
      <button class="mn-talk" id="lb-mnTalk" aria-label="별바람의 말, 눌러서 계속">
        <b class="mn-name"><svg class="ic" aria-hidden="true"><use href="#i-star"/></svg>별바람</b>
        <span class="mn-text" id="lb-mnText" aria-hidden="true"></span>
        <span class="mn-more" aria-hidden="true">눌러서 계속<svg class="ic" aria-hidden="true"><use href="#i-arrow"/></svg></span>
      </button>
    </div>
    <span class="sr" id="lb-mnSay" aria-live="polite"></span>

    <div class="mn-ctrl">
      <button class="btn back" id="lb-mnBack" data-hover="pop1"><svg class="ic" aria-hidden="true"><use href="#i-arrow"/></svg>이전</button>
      <div class="mn-prog"><span id="lb-mnCount">1 / 20</span><i><u id="lb-mnBar"></u></i></div>
      <button class="btn primary next" id="lb-mnNext" data-hover="pop1"><span>다음</span><svg class="ic arrow" aria-hidden="true"><use href="#i-arrow"/></svg></button>
    </div>
  </section>

  <header class="top">
    <button class="logo not-title" id="lb-home" data-hover="pop1" title="타이틀 화면으로" aria-label="딸깍 PD, 타이틀 화면으로">딸깍 PD</button>
    <span class="tagline lobby-only" id="lb-tagline">인디게임 개발 과정을 포트폴리오 영상으로</span>
    <span class="tagline manual-only">별바람이 알려 주는 딸깍 PD 사용법</span>
    <span class="tagline select-only">기록을 이어 갈 시리즈를 골라요</span>
    <button class="series-chip lobby-only" id="lb-series" data-hover="pop1" title="시리즈 바꾸기" hidden><svg class="ic" aria-hidden="true"><use href="#i-pad"/></svg><span id="lb-seriesName"></span></button>
    <span class="grow"></span>
    <span class="now-playing not-title" id="lb-nowPlaying" aria-live="polite"><svg class="ic" aria-hidden="true"><use href="#i-music"/></svg><span id="lb-trackName">딸깍 테마</span></span>
    <button class="icon-btn sound" data-sound aria-pressed="false" aria-label="배경 음악 켜고 끄기">
      <svg class="ic off" aria-hidden="true"><use href="#i-mute"/></svg><span class="bars" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
    </button>
  </header>
  <div class="sound-hint" aria-hidden="true">아무 곳이나 누르면 음악이 나와요</div>
  <div class="intro" id="lb-intro" role="dialog" aria-label="이렇게 기록돼요" hidden>
    <i class="in-film top" aria-hidden="true"></i><i class="in-film bottom" aria-hidden="true"></i>
    <div class="in-head"><span class="chip">작업실을 준비하는 동안 잠깐!</span><h2>이렇게 기록돼요</h2></div>
    <div class="in-screen" id="lb-inScreen"><i class="in-rec" aria-hidden="true">REC</i></div>
    <ol class="in-steps" id="lb-inSteps"></ol>
    <div class="star in-star" id="lb-inStar" data-pose="laptop" aria-hidden="true"><div class="star-move"><div class="star-body"></div></div></div>
    <div class="in-cap" aria-live="polite"><b id="lb-inNum">1</b><span id="lb-inCap">평소처럼 게임을 만들면</span></div>
    <div class="in-foot">
      <span class="in-load"><i aria-hidden="true"></i>작업실 준비 중 <b id="lb-inPct">0%</b></span>
      <span class="in-bar" id="lb-inBar" aria-hidden="true"></span>
      <button class="in-skip" id="lb-inSkip">화면을 누르면 건너뛰어요<svg class="ic" aria-hidden="true"><use href="#i-arrow"/></svg></button>
    </div>
  </div>

  </main>
`;
