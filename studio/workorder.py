"""Scene work order handed to the coding agent. AION, not the agent, owns commits, tests verdicts and recording."""

SOURCE_NAMES = {'dev': '개발 과정', 'demo': '자동 시연', 'camera': '연출 카메라', 'screen': '화면 녹화',
                'manual': '직접 시연', 'concept': 'AI 콘티'}
STATUS_LIMIT = 3000

RULES = '''규칙
- 먼저 저장소의 AGENTS.md와 Docs/PROJECT_STATUS.md를 읽는다. 유니티 프로젝트는 Game/ 폴더다.
- 유니티 조작(씬·오브젝트·스크립트 확인·테스트 실행)은 unityMCP 도구로 한다. 열린 에디터가 이 프로젝트인지 먼저 확인한다.
- git commit·push·reset·stash·checkout을 하지 않는다. 커밋과 되돌리기는 AION이 한다.
- OBS와 녹화를 건드리지 않는다. AION이 녹화한다.
- 바꾼 동작에 맞는 EditMode·PlayMode 테스트를 추가하거나 고치고, 끝내기 전에 unityMCP로 돌려 모두 통과시킨다.
- 끝나면 씬을 저장하고 Play 모드를 끈 상태로 둔다. 콘솔 오류가 없어야 한다.
- 게임 화면의 글자는 한국어로 쓴다.
- 시연에 설명 글자판을 새로 그리지 않는다.
- 장면의 핵심은 글자가 아니라 게임 화면에서 보여야 한다. 영상은 화면 글자 없이 찍는다.
- 게임에 원래 있는 UI는 그대로 둔다. 나누거나 지우지 않는다.
- 지금 게임으로 이 장면을 이미 보여 줄 수 있으면 아무것도 바꾸지 않는다.
- 이 장면을 보여 줄 자동 시연 메뉴를 고른다. Play 모드 중에 실행하면 6초 안에 장면의 핵심이 보여야 한다. 없으면 `하이작/` 아래에 새로 만든다.
- AION이 그 시연을 {seconds}초 동안 찍는다. {seconds}초 내내 움직임이 이어져야 한다. 화면을 멈춰 세우지 않는다.
- 시연 한 바퀴가 {seconds}초를 채우게 만든다. 같은 동작을 처음부터 다시 돌려서 시간을 채우지 않는다. 그래도 일찍 끝나면 멈추지 말고 처음부터 되풀이한다.
- 서서 기다리는 것으로 시간을 채우지 않는다. 시간이 남으면 장면의 핵심을 다른 방향이나 다른 상황에서 더 보여 준다.
- 바꿨다면 Docs/PROJECT_STATUS.md에 실제로 바꾸고 확인한 것을 한두 줄로 적는다.'''

CONTRACT = ('마지막 줄에는 JSON 한 줄만 쓴다: {"summary": "무엇을 바꿨는지 한국어로 한두 문장", "changed": true 또는 false, '
            '"demoMenu": "하이작/…" 또는 null}')


def work_order(project, scene, context, note='', failure='', seconds=8):
    """Korean work order for one scene: what the video needs, the game as it is, the rules and the result contract.
    seconds is how long AION will film the scene's demo (EpisodeAssembler.capture_seconds)."""
    topic = ((project.get('episode') or {}).get('topic') or {}).get('title') or project.get('title', '')
    game = context.get('game') or {}
    cuts = '\n'.join(f'{i}. [{SOURCE_NAMES.get(c["source"], c["source"])}] {c.get("content", "").strip()}'
                     + (f' (효과: {", ".join(c["effects"])})' if c.get('effects') else '')
                     for i, c in enumerate(scene.get('cuts') or [], 1))
    commits = '\n'.join(f'- {c}' for c in (game.get('recentCommits') or [])[:10])
    parts = [
        '하이작 소울라이크 게임에 영상 한 장면에 필요한 것을 구현한다.',
        f'이번 편: {topic}',
        f'장면: {scene.get("title", "")}\n\n대본\n{scene.get("script", "").strip()}',
        f'화면(컷)\n{cuts or "없음"}',
        f'게임의 지금 상태\n{(game.get("status") or "").strip()[:STATUS_LIMIT]}',
        f'최근 커밋\n{commits or "없음"}',
        RULES.format(seconds=seconds),
    ]
    if note:
        parts.append(f'다시 만들기 요청\n{note.strip()}')
    if failure:
        parts.append(f'지난 시도의 테스트 실패 (이걸 고친다)\n{failure.strip()[:STATUS_LIMIT]}')
    parts.append(CONTRACT)
    return '\n\n'.join(parts)
