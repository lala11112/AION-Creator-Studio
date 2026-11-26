"""What the series looks like now: the game's status document, recent commits, and the channel style guide."""
import subprocess
from pathlib import Path

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def _git(game, *args):
    # Same isolation as gamegit: nothing the game repository configures is run by AION's read-only checks.
    try:
        done = subprocess.run(['git', '-c', 'core.hooksPath=NUL', '-c', 'core.fsmonitor=false', '-C', str(game), *args],
                              capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=10, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _read(path, limit):
    try:
        return Path(path).read_text(encoding='utf-8', errors='replace')[:limit]
    except OSError:
        return ''


def series_context(game_path, style_path, limit=6000):
    warnings = []
    game = {'path': game_path or '', 'status': '', 'recentCommits': [], 'dirty': None, 'isGit': False}
    if not game_path or not Path(game_path).is_dir():
        warnings.append('게임 프로젝트 폴더를 고급 설정에서 지정해 주세요.')
    else:
        game['status'] = _read(Path(game_path) / 'Docs' / 'PROJECT_STATUS.md', limit)
        if not game['status']:
            warnings.append('게임 프로젝트에서 Docs/PROJECT_STATUS.md를 찾지 못했어요.')
        log = _git(game_path, 'log', '--oneline', '-n', '15')
        # Read-only: never take index.lock while a production run may be committing or stashing.
        status = _git(game_path, '--no-optional-locks', 'status', '--porcelain')
        if log is None or status is None:
            warnings.append('게임 프로젝트가 git 저장소가 아니라 체크포인트를 남길 수 없어요.')
        else:
            game.update(isGit=True, recentCommits=[line for line in log.splitlines() if line.strip()],
                        dirty=bool(status.strip()))
    style = ''
    if not style_path or not Path(style_path).is_file():
        warnings.append('채널 스타일 문서를 고급 설정에서 지정해 주세요.')
    else:
        style = _read(style_path, limit)
    return {'game': game, 'style': style, 'warnings': warnings}
