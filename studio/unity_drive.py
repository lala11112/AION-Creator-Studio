"""Tests and filming for a game that is driven through the Unity CLI (the game has Unity's Pipeline package).

The two requests the AION capture package takes from its file mailbox (capture.py) are answered here in the same
shape, by commands sent to the open Editor (`unity command ...`, read from a real Editor of CLI 1.3.0, Pipeline 1.0.1):
  tests    recompile, `test run --mode all --async-tests`, then `test status` until the run ends
  capture  Play mode, Unity Recorder started by a piece of C# (`script eval`), the demo menu, the wait, the stop

Nothing is added to the game for this: the C# is evaluated inside the Editor and leaves no file. Filming needs the
Unity Recorder package in the project (unity_project.add_recorder lists it in a project the app makes).

The Editor is kept ticking while it works (`editor set_auto_tick`), since the user's own window is in front of it,
and is always left out of Play mode with that turned off again.
"""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from .store import Invalid

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
PIPELINE = 'com.unity.pipeline'
COMMAND_SECONDS = 60
PLAY_SECONDS = 90      # entering Play mode reloads the game's code first
POLL = .5
NO_RECORDER = ('이 게임에는 영상을 찍는 유니티 Recorder 패키지가 없어요. 유니티의 Window > Package Manager에서 Recorder를 '
               '설치한 뒤 다시 눌러 주세요.')
BUSY_PLAYING = '유니티가 Play 모드예요. Play 모드를 멈춘 뒤 다시 눌러 주세요.'
NOT_OPEN = '유니티가 응답하지 않아요. 유니티에서 게임 프로젝트를 열어 주세요.'

# Evaluated in Play mode. @OUTPUT@ and @MENU@ are C# verbatim strings, the rest numbers and true/false. No comments
# and no line may matter: the code travels as one command-line argument.
START = '''
using System; using UnityEngine; using UnityEditor; using UnityEditor.Recorder; using UnityEditor.Recorder.Input; using UnityEditor.Recorder.Encoder;
if (!EditorApplication.isPlaying) return "0|0|||not playing";
var before = AppDomain.CurrentDomain.GetData("aion.film") as RecorderController;
if (before != null && before.IsRecording()) before.StopRecording();
var settings = ScriptableObject.CreateInstance<RecorderControllerSettings>();
var movie = ScriptableObject.CreateInstance<MovieRecorderSettings>();
movie.name = "AION"; movie.Enabled = true;
movie.EncoderSettings = new CoreEncoderSettings { Codec = CoreEncoderSettings.OutputCodec.MP4, EncodingQuality = CoreEncoderSettings.VideoEncodingQuality.High };
movie.ImageInputSettings = new GameViewInputSettings { OutputWidth = @WIDTH@, OutputHeight = @HEIGHT@ };
movie.CaptureAudio = true;
movie.OutputFile = @OUTPUT@;
settings.AddRecorderSettings(movie);
settings.SetRecordModeToFrameInterval(0, @FRAMES@ - 1);
settings.FrameRate = @FPS@; settings.CapFrameRate = true;
var controller = new RecorderController(settings);
controller.PrepareRecording();
bool started = controller.StartRecording();
AppDomain.CurrentDomain.SetData("aion.film", controller);
if (@HIDE@) {
  var kinds = new[] { Type.GetType("UnityEngine.Canvas, UnityEngine.UIModule"), Type.GetType("UnityEngine.UIElements.UIDocument, UnityEngine.UIElementsModule") };
  EditorApplication.CallbackFunction hide = () => { foreach (var kind in kinds) { if (kind == null) continue; foreach (var found in UnityEngine.Object.FindObjectsByType(kind, FindObjectsSortMode.None)) { var part = found as Behaviour; if (part != null && part.enabled) part.enabled = false; } } };
  hide(); EditorApplication.update += hide; AppDomain.CurrentDomain.SetData("aion.film.hide", hide);
}
string menu = @MENU@;
bool ran = menu.Length > 0 && EditorApplication.ExecuteMenuItem(menu);
var package = UnityEditor.PackageManager.PackageInfo.FindForAssembly(typeof(RecorderController).Assembly);
return (started ? "1" : "0") + "|" + (ran ? "1" : "0") + "|" + Application.unityVersion + "|" + (package != null ? package.version : "") + "|";
'''
WATCH = ('var film = System.AppDomain.CurrentDomain.GetData("aion.film") as UnityEditor.Recorder.RecorderController; '
         'return (film != null && film.IsRecording() ? "1" : "0") + (UnityEditor.EditorApplication.isPlaying ? "1" : "0");')
STOP = ('var film = System.AppDomain.CurrentDomain.GetData("aion.film") as UnityEditor.Recorder.RecorderController; '
        'if (film != null && film.IsRecording()) film.StopRecording(); '
        'var hide = System.AppDomain.CurrentDomain.GetData("aion.film.hide") as UnityEditor.EditorApplication.CallbackFunction; '
        'if (hide != null) UnityEditor.EditorApplication.update -= hide; '
        'System.AppDomain.CurrentDomain.SetData("aion.film", null); System.AppDomain.CurrentDomain.SetData("aion.film.hide", null); return "ok";')
HAS_RECORDER = 'return System.Type.GetType("UnityEditor.Recorder.RecorderController, Unity.Recorder.Editor") != null;'


def unity_exe(env=None, which=shutil.which):
    """The Unity CLI: on the PATH, then where its installer puts it. None when absent."""
    env = os.environ if env is None else env
    found = which('unity')
    if found:
        return Path(found)
    if not env.get('LOCALAPPDATA'):
        return None
    place = Path(env['LOCALAPPDATA']) / 'Unity' / 'bin' / 'unity.exe'
    return place if place.is_file() else None


def has_pipeline(unity_root):
    """Whether the game lists Unity's Pipeline package, which lets the Unity CLI and its MCP server drive the Editor."""
    try:
        manifest = json.loads((Path(unity_root) / 'Packages' / 'manifest.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return False
    wanted = manifest.get('dependencies') if isinstance(manifest, dict) else None
    return isinstance(wanted, dict) and PIPELINE in wanted


def can_drive(root, cli=None):
    """Whether this game's tests and filming go through the Unity CLI: the package is in the game, the CLI on this PC."""
    cli = unity_exe() if cli is None else cli
    return bool(cli) and has_pipeline(root)


def _verbatim(text):
    return '@"' + str(text).replace('"', '""') + '"'


def start_code(output, menu, seconds, size, fps, hide):
    """The C# that starts the recording. output: the file without its extension (Recorder adds .mp4)."""
    values = {'@OUTPUT@': _verbatim(output), '@MENU@': _verbatim(menu), '@WIDTH@': str(int(size[0])), '@HEIGHT@': str(int(size[1])),
              '@FPS@': str(int(fps)), '@FRAMES@': str(max(1, round(float(seconds) * fps))), '@HIDE@': 'true' if hide else 'false'}
    code = ' '.join(line.strip() for line in START.strip().splitlines())
    for key, value in values.items():
        code = code.replace(key, value)
    return code


class Editor:
    """The open Editor of one game, through `unity command`. exe: the Unity CLI (None looks for it, False says there
    is none). run: subprocess.run or a stand-in."""

    def __init__(self, root, exe=None, run=subprocess.run):
        self.root, self.exe, self.run = str(root), unity_exe() if exe is None else exe, run

    def command(self, *args, timeout=COMMAND_SECONDS):
        """One command's result (whatever JSON it answers with). Raises Invalid with the Editor's own reason."""
        if not self.exe:
            raise Invalid(NOT_OPEN)
        env = {**os.environ, 'UNITY_NO_BANNER': '1', 'UNITY_NON_INTERACTIVE': '1', 'UNITY_NO_CLOUD': '1'}
        try:
            done = self.run([str(self.exe), 'command', *args, '--project-path', self.root, '--result-only'], env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout + 15, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Invalid(NOT_OPEN) from error
        text = (done.stdout or b'').decode('utf-8', 'replace').strip()
        try:
            answer = json.loads(text) if text else None
        except ValueError:
            answer = None
        failed = isinstance(answer, dict) and answer.get('success') is False and 'errors' in answer
        if done.returncode != 0 or failed:
            said = ''
            if failed:
                first = (answer.get('errors') or [{}])[0]
                said = str(first.get('message') or '').strip() if isinstance(first, dict) else ''
            raise Invalid(said[:300] or NOT_OPEN)
        return answer

    def eval(self, code, timeout=30):
        return self.command('script', 'eval', '--code', code, '--timeout', str(timeout), timeout=timeout)

    def play_mode(self):
        status = self.command('editor', 'status')
        return status.get('playMode') if isinstance(status, dict) else None

    def wait_play_mode(self, wanted, seconds, cancel=None, pause=time.sleep):
        """Until the Editor is in that Play mode state. Commands fail while the game's code reloads: asked again."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                return False
            try:
                if self.play_mode() == wanted:
                    return True
            except Invalid:
                pass
            pause(POLL)
        return False

    def settle(self, filmed=False):
        """After the app's own work, whatever happened: the recorder stopped (filmed), out of Play mode, no longer
        kept ticking. Never raises. Not for a Play mode the user started: the caller looks before it begins."""
        steps = (('script', 'eval', '--code', STOP),) if filmed else ()
        for args in (*steps, ('editor.playmode', 'stop'), ('editor', 'set_auto_tick', '--enabled', 'false')):
            try:
                if args[0] == 'editor.playmode' and self.play_mode() == 'stopped':
                    continue
                self.command(*args)
            except Invalid:
                continue


def play_stopped(root, editor=None):
    """Whether the Editor of a game the Unity CLI drives is out of Play mode. False when it cannot be asked."""
    if editor is None and not can_drive(root):
        return False
    try:
        return (editor or Editor(root)).play_mode() == 'stopped'
    except Invalid:
        return False


def calm(root, editor=None):
    """After a run of the AI that ended on its way (an error, [멈추기], a time limit): the Play mode it left on is
    stopped, so the next press does not ask the user to stop a Play mode they never started (real run 12/9).
    Only for a run that began out of Play mode (play_stopped): a game the user is playing is theirs. Never raises."""
    if editor is not None or can_drive(root):
        (editor or Editor(root)).settle()


def run_tests(game_root, timeout=600, cancel=None, editor=None, pause=time.sleep):
    """The game's EditMode and PlayMode tests, as the capture package answers: ok, passed, failed, failures, error."""
    editor = editor or Editor(game_root)
    # A game the user is playing is theirs: nothing is started and nothing of theirs is ended.
    if editor.play_mode() != 'stopped':
        return {'ok': False, 'passed': 0, 'failed': 0, 'error': BUSY_PLAYING}
    try:
        editor.command('editor', 'set_auto_tick', '--enabled', 'true')
        # The agent's last change may not be compiled yet: tests of the old code would pass or fail for nothing.
        compiled = editor.command('script', 'recompile', timeout=180)
        deadline = time.monotonic() + 180
        while isinstance(compiled, dict) and compiled.get('status') in ('triggered', 'compiling') and time.monotonic() < deadline:
            pause(POLL)
            try:
                compiled = editor.command('script', 'recompile_status')
            except Invalid:
                continue   # the code is being loaded again
        if isinstance(compiled, dict) and (compiled.get('compilationFailed') or compiled.get('failed')):
            errors = [str(e.get('message') if isinstance(e, dict) else e)[:300] for e in (compiled.get('errors') or [])[:5]]
            return {'ok': False, 'passed': 0, 'failed': 0, 'error': '스크립트에 컴파일 오류가 있어요.', 'failures': '\n'.join(errors)}
        try:
            editor.command('test', 'run', '--mode', 'all', '--async-tests', '--timeout', str(int(timeout)))
        except Invalid as refused:
            # With no test at all the Editor refuses the run: that is a run of zero tests, which AION does not pass.
            return {'ok': True, 'passed': 0, 'failed': 0, 'error': str(refused)}
        deadline = time.monotonic() + timeout
        status = None
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                try:
                    editor.command('test', 'cancel')
                except Invalid:
                    pass
                raise Invalid('촬영을 취소했어요.')
            pause(POLL)
            try:
                status = editor.command('test', 'status', '--detail', 'full')
            except Invalid:
                continue   # PlayMode tests reload the game's code: the Editor answers again in a moment
            if isinstance(status, dict) and status.get('status') != 'running':
                break
        else:
            try:
                editor.command('test', 'cancel')
            except Invalid:
                pass
            return {'ok': False, 'passed': 0, 'failed': 0, 'error': '테스트가 정해진 시간 안에 끝나지 않았어요.'}
        summary = status.get('summary') if isinstance(status.get('summary'), dict) else {}
        failures = [f'{r.get("fullName")}: {str(r.get("message") or "").strip()[:400]}' for r in status.get('results') or []
                    if isinstance(r, dict) and r.get('status') not in ('Passed', 'Skipped', 'Inconclusive')]
        passed, failed = int(summary.get('passed') or 0), int(summary.get('failed') or 0)
        ended = status.get('status') == 'completed'
        return {'ok': ended and failed == 0 and not failures, 'passed': passed, 'failed': failed or len(failures),
                'failures': '\n'.join(failures[:20]),
                'error': '' if ended else f'테스트가 끝까지 돌지 못했어요({status.get("status")}).'}
    finally:
        editor.settle()


def film(game_root, request, timeout=120, cancel=None, editor=None, pause=time.sleep):
    """Film the game view for request['seconds'] while its demo menu runs, into request['output'] (an .mp4).
    Answers as the capture package does: ok, output, frames, demoRan, uiHidden, unityVersion, recorderVersion, error."""
    editor = editor or Editor(game_root)
    output = Path(request['output'])
    fps, seconds = int(request.get('fps') or 60), float(request['seconds'])
    answer = {'id': request.get('id'), 'ok': False, 'output': str(output), 'frames': 0, 'demoRan': False, 'uiHidden': False}
    try:
        # A game the user is playing is theirs: nothing is started and nothing of theirs is ended.
        if editor.play_mode() != 'stopped':
            return {**answer, 'error': BUSY_PLAYING}
        if editor.eval(HAS_RECORDER) is not True:
            return {**answer, 'error': NO_RECORDER}
    except Invalid as error:
        return {**answer, 'error': str(error)}
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.unlink(missing_ok=True)
        editor.command('editor', 'set_auto_tick', '--enabled', 'true')
        editor.command('editor.playmode', 'start')
        if not editor.wait_play_mode('playing', PLAY_SECONDS, cancel, pause):
            return {**answer, 'error': '촬영을 취소했어요.' if cancel is not None and cancel.is_set() else '유니티가 Play 모드로 들어가지 못했어요. 콘솔의 오류를 확인해 주세요.'}
        hide = bool(request.get('hideUi'))
        said = editor.eval(start_code(output.with_suffix(''), request.get('demoMenu') or '', seconds, (request['width'], request['height']), fps, hide))
        parts = (str(said).split('|') + [''] * 5)[:5]
        if parts[0] != '1':
            return {**answer, 'error': '유니티가 녹화를 시작하지 못했어요. ' + parts[4]}
        answer.update(demoRan=parts[1] == '1', uiHidden=hide, unityVersion=parts[2], recorderVersion=parts[3])
        # Game time is locked to the frame rate while recording, so a slow PC takes longer than the clip's length.
        deadline = time.monotonic() + timeout
        ended = False
        while time.monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                return {**answer, 'error': '촬영을 취소했어요.'}
            pause(POLL)
            try:
                state = str(editor.eval(WATCH))
            except Invalid:
                continue
            if state[:1] != '1':
                ended = True
                break
            if state[1:2] != '1':
                return {**answer, 'error': '찍는 중에 Play 모드가 끝났어요.'}
        if not ended:
            return {**answer, 'error': '녹화가 정해진 시간 안에 끝나지 않았어요.'}
    except Invalid as error:
        return {**answer, 'error': str(error)}
    finally:
        editor.settle(filmed=True)
    # The file is whole only after the recorder was stopped (settle): looked at last.
    if not output.is_file() or output.stat().st_size == 0:
        return {**answer, 'error': '녹화 파일이 만들어지지 않았어요.'}
    return {**answer, 'ok': True, 'frames': max(1, round(seconds * fps))}
