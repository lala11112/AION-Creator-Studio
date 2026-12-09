"""Scene work order handed to the coding agent. AION, not the agent, owns commits, tests verdicts and recording."""

SOURCE_NAMES = {'dev': '개발 과정', 'demo': '자동 시연', 'camera': '연출 카메라', 'screen': '화면 녹화',
                'manual': '직접 시연', 'concept': 'AI 콘티'}
STATUS_LIMIT = 3000

RULES = '''규칙
- 먼저 저장소의 AGENTS.md와 Docs/PROJECT_STATUS.md를 읽는다. 유니티 프로젝트는 {where}.
- 유니티 조작(씬·오브젝트·스크립트 확인·테스트 실행)은 unityMCP 도구로 한다. 열린 에디터가 이 프로젝트인지 먼저 확인한다.
- git commit·push·reset·stash·checkout을 하지 않는다. 커밋과 되돌리기는 AION이 한다.
- OBS와 녹화를 건드리지 않는다. AION이 녹화한다.
- 바꾼 동작에 맞는 EditMode·PlayMode 테스트를 추가하거나 고치고, 끝내기 전에 unityMCP로 돌려 모두 통과시킨다.
- 끝나면 씬을 저장하고 Play 모드를 끈 상태로 둔다. 콘솔 오류가 없어야 한다.
- 게임 화면의 글자는 한국어로 쓴다.
- 시연에 설명 글자판을 새로 그리지 않는다.
- 장면의 핵심은 글자가 아니라 게임 화면에서 보여야 한다. {ui}
- 게임에 원래 있는 UI는 그대로 둔다. 나누거나 지우지 않는다.
- 지금 게임으로 이 장면을 이미 보여 줄 수 있으면 아무것도 바꾸지 않는다.
- 이 장면을 보여 줄 자동 시연 메뉴를 고른다. Play 모드 중에 실행하면 6초 안에 장면의 핵심이 보여야 한다. 없으면 `{prefix}` 아래에 새로 만든다.
- AION이 그 시연을 {seconds}초 동안 찍는다. {seconds}초 내내 움직임이 이어져야 한다. 화면을 멈춰 세우지 않는다.
- 시연 한 바퀴가 {seconds}초를 채우게 만든다. 같은 동작을 처음부터 다시 돌려서 시간을 채우지 않는다. 그래도 일찍 끝나면 멈추지 말고 처음부터 되풀이한다.
- 서서 기다리는 것으로 시간을 채우지 않는다. 시간이 남으면 장면의 핵심을 다른 방향이나 다른 상황에서 더 보여 준다.
- 바꿨다면 Docs/PROJECT_STATUS.md에 실제로 바꾸고 확인한 것을 한두 줄로 적는다.'''

# How to use Unity's own MCP server well (agent.py; the commands are those a real server of CLI 1.3.0 listed). An agent
# that skips these loses time: an unfocused Editor stalls, a compile that is not waited for answers with old code.
UNITY_MCP = '''unityMCP 쓰는 법 (유니티 공식 MCP)
- 도구는 명령 묶음마다 하나다(scene, gameobject, component, prefab, asset, material, script, test, console, editor, editor_playmode, capture …). {"command": "명령 이름", "args": {…}} 꼴로 부른다. 쓸 수 있는 명령과 인자는 각 도구의 설명에 있다.
- 맨 먼저 editor status를 본다. playMode가 stopped가 아니면 사용자가 쓰는 중이니 건드리지 말고 요약에 적는다. 이어서 editor set_auto_tick을 enabled true로 켠다. 유니티 창이 뒤에 있어도 컴파일·테스트·Play 모드가 멈추지 않는다.
- 시작할 때 console status의 cursor를 기억한다. 오류는 console get을 level error, since 그 cursor로 읽는다.
- C# 파일은 Read·Edit·Write로 고친다. 고친 뒤에는 script recompile을 부르고 script recompile_status가 completed나 up_to_date가 될 때까지 다시 본다. 다시 불러오는 동안의 연결 오류는 잠깐 뒤에 다시 시도한다. 컴파일 오류가 남아 있으면 다음으로 넘어가지 않는다.
- 씬·오브젝트·프리팹·머티리얼은 .unity·.prefab·.mat 파일을 직접 고치지 않고 scene·gameobject·component·prefab·material·asset 명령으로 바꾼다. 여러 개를 한꺼번에 만들거나 값을 읽을 때는 script_eval을 쓴다.
- 테스트는 test run을 mode editor와 mode playmode로 돌린다. 오래 걸리면 job_start로 시작하고 job_wait로 기다린다.
- 시연은 눈으로 확인한다: editor_playmode start → editor invoke_menu로 시연 메뉴 실행 → capture game_view를 max-resolution 512로 두세 번 찍어 화면이 움직이는지 본다 → editor_playmode stop. 값이 궁금하면 로그를 넣지 말고 script_eval로 읽는다.
- 명령이 오래 답이 없으면 editor status를 본다. blocked_by_dialog면 유니티에 대화상자가 떠 있는 것이다. 씬을 다시 불러올지 묻는 대화상자와 이름 없는 씬을 어디에 저장할지 묻는 창은 딸깍 PD가 몇 초 안에 스스로 닫으니 10초쯤 뒤에 한 번 더 본다. 그래도 막혀 있으면 되풀이하지 말고 요약에 적는다.
- 끝낼 때 editor save_all로 저장하고(이름 없는 새 씬이 열려 있으면 먼저 게임 씬으로 돌아간다), console status의 consoleErrors가 0이고 compilationFailed가 false인지 확인한 뒤, editor set_auto_tick을 enabled false로 되돌린다. 임시로 만든 스크립트나 그림 파일은 지운다.'''

CONTRACT = ('마지막 줄에는 JSON 한 줄만 쓴다: {"summary": "무엇을 바꿨는지 한국어로 한두 문장", "changed": true 또는 false, '
            '"demoMenu": "@PREFIX@…" 또는 null}')


NO_UI = '영상은 화면 글자 없이 찍는다.'
WITH_UI = ('영상은 게임의 UI(체력·콤보·점수 같은 HUD)가 보이는 채로 찍는다. 영상 자막이 화면 아래쪽 1/4에 들어가니 HUD는 화면 '
           '위쪽에 두고, 글자는 짧고 크게 쓴다.')


def work_order(project, scene, context, note='', failure='', seconds=8, mcp=None, title='', prefix='하이작/', folder='Game',
               kit='', show_ui=False):
    """Korean work order for one scene: what the video needs, the game as it is, the rules and the result contract.
    seconds is how long AION will film the scene's demo (EpisodeAssembler.capture_seconds). mcp is the server the
    agent was given (agent.mcp_kind): with Unity's own, how to use it follows the rules.

    The game itself: title is what it is called (the series' name; none says the first game's), prefix the menu its
    demos go under (capture.demo_prefix) and folder where the Unity project is inside the repository ('' = its top).
    kit is what the app put into the game for this series (gamekit.brief: 3D models, the creator's asset packs),
    show_ui whether the scene's clip is filmed with the game's own UI on screen."""
    topic = ((project.get('episode') or {}).get('topic') or {}).get('title') or project.get('title', '')
    game = context.get('game') or {}
    cuts = '\n'.join(f'{i}. [{SOURCE_NAMES.get(c["source"], c["source"])}] {c.get("content", "").strip()}'
                     + (f' (효과: {", ".join(c["effects"])})' if c.get('effects') else '')
                     for i, c in enumerate(scene.get('cuts') or [], 1))
    commits = '\n'.join(f'- {c}' for c in (game.get('recentCommits') or [])[:10])
    parts = [
        f'{f"«{title}»" if title else "하이작 소울라이크"} 게임에 영상 한 장면에 필요한 것을 구현한다.',
        f'이번 편: {topic}',
        f'장면: {scene.get("title", "")}\n\n대본\n{scene.get("script", "").strip()}',
        f'화면(컷)\n{cuts or "없음"}',
        f'게임의 지금 상태\n{(game.get("status") or "").strip()[:STATUS_LIMIT]}',
        f'최근 커밋\n{commits or "없음"}',
        RULES.format(seconds=seconds, prefix=prefix, where=f'{folder}/ 폴더다' if folder else '저장소의 맨 위 폴더다',
                     ui=WITH_UI if show_ui else NO_UI),
    ]
    if kit:
        parts.append(kit)
    if mcp == 'unity':
        parts.append(UNITY_MCP)
    if note:
        parts.append(f'다시 만들기 요청\n{note.strip()}')
    if failure:
        parts.append(f'지난 시도의 테스트 실패 (이걸 고친다)\n{failure.strip()[:STATUS_LIMIT]}')
    parts.append(CONTRACT.replace('@PREFIX@', prefix))
    return '\n\n'.join(parts)
