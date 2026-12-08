"""What 딸깍 PD adds to a Unity project it made, so that the project can go through the whole flow from its first
episode: the AI fixes the game, the tests run, the scene is filmed, and each step is a commit that can be undone.

  packages  Unity Recorder, which films the game view (unity_drive.py). It ships inside the Editor, so nothing is
            downloaded. Unity's Pipeline package is the CLI's own doing (unity_cli.ensure_pipeline).
  code      Assets/Scripts with an assembly of its own (Game): tests can only reference code that has one.
  tests     one EditMode and one PlayMode test that pass. AION counts a run without tests as a failure (build.py).
  notes     AGENTS.md and Docs/PROJECT_STATUS.md, which the work order tells the agent to read and to keep.
  git       a repository with a first commit, marked as kept by the app (see `managed`).

Only what is not there yet is written, and nothing outside the project. A step that fails leaves the project as it
is: the screen that needs the missing part says so when it is reached.

A repository the app keeps (git config aion.managed) is one its user never runs git in. There, what is not committed
when a scene's work starts - Unity's own files after the first open, what the user changed by hand in the Editor - is
committed first, so the checkpoint is the game as the user left it. In any other repository the user is asked to
commit, as before (build.py).
"""
import json
import subprocess
from pathlib import Path

from .gamegit import SAFE, commit_all
from .store import Invalid

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
RECORDER = 'com.unity.recorder'
MARK = 'ttalkkak-pd.json'
DEMO_PREFIX = '딸깍/'
FIRST_COMMIT = '딸깍 PD: 새 유니티 프로젝트'
KEPT_COMMIT = '딸깍 PD: 직접 바꾼 내용 저장'
# For a PC whose git was never told who its user is (a beginner's, installed a minute ago): there every commit, revert
# and stash would fail. Written to this repository alone, and only when git knows no name.
IDENTITY = (('user.name', '딸깍 PD'), ('user.email', 'ttalkkak-pd@localhost'))

GITIGNORE = '''# Unity가 스스로 다시 만드는 것들 (딸깍 PD가 넣었어요)
/[Ll]ibrary/
/[Tt]emp/
/[Oo]bj/
/[Bb]uild/
/[Bb]uilds/
/[Ll]ogs/
/[Uu]ser[Ss]ettings/
/[Mm]emoryCaptures/
/[Rr]ecordings/
/AionCapture/
.vs/
.vscode/
.idea/
.gradle/
*.csproj
*.sln
*.slnx
*.suo
*.user
*.userprefs
*.pidb
*.pdb
*.mdb
*.opendb
*.VC.db
*.apk
*.aab
*.unitypackage
sysinfo.txt
crashlytics-build.properties
'''

# Assembly names of packages a game's code most often uses, added only when the project has the package.
GAME_REFERENCES = (('com.unity.inputsystem', 'Unity.InputSystem'), ('com.unity.ugui', 'UnityEngine.UI'),
                   ('com.unity.ugui', 'Unity.TextMeshPro'), ('com.unity.cinemachine', 'Unity.Cinemachine'))

GAME_INFO = '''/// <summary>딸깍 PD가 프로젝트를 만들 때 넣은 파일이에요. 게임 코드는 이 폴더(Assets/Scripts)에 둬요.</summary>
public static class GameInfo
{{
    public const string Title = {title};
}}
'''

EDIT_TEST = '''using NUnit.Framework;

public class EditModeSmokeTests
{
    [Test]
    public void GameCodeIsReachableFromTests()
    {
        Assert.IsFalse(string.IsNullOrEmpty(GameInfo.Title));
    }
}
'''

PLAY_TEST = '''using System.Collections;
using NUnit.Framework;
using UnityEngine;
using UnityEngine.TestTools;

public class PlayModeSmokeTests
{
    [UnityTest]
    public IEnumerator PlayModeRunsAFrame()
    {
        int before = Time.frameCount;
        yield return null;
        Assert.Greater(Time.frameCount, before);
    }
}
'''

AGENTS = '''# {name} — AI와 함께 일하는 법

딸깍 PD가 이 유니티 프로젝트를 만들 때 넣은 안내예요. 게임을 고치는 AI가 일을 시작하기 전에 읽어요.
게임이 자라면 이 글도 고쳐 써 주세요.

## 폴더

- `Assets/Scripts` — 게임 코드. 어셈블리 이름은 `Game`이에요 (`Assets/Scripts/Game.asmdef`).
- `Assets/Editor` — 에디터에서만 쓰는 코드. 자동 시연 메뉴를 여기에 둬요.
- `Assets/Tests/EditMode`, `Assets/Tests/PlayMode` — 테스트.
- `Docs/PROJECT_STATUS.md` — 지금까지 만든 것.

## 규칙

- 게임 코드는 `Assets/Scripts` 아래에 둔다. 다른 패키지의 타입을 쓰려면 `Game.asmdef`의 `references`에 그 어셈블리 이름을 더한다.
- 바꾼 동작에는 테스트를 더한다. 있는 테스트를 지우거나 끄지 않는다.
- 자동 시연은 `Assets/Editor`의 `[MenuItem("{prefix}시연 이름")]` 메뉴로 만든다. Play 모드에서 실행하면 사람이 조작하지 않아도 장면이 끝까지 흘러가야 한다.
- 게임 화면의 글자는 한국어로 쓴다.
- 바꾼 것은 `Docs/PROJECT_STATUS.md`에 한두 줄로 적는다.
'''

STATUS = '''# {name} — 지금 상태

- 딸깍 PD가 만든 새 유니티 프로젝트예요{made}.
- 아직 게임 내용은 없어요.
'''


def _asmdef(name, references, editor=False, tests=False):
    return json.dumps({'name': name, 'rootNamespace': '', 'references': list(references),
                       'includePlatforms': ['Editor'] if editor else [], 'excludePlatforms': [], 'allowUnsafeCode': False,
                       'overrideReferences': tests, 'precompiledReferences': ['nunit.framework.dll'] if tests else [],
                       'autoReferenced': not tests, 'defineConstraints': ['UNITY_INCLUDE_TESTS'] if tests else [],
                       'versionDefines': [], 'noEngineReferences': False}, indent=4) + '\n'


def _dependencies(root):
    try:
        manifest = json.loads((Path(root) / 'Packages' / 'manifest.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None, None
    wanted = manifest.get('dependencies') if isinstance(manifest, dict) else None
    return (manifest, wanted) if isinstance(wanted, dict) else (None, None)


def has_package(root, name):
    return name in (_dependencies(root)[1] or {})


def recorder_version(editor):
    """The Recorder version this Editor carries inside itself (editor: its Unity.exe). None when it carries none."""
    listed = Path(editor).parent / 'Data' / 'Resources' / 'PackageManager' / 'Editor' / 'manifest.json'
    try:
        version = json.loads(listed.read_text(encoding='utf-8-sig'))['packages'][RECORDER]['version']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return version if isinstance(version, str) and version and len(version) <= 40 else None


def add_recorder(root, editor):
    """List Unity Recorder in the project's packages, at the version its Editor carries. True when it is listed."""
    manifest, wanted = _dependencies(root)
    if wanted is None:
        return False
    if RECORDER in wanted:
        return True
    version = recorder_version(editor) if editor else None
    if not version:
        return False
    wanted[RECORDER] = version
    try:
        (Path(root) / 'Packages' / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    except OSError:
        return False
    return True


def scaffold(root, name, made=''):
    """Write the folders for code and tests and the notes for the AI. Returns the files written (those missing)."""
    root = Path(root)
    wanted = _dependencies(root)[1] or {}
    references = [assembly for package, assembly in GAME_REFERENCES if package in wanted]
    files = {
        '.gitignore': GITIGNORE,
        MARK: json.dumps({'madeBy': '딸깍 PD', 'name': name}, ensure_ascii=False, indent=2) + '\n',
        'AGENTS.md': AGENTS.format(name=name, prefix=DEMO_PREFIX),
        'Docs/PROJECT_STATUS.md': STATUS.format(name=name, made=f' ({made})' if made else ''),
        'Assets/Scripts/Game.asmdef': _asmdef('Game', references),
        # json.dumps writes a C# string literal too: quotes and backslashes escaped, the rest as it is.
        'Assets/Scripts/GameInfo.cs': GAME_INFO.format(title=json.dumps(name, ensure_ascii=False)),
        'Assets/Tests/EditMode/Tests.EditMode.asmdef': _asmdef('Tests.EditMode', ['UnityEngine.TestRunner', 'UnityEditor.TestRunner', 'Game'],
                                                              editor=True, tests=True),
        'Assets/Tests/EditMode/EditModeSmokeTests.cs': EDIT_TEST,
        'Assets/Tests/PlayMode/Tests.PlayMode.asmdef': _asmdef('Tests.PlayMode', ['UnityEngine.TestRunner', 'Game'], tests=True),
        'Assets/Tests/PlayMode/PlayModeSmokeTests.cs': PLAY_TEST,
    }
    written = []
    for relative, text in files.items():
        path = root / relative
        if path.exists():
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8', newline='\n')
        except OSError:
            continue
        written.append(relative)
    return written


def made_by_app(game):
    return (Path(game) / MARK).is_file()


def _git(game, *args):
    try:
        return subprocess.run(['git', *SAFE, '-C', str(game), *args], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=120, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None


def is_repo(game):
    """Whether the game folder is the top of a git repository (not merely somewhere inside another one)."""
    return (Path(game) / '.git').exists()


def managed(game):
    """Whether the app keeps this repository: it made it, and its user never runs git in it."""
    if not is_repo(game):
        return False
    done = _git(game, 'config', '--local', '--get', 'aion.managed')
    return bool(done) and done.returncode == 0 and done.stdout.strip() == 'true'


def init_repo(game):
    """Make the game folder a repository the app keeps, with everything in it as the first commit. Only for a
    project the app made: the commit's author is the app, not the user. Raises Invalid when git cannot do it."""
    if is_repo(game):
        return
    def run(*args):
        done = _git(game, *args)
        if done is None or done.returncode != 0:
            raise Invalid('게임 폴더를 되돌릴 수 있게 저장해 두지 못했어요. git이 설치돼 있는지 확인해 주세요.')
        return done
    run('init', '-q')
    # Files are kept byte for byte: a revert or a stash then never differs from what Unity wrote.
    run('config', '--local', 'core.autocrlf', 'false')
    run('config', '--local', 'aion.managed', 'true')
    for key, value in IDENTITY:
        known = _git(game, 'config', '--get', key)
        if known is None or known.returncode != 0 or not known.stdout.strip():
            run('config', '--local', key, value)
    run('add', '-A')
    run('commit', '-q', '--no-verify', '-m', FIRST_COMMIT)


def ready_repo(game):
    """Before a scene's work starts. A project the app made becomes a repository if it is not one yet (git was
    installed after the project was made). In a repository the app keeps, what is not committed is committed, so
    the checkpoint is the game as the user left it. Returns what was done: 'made', 'kept' or None."""
    if not is_repo(game):
        if not made_by_app(game):
            return None
        init_repo(game)
        return 'made'
    if managed(game) and commit_all(game, KEPT_COMMIT):
        return 'kept'
    return None


def prepare(root, name, editor=None, made=''):
    """Everything above for a project that was just made. Best effort: each part that could not be done is left
    out, and the project stands. Returns what was done, for the log."""
    done = {'recorder': add_recorder(root, editor), 'files': scaffold(root, name, made), 'git': False}
    try:
        init_repo(root)
        done['git'] = True
    except Invalid:
        pass   # no git on this PC yet: ready_repo makes the repository when the first scene is built
    return done
