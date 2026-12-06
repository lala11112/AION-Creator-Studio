"""What a series looks like now: its own description, the channel style guide, the materials folder and, for a
series built around a game, the game's status document and recent commits.

Nothing here is required: a series without a game project or a style guide simply has less context.
"""
import subprocess
from pathlib import Path

from .series_store import game_kind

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
    """The game (only when a game folder is set) and the style guide (only when one is set), with what is wrong."""
    warnings = []
    game = {'path': game_path or '', 'status': '', 'recentCommits': [], 'dirty': None, 'isGit': False}
    if game_path and not Path(game_path).is_dir():
        warnings.append('게임 프로젝트 폴더를 찾지 못했어요. 시리즈 설정에서 위치를 확인해 주세요.')
    elif game_path:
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
    if style_path and not Path(style_path).is_file():
        warnings.append('채널 스타일 문서를 찾지 못했어요. 시리즈 설정에서 위치를 확인해 주세요.')
    elif style_path:
        style = _read(style_path, limit)
    return {'game': game, 'style': style, 'warnings': warnings}


def describe(series, materials=None, episodes=(), limit=6000):
    """Everything the series screen and the AI prompts know about one series."""
    context = series_context(series.get('gameProjectPath'), series.get('styleDocPath'), limit)
    context['series'] = {key: series.get(key) or '' for key in ('id', 'name', 'description', 'creatorName')}
    context['series']['gameKind'] = game_kind(series)
    context['series']['gameMode'] = bool(series.get('gameProjectPath')) or context['series']['gameKind'] == 'python'
    context['materials'] = materials or {'path': '', 'connected': False, 'available': False, 'total': 0}
    if context['materials'].get('error'):
        context['warnings'].append(context['materials']['error'])
    context['episodes'] = [title for title in episodes if title][:12]
    return context
