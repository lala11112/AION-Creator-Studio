"""Local git for the game project: checkpoints, scene commits, revert commits and stashed failed attempts.

Never pushes and never resets: undoing a scene is a new revert commit, a failed attempt is kept in git stash.
"""
import hashlib
import subprocess
from pathlib import Path

from .store import Invalid

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# The game agent can write anywhere in the repository, .git included. AION's own git must never run what it
# planted there: no hooks (NUL holds none and nothing can be written under it), no fsmonitor, no signing program.
SAFE = ('-c', 'core.hooksPath=NUL', '-c', 'core.fsmonitor=false', '-c', 'commit.gpgsign=false', '-c', 'tag.gpgsign=false')


def _git(repo, *args, check=True):
    try:
        done = subprocess.run(['git', *SAFE, '-C', str(repo), *args], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=120, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Invalid('git을 실행하지 못했어요. git이 설치돼 있는지 확인해 주세요.') from exc
    if check and done.returncode != 0:
        raise Invalid('git 작업에 실패했어요: ' + (done.stderr or done.stdout).strip()[:300])
    return done


def is_repository(repo):
    """Whether git keeps this folder (as a repository's top or somewhere inside one)."""
    return _git(repo, 'rev-parse', '--is-inside-work-tree', check=False).returncode == 0


def head(repo):
    return _git(repo, 'rev-parse', 'HEAD').stdout.strip()


def is_clean(repo):
    """No tracked changes and no untracked files (ignored files such as AionCapture/ do not count)."""
    # --no-optional-locks: a read-only check must not take index.lock and make a commit or stash fail.
    return not _git(repo, '--no-optional-locks', 'status', '--porcelain').stdout.strip()


def commit_all(repo, message):
    """Commit everything in the working tree; None when nothing changed."""
    _git(repo, 'add', '-A')
    if _git(repo, 'diff', '--cached', '--quiet', check=False).returncode == 0:
        return None
    _git(repo, 'commit', '-q', '--no-verify', '-m', message)
    return head(repo)


def config_fingerprint(repo):
    """What git would run on its own: .git/config (filters, fsmonitor, signing...) and the hooks folder.

    Taken before the agent runs and compared before AION commits, so a change the agent made there is never
    committed over silently. None when the repository has no plain .git folder (a worktree or submodule)."""
    git_dir = Path(repo) / '.git'
    if not git_dir.is_dir():
        return None
    digest = hashlib.sha256()
    config = git_dir / 'config'
    digest.update(config.read_bytes() if config.is_file() else b'')
    hooks = git_dir / 'hooks'
    for path in sorted(hooks.glob('*')) if hooks.is_dir() else []:
        if path.is_file() and not path.name.endswith('.sample'):
            digest.update(path.name.encode('utf-8') + b'\0' + path.read_bytes())
    return digest.hexdigest()


def revert(repo, sha):
    """Undo one commit with a new revert commit; a conflict is aborted so the tree stays as it was."""
    if _git(repo, 'revert', '--no-edit', sha, check=False).returncode != 0:
        _git(repo, 'revert', '--abort', check=False)
        raise Invalid('되돌리기가 뒤 장면의 변경과 겹쳐요. 뒤 장면부터 되돌려 주세요.')
    return head(repo)


def stash_attempt(repo, message):
    """Keep a failed attempt (tracked and untracked changes) in git stash and return to the last commit."""
    if is_clean(repo):
        return None
    _git(repo, 'stash', 'push', '-u', '-m', message)
    return _git(repo, 'stash', 'list', '-1', '--format=%gd').stdout.strip()
