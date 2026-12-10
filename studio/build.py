"""Production run: for each scene that needs game work, AION takes a checkpoint, records the Unity window with OBS,
lets Claude Code implement it, runs the game's tests itself, commits, and films the scene clip to decide on.
The accepted clip is the footage of the scene's first demo or camera cut.

The agent only edits the game. Checkpoints, the test verdict, commits, undo (revert commits), stashing a failed
attempt, recording and previews are AION's, so a failed scene never leaves the game broken.
"""
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import ai_router
from .agent import mcp_kind, run_claude, unity_mcp_config
from .ai import AIError
from .capture import (FPS, SCENE_CLIP_SECONDS, TALL_SIZE, demo_menu_ok, demo_prefix, film_way, register_capture, submit_capture,
                      submit_tests,
                      unity_project_open,
                      unity_root, unity_window_minimized, wait_capture)
from .episode import episode_of, refuse_while_drafting
from .gamegit import (changed_files, commit_all, committed_text, config_fingerprint, head, is_clean, is_repository,
                      restore_attempt, revert, stash_attempt)
from .obs import ObsAuthError, ObsRecorder, connect as connect_obs
from .winshot import WindowLapse
from .production import process_running
from .pygame_game import (FAILED, add_summary, change_id, check_game, drop_summary, film_game, game_folder, keep_version,
                          read_game, restore_version, summaries, write_game)
from .pygame_prompts import game_prompt, scene_payload, validated_game
from .pygame_safety import check_source
from .series import series_context
from .series_store import game_kind
from .store import Invalid, atomic_json, now
from .subscriptions import CLAUDE_EXE
from .toolopen import ToolClosed
from . import gamekit, unity_dialogs, unity_drive
from .unity_project import ready_repo
from .workorder import work_order

JOBS = ('production-start',)
ACTIONS = ('production-decide',)
DECISIONS = ('accept', 'redo', 'revert')
BUILD_SOURCES = ('dev', 'demo', 'camera')
CLIP_SOURCES = ('demo', 'camera')
OPEN_STATES = ('waiting', 'running', 'interrupted', 'needs_check')
QUOTED = re.compile(r'"([^"\n]+)"')


def kept_note(label, scene):
    """The words a scene's failed attempt is kept under in git stash, and found by again."""
    return f'AION 실패한 시도: {label} {scene.get("title", "")}'


def added_demo_menu(game, commit=None):
    """The demo menu a scene adds to the game, for a record that does not name it: looked for in the changes not
    committed yet, or in the scene's commit. It is a demo path newly written in a file that declares menus, be it
    as MenuItem("딸깍/…") or as a constant the MenuItem uses. The first one found, or None."""
    for path in changed_files(game, commit):
        if not path.endswith('.cs'):
            continue
        if commit:
            text = committed_text(game, path, commit)
        else:
            try:
                text = (Path(game) / path).read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
        if 'MenuItem(' not in text:
            continue
        before = set(QUOTED.findall(committed_text(game, path, f'{commit}^' if commit else 'HEAD')))
        for words in QUOTED.findall(text):
            if words not in before and demo_menu_ok(words):
                return words
    return None
AGENT_TIMEOUT = 3600
AGENT_TURNS = 200       # a scene with models, effects and tests of its own needs more steps than a small fix
TESTS_TIMEOUT = 1200
CAPTURE_TIMEOUT = 300
GAME_AI_TIMEOUT = 600   # one game.py answer of a Python series
RUN_DETAIL = 1500       # characters of the runner's detail passed back to the game AI
OBS_RETRIES = 3         # more tries of a running OBS's websocket at the start (it answers a few seconds after launch)
OBS_RETRY_SECONDS = 2


def needs_build(scene):
    return any(c.get('source') in BUILD_SOURCES for c in scene.get('cuts') or [])


def has_dev(scene):
    return any(c.get('source') == 'dev' for c in scene.get('cuts') or [])


def production_of(project):
    return {'scenes': json.loads(json.dumps(((project.get('production') or {}).get('scenes')) or {}))}


def _use_clip(project, scene_id):
    """The scene clip becomes the footage of the scene's first demo or camera cut that has none yet."""
    clip = (((project.get('production') or {}).get('scenes') or {}).get(scene_id) or {}).get('clip')
    scene = next((s for s in project.get('scenes') or [] if s['id'] == scene_id), None)
    if not clip or not scene:
        return
    cuts = project.setdefault('footage', {}).setdefault('cuts', {})
    cut = next((c for c in scene.get('cuts') or [] if c.get('source') in CLIP_SOURCES and c['id'] not in cuts), None)
    if cut:
        cuts[cut['id']] = {'source': 'capture', 'path': clip['path'], 'media': 'video', 'duration': clip['seconds'],
                           'demoRan': clip['demoRan'], 'at': now(), 'sceneClip': scene_id}


def _drop_clip(project, scene_id):
    """Footage a scene clip filled goes with the clip; a file the creator attached stays."""
    cuts = ((project.get('footage') or {}).get('cuts')) or {}
    for cut_id in [k for k, v in cuts.items() if v.get('sceneClip') == scene_id]:
        del cuts[cut_id]


@dataclass
class BuildTools:
    agent: Callable = run_claude
    submit_tests: Callable = submit_tests
    submit_capture: Callable = submit_capture
    wait: Callable = wait_capture
    obs: Callable = field(default=lambda scene: ObsRecorder(scene=scene))
    # With no OBS scene chosen, the dev cut is a fast-forward film of the editor's own window (winshot.py).
    lapse: Callable = field(default=lambda root, output, ffmpeg: WindowLapse(root, output, ffmpeg))
    editor_open: Callable = field(default=lambda game: unity_project_open(unity_root(game)))
    editor_minimized: Callable = field(default=lambda game: unity_window_minimized(unity_root(game)))
    claude_ready: Callable = field(default=lambda: CLAUDE_EXE.is_file())
    mcp_config: Callable = field(default=lambda game: unity_mcp_config(unity_root(game)))
    kit: Callable = field(default=gamekit.prepare)   # the series' asset packs and 3D models, into the game
    # Unity's own question boxes, answered while a run lasts so one of them does not stop it (unity_dialogs.py).
    dialogs: Callable = field(default=lambda root, told: unity_dialogs.Keeper(root, told))
    # A run of the AI that ended on its way leaves no Play mode on, unless the user's own was on before it began.
    play_stopped: Callable = field(default=lambda game: unity_drive.play_stopped(unity_root(game)))
    calm: Callable = field(default=lambda game: unity_drive.calm(unity_root(game)))
    py_check: Callable = check_game
    py_film: Callable = film_game
    obs_running: Callable = field(default=lambda: process_running('obs64.exe'))
    pause: Callable = time.sleep


class BuildService:
    def __init__(self, studio, tools=None):
        self.studio = studio
        # OBS is reached with the saved websocket password, so OBS authentication never has to be turned off.
        self.tools = tools or BuildTools(obs=lambda scene: ObsRecorder(lambda: connect_obs(studio.obs_password.load()), scene))

    @property
    def settings(self):
        return self.studio.settings

    def _game(self, project):
        """The game folder of this episode's series (a series without one has no game work to do)."""
        game = self.studio.series_setting(project, 'gameProjectPath')
        if not game or not Path(game).is_dir():
            raise Invalid('이 시리즈에는 게임 프로젝트가 연결돼 있지 않아요. 게임 컷을 쓰려면 시리즈 설정에서 게임 프로젝트 폴더를 정해 주세요.')
        return Path(game)

    def _media_root(self, project):
        return Path(self.studio.series_setting(project, 'mediaRoot') or self.studio.root / 'media')

    def active_job(self, project_id):
        """The production run in progress for this project, so a reopened board can follow it again."""
        job = next((j for j in list(self.studio.jobs.jobs.values()) if j.get('projectId') == project_id
                    and j.get('resourceId') == 'game' and j['status'] in ('queued', 'running')), None)
        return self.studio.jobs.get(job['id']) if job else None

    def _busy(self):
        """Any job driving the game (a production run or a capture), whichever episode: one Unity editor."""
        return any(j.get('resourceId') == 'game' and j['status'] in ('queued', 'running')
                   for j in list(self.studio.jobs.jobs.values()))

    def _put(self, project_id, scene_id, footage=None, **fields):
        """Update one scene's record; footage='use' writes its clip to a cut, 'drop' takes it off again."""
        def apply(project):
            scenes = project.setdefault('production', {}).setdefault('scenes', {})
            scenes.setdefault(scene_id, {}).update(fields)
            if footage:
                (_use_clip if footage == 'use' else _drop_clip)(project, scene_id)
        return self.studio.store.mutate(project_id, apply)

    def _python(self, project_id):
        """A Python series' episode takes its own path (decision 8); every other line of this file is the Unity path."""
        return game_kind(self.studio.series.of_project(self.studio.store.get(project_id))) == 'python'

    def start(self, project_id, data):
        if self._python(project_id):
            return self._start_python(project_id)
        project = self.studio.store.get(project_id)
        if not episode_of(project)['confirmedAt']:
            raise Invalid('대본·화면을 확정해야 제작을 시작할 수 있어요.')
        if self._busy():
            raise Invalid('제작이 이미 진행 중이에요. 다른 편의 제작이라도 끝난 뒤에 시작해 주세요.')
        refuse_while_drafting(self.studio.jobs, project_id)
        game = self._game(project)
        obs_scene = self.studio.series_setting(project, 'obsScene')
        # Only scenes that still exist: a record left by a scene a redraft removed has no decision card to clear it.
        current = {s['id'] for s in project['scenes']}
        records = {sid: r for sid, r in production_of(project)['scenes'].items() if sid in current}
        for scene_id, record in records.items():
            recording = record.get('recording') or {}
            if record.get('status') == 'running' and recording.get('lapse') and not recording.get('stoppedAt'):
                # The window film ended with the app: nothing is left running to stop.
                self._put(project_id, scene_id, recording={**recording, 'path': None, 'stoppedAt': now()})
            elif record.get('status') == 'running' and recording.get('startedEpoch') and not recording.get('stoppedAt'):
                # The app closed mid-scene with AION's recording on: stop it (only if it is still AION's) and put the
                # user's program scene back, instead of OBS recording until the disk fills.
                try:
                    stopped = self.tools.obs('').stop(recording)
                except Invalid as exc:
                    stopped = {'path': None, 'error': str(exc)}
                self._put(project_id, scene_id, recording={**recording, **stopped, 'stoppedAt': stopped.get('stoppedAt') or now()})
            # Committed before the app closed: the undo stays possible, so it comes back as a scene to decide on.
            if record.get('status') == 'running' and record.get('commit'):
                self._put(project_id, scene_id, status='preview',
                          previewError='앱이 닫혀 장면 영상을 찍지 못했어요. 유니티에서 확인한 뒤 정해 주세요.')
                record['status'] = 'preview'
        if any(r.get('status') == 'preview' for r in records.values()):
            raise Invalid('장면 영상을 먼저 확인해 주세요. [이대로 쓰고 다음 장면]·[다시 만들기]·[되돌리기] 중 하나를 골라요.')
        targets = [s for s in project['scenes'] if needs_build(s) and records.get(s['id'], {}).get('status', 'waiting') in OPEN_STATES]
        if not targets:
            raise Invalid('AI가 고칠 장면이 남아 있지 않아요.')
        # A project the app made is kept by the app (unity_project.py): it becomes a repository if it is not one yet,
        # and what its user changed by hand is committed, not asked about.
        ready_repo(game)
        if not is_repository(game):
            raise Invalid('게임 폴더가 git 저장소가 아니라 AI가 고친 것을 되돌릴 수 없어요. 게임 폴더에서 git init과 첫 커밋을 한 뒤 다시 시작해 주세요.')
        if not is_clean(game):
            raise Invalid('게임 프로젝트에 커밋하지 않은 변경이 있어요. 정리한 뒤 다시 시작해 주세요.')
        if not self.tools.editor_open(str(game)):
            raise ToolClosed('유니티에서 게임 프로젝트를 열어 주세요.', 'unity_closed')  # the screen offers [유니티 열기]
        # The AI choice's game part: only Claude Code can fix a Unity game today, and it is never swapped for another.
        game_ai = ai_router.resolve(ai_router.effective(self.studio), 'game')['ai']
        if not game_ai:
            raise AIError(ai_router.UNSET, code='ai_unset')
        if game_ai != 'claude':
            raise AIError(ai_router.UNITY_ONLY, code='ai_unity_only')  # the code lets the screen offer the settings
        if not self.tools.claude_ready():
            raise Invalid('Claude Code를 설치하고 로그인해 주세요. 게임을 고치는 AI예요.')
        if any(has_dev(s) for s in targets):
            # Recording "whatever scene is live" put another game from the screen into the dev cut (real run 11/4).
            # No OBS scene chosen: the editor's own window is filmed fast-forward instead, so OBS is not needed.
            if obs_scene:
                self._check_obs()
            if self.tools.editor_minimized(str(game)):
                raise Invalid('유니티 창이 최소화돼 있어요. 개발 과정이 검은 화면으로 녹화되지 않게 유니티 창을 열어 두세요.')
        for scene in targets:
            # Left 'running' by an app that closed mid-run: shown as interrupted and built again below.
            if records.get(scene['id'], {}).get('status') == 'running':
                self._put(project_id, scene['id'], status='interrupted')
        ids = [s['id'] for s in targets]

        def run(progress, cancel):
            built = 0
            with self.tools.dialogs(unity_root(game), lambda note: progress(.5, '유니티 대화상자 · ' + note)) as keeper:
                self._bring(project, game, progress, cancel)
                for scene_id in ids:
                    self.studio.check_cancel(cancel)
                    built += 1
                    # The folder checked above, even if the setting changes during the run.
                    if self._build(project_id, scene_id, game, progress, cancel) != 'done':
                        break
            answered = [one['title'] for one in getattr(keeper, 'answered', [])]
            return {'scenes': built, **({'dialogs': answered} if answered else {})}

        return self.studio.jobs.submit('production-start', run, project_id, 'game')

    def _bring(self, project, game, progress, cancel):
        """The series' own Asset Store packages and 3D models go into the game before the first scene (gamekit.py),
        and are committed on their own: a scene's undo then takes back the scene, not the models."""
        series = self.studio.series.of_project(project) or {}
        done = self.tools.kit(self.studio, series, unity_root(game), cancel=cancel,
                              say=lambda text: progress(.05, text))
        for note in done.get('notes') or []:
            progress(.05, note)
        if done.get('changed'):
            try:
                commit_all(game, gamekit.PLACED_COMMIT)
            except Invalid as exc:
                raise Invalid('게임에 넣은 3D 모델과 에셋을 git에 저장하지 못했어요. ' + str(exc)) from None

    def _kit(self, project, series, root):
        """The work order's words about what is in the game for this series, and what the creator chose for this
        episode's own needs (needs.py): basic shapes where no model was made, the sounds that were picked."""
        needs = getattr(self.studio, 'needs', None)
        parts = [gamekit.brief(self.studio, series, root), needs.brief(project, root) if needs is not None else '']
        return '\n\n'.join(part for part in parts if part)

    def _check_obs(self):
        """OBS's websocket answers. Its process exists a few seconds before the websocket does, so a running OBS is
        tried again (OBS_RETRIES more times, OBS_RETRY_SECONDS apart) before the start is refused."""
        message = 'OBS를 켜 주세요. AI가 게임을 고치는 과정을 녹화해요.'
        running = None
        for attempt in range(OBS_RETRIES + 1):
            try:
                self.tools.obs('').check()
                return
            except ObsAuthError:
                raise
            except Invalid:
                if running is None:
                    running = self.tools.obs_running()
                # [OBS 열기] only when no OBS runs: a running OBS with its websocket off needs a setting, not a start.
                if not running:
                    raise ToolClosed(message, 'obs_closed') from None
                if attempt == OBS_RETRIES:
                    raise Invalid(message) from None
            self.tools.pause(OBS_RETRY_SECONDS)

    def _build(self, project_id, scene_id, game, progress, cancel):
        project = self.studio.store.get(project_id)
        index, scene = next((i, s) for i, s in enumerate(project['scenes']) if s['id'] == scene_id)
        label = f'장면 {index + 1}'
        note = production_of(project)['scenes'].get(scene_id, {}).get('note') or ''
        # As long as the scene's lines keep its picture on screen: the agent is told the length that will be filmed,
        # and the scene keeps it (demoSeconds) so its demo is always filmed for as long as it was made to move.
        seconds = self.studio.assembly.capture_seconds(project, scene_id)
        events = self.studio.root / 'production' / project_id / f'{scene_id}-{datetime.now():%Y%m%d-%H%M%S}.jsonl'
        events.parent.mkdir(parents=True, exist_ok=True)
        self._put(project_id, scene_id, status='running', checkpoint=head(game), commit=None, stash=None, attempts=0,
                  error=None, summary=None, recording=None, previewAssetId=None, previewError=None, clip=None, tests=None,
                  eventsFile=str(events), startedAt=now(), finishedAt=None)

        def on_event(at, kind, text):
            with events.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps({'at': at, 'kind': kind, 'text': text}, ensure_ascii=False) + '\n')
            progress(.5, f'{label} · {text}')

        obs_scene = self.studio.series_setting(project, 'obsScene')
        recorder = None
        if has_dev(scene) and obs_scene:
            recorder = self.tools.obs(obs_scene)
        elif has_dev(scene):
            folder = self._media_root(project) / 'Sources' / f'{datetime.now():%Y-%m-%d}-aion-{project_id[:8]}'
            recorder = self.tools.lapse(unity_root(game), folder / f'scene-{index + 1}-dev-{datetime.now():%H%M%S}.mp4',
                                        self.studio.media.ffmpeg)
        started, result, tests, error, failure, ours = None, None, None, None, '', False
        git_config = config_fingerprint(game)  # compared before AION commits the agent's work
        try:
            if recorder:
                started = recorder.start()
                # Kept right away: after a crash the next run can still stop this recording and restore the scene.
                self._put(project_id, scene_id, recording={**started, 'path': None})
                on_event(time.time(), 'record', 'OBS 녹화를 시작했어요' if obs_scene else '유니티 창을 빨리 감기로 찍기 시작했어요')
            config = self.studio.root / 'production' / 'unity-mcp.json'
            servers = self.tools.mcp_config(str(game))   # Unity's own server, or MCP for Unity (agent.py)
            atomic_json(config, servers)
            context = series_context(str(game), self.studio.series_setting(project, 'styleDocPath'))
            chosen = ai_router.resolve(ai_router.effective(self.studio), 'game')  # '' = Claude Code's own default
            # The game itself, for the work order: its name, where its demos go, where the Unity project is.
            root = unity_root(game)
            series = self.studio.series.of_project(project) or {}
            about = {'title': series.get('name') or '', 'prefix': demo_prefix(str(game)),
                     'folder': '' if root == Path(game) else root.name, 'kit': self._kit(project, series, root),
                     'show_ui': self._show_ui(project, scene_id)}
            ours = self.tools.play_stopped(game)   # a Play mode that is on now is the user's: never ended
            for attempt in (1, 2):
                self._put(project_id, scene_id, attempts=attempt)
                order = work_order(project, scene, context, note=note, failure=failure, seconds=seconds, mcp=mcp_kind(servers),
                                   **about)
                result = self.tools.agent(order, game,
                                          mcp_config_path=config, cancel=cancel, on_event=on_event, timeout=AGENT_TIMEOUT,
                                          max_turns=AGENT_TURNS, model=chosen['model'] or None,
                                          effort=chosen['effort'] or None)
                on_event(time.time(), 'tests', '딸깍 PD가 유니티 테스트를 돌려요')
                tests = self.tools.wait(str(game), self.tools.submit_tests(str(game)), timeout=TESTS_TIMEOUT, cancel=cancel)
                # AION's own verdict: zero tests run is not a pass (deleting or disabling them must not commit).
                if tests.get('ok') and (tests.get('passed') or 0) > 0:
                    break
                failure = '\n'.join(x for x in (tests.get('error'), tests.get('failures')) if x) or \
                    '테스트가 하나도 실행되지 않았어요. 테스트를 지우거나 끄지 말고 게임을 고쳐 주세요.'
            else:
                error = '테스트를 두 번 다 통과하지 못했어요. ' + (tests.get('error') or ('실행된 테스트가 0개예요.' if tests.get('ok') else ''))
        except Exception as exc:  # every failure (OSError, a CLI timeout...) takes the same stash + needs_check path
            error = str(exc)
            if ours:
                self.tools.calm(game)
        finally:
            if started is not None:
                try:
                    stopped = recorder.stop(started)
                    recording = {'path': stopped['path'], 'startedAt': started['startedAt'], 'stoppedAt': stopped['stoppedAt'],
                                 **({'lapse': True} if started.get('lapse') else {}),
                                 **({'error': stopped['error']} if stopped.get('error') else {})}
                except Exception as exc:  # an OBS websocket drop must not leave the scene 'running'
                    recording = {'path': None, 'startedAt': started['startedAt'], 'error': str(exc)}
                self._put(project_id, scene_id, recording=recording)
        if not error and config_fingerprint(game) != git_config:
            error = ('AI가 게임의 git 설정(.git/config 또는 .git/hooks)을 바꿔서 커밋하지 않았어요. '
                     '바뀐 내용을 직접 확인하고 되돌린 뒤 다시 시도해 주세요.')
        return self._settle(project_id, scene_id, game, index, scene, error, result or {}, tests, seconds, cancel)

    def _settle(self, project_id, scene_id, game, index, scene, error, result, tests, seconds, cancel):
        """What follows the tests, for a scene just built and for a kept attempt taken up again (resume): the commit
        and the clip; or, with an error, the attempt kept in git stash and the scene left to check, with what the AI
        said of it so that it can be taken up again without the AI."""
        project = self.studio.store.get(project_id)
        label = f'장면 {index + 1}'
        commit = None
        if not error:
            try:
                commit = commit_all(game, f'AION {label}: {scene.get("title", "")}')
            except Invalid as exc:  # no git identity, a rejecting hook...
                error = 'git 커밋에 실패했어요. ' + str(exc)
        if error:
            kept = kept_note(label, scene)
            try:
                stash = stash_attempt(game, kept)
            except Invalid as exc:  # e.g. another git process holds index.lock: the scene still ends in needs_check
                stash = None
                error += f' 실패한 시도를 git stash에 보관하지 못했어요({exc}). 게임 폴더를 정리한 뒤 다시 시도해 주세요.'
            self._put(project_id, scene_id, status='needs_check', error=error, stash=stash, finishedAt=now(),
                      summary=result.get('summary'), **({'stashNote': kept, 'demoMenu': result.get('demoMenu'),
                                                         'model': result.get('model'), 'demoSeconds': seconds} if stash else {}))
            return 'needs_check'
        # Saved before the clip, so an app closed while filming still knows what to undo.
        record = production_of(self._put(project_id, scene_id, commit=commit))['scenes'][scene_id]
        # Every built scene is filmed, also one that needed no game change, and with previewCheck on (the default)
        # every one stops for the creator's answer, also one whose clip could not be filmed.
        stop = self.settings.get('previewCheck', True)
        fields = {'commit': commit, 'summary': result.get('summary'), 'demoMenu': result.get('demoMenu'),
                  'demoSeconds': seconds,
                  'model': result.get('model'), 'tests': {'passed': tests.get('passed'), 'failed': tests.get('failed')},
                  'note': None, 'status': 'preview' if stop else 'done'}
        try:
            fields.update(self._film(project_id, self._media_root(project), game, index, result.get('demoMenu'),
                                     self._show_ui(project, scene_id), seconds, cancel))
        except (AIError, Invalid, RuntimeError, OSError) as exc:
            fields['previewError'] = str(exc)  # the scene stands; the user can still accept or undo it
        self._put(project_id, scene_id, footage=None if stop else 'use', **fields, finishedAt=now())
        return fields['status']

    def _show_ui(self, project, scene_id):
        """Whether a scene's clip shows the game's own UI: what the creator chose for this scene, else the series'
        way (an action game's health bars and combo counter belong in its clips)."""
        record = production_of(self.studio.store.get(project['id']))['scenes'].get(scene_id) or {}
        if isinstance(record.get('showUi'), bool):
            return record['showUi']
        return bool((self.studio.series.of_project(project) or {}).get('clipUi'))

    def _film(self, project_id, root, game, index, demo_menu, show_ui, seconds, cancel):
        """The scene clip: the game picture running the scene's demo, without the game's own text unless asked for."""
        folder = root / 'Sources' / f'{datetime.now():%Y-%m-%d}-aion-{project_id[:8]}'
        output = folder / f'scene-{index + 1}-preview-{datetime.now():%H%M%S}.mp4'
        folder.mkdir(parents=True, exist_ok=True)
        request = {'scene': '', 'camera': 'game', 'seconds': seconds, 'output': str(output),
                   'demoMenu': demo_menu or '', **({} if show_ui else {'hideUi': True})}
        result = self.tools.wait(str(game), self.tools.submit_capture(str(game), request), timeout=CAPTURE_TIMEOUT,
                                 cancel=cancel)
        asset = register_capture(self.studio.store, project_id, result)
        # The same demo once more, upright, for the Shorts (only a game filmed through the Unity CLI can change shape).
        # It may fail alone: the Shorts then use the wide clip.
        tall = None
        if film_way(str(game)) == 'cli':
            try:
                upright = self.tools.wait(str(game), self.tools.submit_capture(str(game), {
                    **request, 'output': str(output.with_name(output.stem + '-tall.mp4')), 'size': TALL_SIZE}),
                    timeout=CAPTURE_TIMEOUT, cancel=cancel)
                if upright.get('ok') and upright.get('output'):
                    tall = {'path': upright['output'], 'seconds': (upright.get('frames') or 0) / FPS or float(seconds)}
            except (AIError, Invalid, RuntimeError, OSError):
                if cancel is not None and cancel.is_set():
                    raise
        return {'previewAssetId': asset['id'], 'previewError': None, 'showUi': show_ui,
                'clip': {'path': result['output'], 'seconds': (result.get('frames') or 0) / FPS or float(seconds),
                         'demoRan': bool(result.get('demoRan')), 'uiHidden': bool(result.get('uiHidden')),
                         'demoMenu': demo_menu or '', **({'tall': tall} if tall else {})}}

    def reshoot(self, project_id, data):
        """Film a scene's clip again while it waits for the answer: no AI, no tests, no commit. Only whether the
        game's own text is in the picture changes, and the clip in place stays until the new one is complete."""
        if self._python(project_id):
            return self._reshoot_python(project_id, data)
        data = data if isinstance(data, dict) else {}
        scene_id, show_ui = data.get('sceneId'), data.get('showUi') is True
        if self._busy():
            raise Invalid('제작이나 촬영이 진행 중이에요. 끝난 뒤에 다시 찍어 주세요.')
        refuse_while_drafting(self.studio.jobs, project_id)
        project = self.studio.store.get(project_id)
        index = next((i for i, s in enumerate(project['scenes']) if s['id'] == scene_id), None)
        record = production_of(project)['scenes'].get(scene_id) if index is not None else None
        if not record:
            raise Invalid('장면을 찾지 못했어요.')
        if record.get('status') != 'preview':
            raise Invalid('확인을 기다리는 장면만 다시 찍을 수 있어요.')
        game = self._game(project)
        if not self.tools.editor_open(str(game)):
            raise ToolClosed('유니티에서 게임 프로젝트를 열어 주세요.', 'unity_closed')
        root = self._media_root(project)
        # A scene from before clips followed the lines has a demo made for 8 s: filmed longer, it would stand still.
        seconds = record.get('demoSeconds') or SCENE_CLIP_SECONDS
        # A record that lost its demo (a scene taken up again from before demos were kept): the one its commit added.
        menu = record.get('demoMenu') or (added_demo_menu(game, record['commit']) if record.get('commit') else None)

        def run(progress, cancel):
            progress(.2, f'장면 {index + 1} · 장면 영상을 다시 찍어요')
            with self.tools.dialogs(unity_root(game), lambda note: progress(.2, '유니티 대화상자 · ' + note)):
                self._put(project_id, scene_id, demoMenu=menu, **self._film(project_id, root, game, index, menu, show_ui,
                                                                            seconds, cancel))
            return {'sceneId': scene_id}

        return self.studio.jobs.submit('production-reshoot', run, project_id, 'game')

    def resume(self, project_id, data):
        """Take up a scene that stopped although the AI had finished its work (Unity stopped answering, a test run
        that never came back): the attempt kept in git stash goes back onto the game, the app runs the tests, commits
        and films it. No AI runs. Tests that fail keep the attempt again, as before."""
        if self._python(project_id):
            raise Invalid('유니티 게임의 장면만 이어서 확인할 수 있어요.')
        scene_id = (data if isinstance(data, dict) else {}).get('sceneId')
        if self._busy():
            raise Invalid('제작이나 촬영이 진행 중이에요. 끝난 뒤에 다시 해 주세요.')
        refuse_while_drafting(self.studio.jobs, project_id)
        project = self.studio.store.get(project_id)
        index = next((i for i, s in enumerate(project['scenes']) if s['id'] == scene_id), None)
        record = production_of(project)['scenes'].get(scene_id) if index is not None else None
        if not record:
            raise Invalid('장면을 찾지 못했어요.')
        if record.get('status') != 'needs_check' or not record.get('stash'):
            raise Invalid('보관해 둔 시도가 있는 장면만 이어서 확인할 수 있어요.')
        game = self._game(project)
        # The attempt was kept off this very commit; onto anything else it may not fit.
        if not is_clean(game) or head(game) != record.get('checkpoint'):
            raise Invalid('보관한 뒤에 게임이 바뀌어서 이어서 확인할 수 없어요. [다시 시도]로 다시 만들어 주세요.')
        if not self.tools.editor_open(str(game)):
            raise ToolClosed('유니티에서 게임 프로젝트를 열어 주세요.', 'unity_closed')
        scene, label = project['scenes'][index], f'장면 {index + 1}'
        seconds = record.get('demoSeconds') or self.studio.assembly.capture_seconds(project, scene_id)

        def run(progress, cancel):
            progress(.2, f'{label} · 보관해 둔 시도를 게임에 다시 얹어요')
            with self.tools.dialogs(unity_root(game), lambda note: progress(.5, '유니티 대화상자 · ' + note)):
                restore_attempt(game, record.get('stashNote') or kept_note(label, scene))
                self._put(project_id, scene_id, stash=None)
                # A record from before the demo was kept with the attempt: the demo is the menu the attempt adds.
                result = {'summary': record.get('summary'), 'model': record.get('model'),
                          'demoMenu': record.get('demoMenu') or added_demo_menu(game)}
                tests, error = {}, None
                try:
                    progress(.4, f'{label} · 딸깍 PD가 유니티 테스트를 돌려요')
                    tests = self.tools.wait(str(game), self.tools.submit_tests(str(game)), timeout=TESTS_TIMEOUT, cancel=cancel)
                    if not (tests.get('ok') and (tests.get('passed') or 0) > 0):
                        error = '이어서 확인했지만 테스트를 통과하지 못했어요. ' + (
                            '\n'.join(x for x in (tests.get('error'), tests.get('failures')) if x) or '실행된 테스트가 0개예요.')
                except Exception as exc:  # as in a build: whatever went wrong, the attempt is kept again
                    error = str(exc)
                progress(.7, f'{label} · ' + ('시도를 다시 보관해요' if error else '장면 영상을 찍어요'))
                status = self._settle(project_id, scene_id, game, index, scene, error, result, tests, seconds, cancel)
            if status != 'needs_check':
                self._put(project_id, scene_id, error=None, errorCode=None, stashNote=None)
            return {'sceneId': scene_id, 'status': status}

        return self.studio.jobs.submit('production-resume', run, project_id, 'game')

    def decide(self, project_id, data):
        if self._python(project_id):
            return self._decide_python(project_id, data)
        scene_id, decision, note = data.get('sceneId'), data.get('decision'), data.get('note') or ''
        if decision not in DECISIONS:
            raise Invalid('이대로 쓰기·다시 만들기·되돌리기 중에서 골라 주세요.')
        if not isinstance(note, str) or len(note) > 300:
            raise Invalid('다시 만들기 요청은 300자 안으로 써 주세요.')
        if self._busy():
            raise Invalid('제작이 진행 중이에요. 끝난 뒤에 정해 주세요.')
        project = self.studio.store.get(project_id)
        record = production_of(project)['scenes'].get(scene_id)
        if not record:
            raise Invalid('장면을 찾지 못했어요.')
        if decision == 'accept':
            if record.get('status') != 'preview':
                raise Invalid('확인을 기다리는 장면만 받아들일 수 있어요.')
            accepted = self._put(project_id, scene_id, footage='use', status='done')
            # A clip without the game's text also goes up on the home TV: a copy, and a failure there changes nothing here.
            clip, series = record.get('clip') or {}, self.studio.series.of_project(project)
            if series and clip.get('uiHidden'):
                self.studio.home.adopt(series['id'], clip.get('path'), clip.get('demoMenu'))
            return accepted
        if record.get('status') not in ('preview', 'done', 'needs_check'):
            raise Invalid('이 장면은 지금 되돌릴 수 없어요.')
        undo = None
        if record.get('commit'):
            game = self._game(project)
            # Later scenes build on this one, so only the latest change can be undone cleanly.
            if head(game) != record['commit']:
                raise Invalid('뒤 장면이 이미 게임을 바꿨어요. 가장 최근 장면부터 되돌려 주세요.')
            if not is_clean(game):
                raise Invalid('게임 프로젝트에 커밋하지 않은 변경이 있어요. 정리한 뒤 다시 해 주세요.')
            undo = revert(game, record['commit'])
        if decision == 'redo':
            return self._put(project_id, scene_id, footage='drop', status='waiting', commit=None, revertCommit=undo,
                             clip=None, note=note.strip())
        return self._put(project_id, scene_id, footage='drop', status='reverted', commit=None, revertCommit=undo, clip=None)

    # The Python series (design 7.5): the chosen AI writes the whole game.py, the runner checks and films it. Kept
    # versions take the place of git: 'version' is the file kept before the scene, 'commit' the file's change id.

    def _game_folder(self, project):
        return game_folder(self.studio.root, self.studio.series.of_project(project)['id'])

    def _start_python(self, project_id):
        project = self.studio.store.get(project_id)
        if not episode_of(project)['confirmedAt']:
            raise Invalid('대본·화면을 확정해야 제작을 시작할 수 있어요.')
        if self._busy():
            raise Invalid('제작이 이미 진행 중이에요. 다른 편의 제작이라도 끝난 뒤에 시작해 주세요.')
        refuse_while_drafting(self.studio.jobs, project_id)
        folder = self._game_folder(project)
        current = {s['id'] for s in project['scenes']}
        records = {sid: r for sid, r in production_of(project)['scenes'].items() if sid in current}
        for scene_id, record in records.items():
            if record.get('status') != 'running':
                continue
            # The app closed mid-scene: the game goes back to the file kept before the scene, unless a change made
            # after this scene's own (another id) is in the file now. An unchecked file (no id yet) also goes back.
            if 'version' in record and record.get('commit') in (None, change_id(folder)):
                try:
                    restore_version(folder, record['version'])
                    drop_summary(folder, f'{project_id}/{scene_id}')
                except (Invalid, OSError):
                    pass  # the kept file is gone: the scene is still shown as interrupted and built again
            self._put(project_id, scene_id, status='interrupted')
            record['status'] = 'interrupted'
        if any(r.get('status') == 'preview' for r in records.values()):
            raise Invalid('장면 영상을 먼저 확인해 주세요. [이대로 쓰고 다음 장면]·[다시 만들기]·[되돌리기] 중 하나를 골라요.')
        ids = [s['id'] for s in project['scenes']
               if needs_build(s) and records.get(s['id'], {}).get('status', 'waiting') in OPEN_STATES]
        if not ids:
            raise Invalid('AI가 고칠 장면이 남아 있지 않아요.')
        chosen = ai_router.choose(self.studio, 'game')  # no AI, or one found logged out: refused (AIError)

        def run(progress, cancel):
            built = 0
            for scene_id in ids:
                self.studio.check_cancel(cancel)
                built += 1
                if self._build_python(project_id, scene_id, folder, chosen, progress, cancel) != 'done':
                    break
            return {'scenes': built}

        return self.studio.jobs.submit('production-start', run, project_id, 'game')

    def _build_python(self, project_id, scene_id, folder, chosen, progress, cancel):
        project = self.studio.store.get(project_id)
        index, scene = next((i, s) for i, s in enumerate(project['scenes']) if s['id'] == scene_id)
        label = f'장면 {index + 1}'
        note = production_of(project)['scenes'].get(scene_id, {}).get('note') or ''
        seconds = self.studio.assembly.capture_seconds(project, scene_id)
        version = keep_version(folder)
        self._put(project_id, scene_id, status='running', version=version, commit=None, attempts=0, error=None, detail=None,
                  errorCode=None, summary=None, previewAssetId=None, previewError=None, clip=None, startedAt=now(),
                  finishedAt=None)
        series = self.studio.series.of_project(project) or {}
        payload = scene_payload(project, scene_id, seconds)
        asked = {**payload, 'creatorWish': note} if note else payload
        code, failure, game = read_game(folder), '', None
        try:
            for attempt in (1, 2):
                self._put(project_id, scene_id, attempts=attempt)
                progress(.3, f'{label} · {chosen["label"]}가 게임을 만드는 중…')
                prompt = game_prompt(series=series, scene=asked, seconds=seconds, code=code, summaries=summaries(folder),
                                     failure=failure)
                text = ai_router.run(self.studio, 'game', prompt, output='text', cancel=cancel, timeout=GAME_AI_TIMEOUT,
                                     progress=lambda _, message: progress(.3, f'{label} · {message}'))
                try:
                    game = validated_game(text, f'{label}: {scene.get("title", "")}')
                except Invalid as exc:
                    failure, game = str(exc), None
                    continue
                code = game['code']  # a failed file is what the second try starts from
                reasons = check_source(code)
                if reasons:  # never written: the refused code does not reach the game folder
                    failure, game = 'The safety check refused the code, so it was not run:\n' + '\n'.join(reasons), None
                    continue
                write_game(folder, code)
                progress(.6, '게임을 돌려 보는 중…')
                result = self.tools.py_check(folder, payload, seconds, seed=index + 1, cancel=cancel)
                self.studio.check_cancel(cancel)
                if result.get('ok'):
                    break
                failure, game = run_failure(result), None
            if game is None:
                raise RuntimeError(failure)
        except Exception as exc:  # an AI error, two failed tries, a cancel: the file kept before the scene comes back
            restore_note = None  # kept in detail whatever stopped the scene: the file may not be the one kept before it
            try:
                restore_version(folder, version)
            except (Invalid, OSError) as restore_error:
                restore_note = f'(The game file kept before this scene could not be put back: {restore_error})'
            detail = str(exc) + (f'\n{restore_note}' if restore_note else '')
            if cancel.is_set() or (isinstance(exc, AIError) and exc.code == 'cancelled'):
                # The user's ■ 멈추기: no error to show; the job runner records the job as cancelled.
                self._put(project_id, scene_id, status='interrupted', error=None, detail=restore_note, errorCode=None,
                          finishedAt=now())
                raise
            if isinstance(exc, AIError):  # logged out, a usage limit, a rejected model...: the AI's own sentence
                error = f'게임이 길어져서 {chosen["label"]}로는 더 만들 수 없어요. 설정에서 게임 만들기 AI를 바꿔 주세요.' \
                    if exc.code == 'too_long' else str(exc)
                self._put(project_id, scene_id, status='needs_check', error=error, errorCode=exc.code, detail=restore_note,
                          finishedAt=now())
                return 'needs_check'
            self._put(project_id, scene_id, status='needs_check', error=FAILED, detail=detail, errorCode=None, finishedAt=now())
            return 'needs_check'
        commit = change_id(folder)
        add_summary(folder, f'{project_id}/{scene_id}', game['summary'])
        # Saved before the clip, so an app closed while filming still knows what to undo.
        self._put(project_id, scene_id, commit=commit, summary=game['summary'])
        stop = self.settings.get('previewCheck', True)
        fields = {'commit': commit, 'summary': game['summary'], 'demoSeconds': seconds, 'note': None,
                  'status': 'preview' if stop else 'done'}
        progress(.8, '찍는 중…')
        try:
            fields.update(self._film_python(project_id, project, folder, index, payload, seconds, cancel))
        except (Invalid, RuntimeError, OSError) as exc:
            # The scene stands and waits, whatever previewCheck says: it can be filmed again, accepted or undone.
            fields.update(previewError=FAILED, detail=str(exc), status='preview')
            stop = True
        self._put(project_id, scene_id, footage=None if stop else 'use', **fields, finishedAt=now())
        return fields['status']

    def _film_python(self, project_id, project, folder, index, payload, seconds, cancel):
        """The scene clip: the runner films the game's demo frame by frame, so it is the same on any PC."""
        out = self._media_root(project) / 'Sources' / f'{datetime.now():%Y-%m-%d}-aion-{project_id[:8]}'
        output = out / f'scene-{index + 1}-preview-{datetime.now():%H%M%S}.mp4'
        result = self.tools.py_film(folder, output, self.studio.media.ffmpeg, scene=payload, seconds=seconds, seed=index + 1,
                                    cancel=cancel)
        if not result.get('ok'):
            raise RuntimeError(run_failure(result))
        asset = register_capture(self.studio.store, project_id, result)
        # The result's seconds is the runner's wall-clock time; the clip's length is its frame count.
        return {'previewAssetId': asset['id'], 'previewError': None, 'showUi': True,
                'clip': {'path': result['output'], 'seconds': (result.get('frames') or 0) / FPS or float(seconds),
                         'demoRan': True, 'uiHidden': False, 'demoMenu': ''}}

    def _reshoot_python(self, project_id, data):
        """Film a waiting scene's clip again: no AI, the same file and scene give the same clip."""
        data = data if isinstance(data, dict) else {}
        scene_id = data.get('sceneId')
        if self._busy():
            raise Invalid('제작이나 촬영이 진행 중이에요. 끝난 뒤에 다시 찍어 주세요.')
        refuse_while_drafting(self.studio.jobs, project_id)
        project = self.studio.store.get(project_id)
        index = next((i for i, s in enumerate(project['scenes']) if s['id'] == scene_id), None)
        record = production_of(project)['scenes'].get(scene_id) if index is not None else None
        if not record:
            raise Invalid('장면을 찾지 못했어요.')
        if record.get('status') != 'preview':
            raise Invalid('확인을 기다리는 장면만 다시 찍을 수 있어요.')
        folder = self._game_folder(project)
        seconds = record.get('demoSeconds') or SCENE_CLIP_SECONDS
        payload = scene_payload(project, scene_id, seconds)

        def run(progress, cancel):
            progress(.2, f'장면 {index + 1} · 장면 영상을 다시 찍어요')
            self._put(project_id, scene_id, **self._film_python(project_id, project, folder, index, payload, seconds, cancel))
            return {'sceneId': scene_id}

        return self.studio.jobs.submit('production-reshoot', run, project_id, 'game')

    def _decide_python(self, project_id, data):
        scene_id, decision, note = data.get('sceneId'), data.get('decision'), data.get('note') or ''
        if decision not in DECISIONS:
            raise Invalid('이대로 쓰기·다시 만들기·되돌리기 중에서 골라 주세요.')
        if not isinstance(note, str) or len(note) > 300:
            raise Invalid('다시 만들기 요청은 300자 안으로 써 주세요.')
        if self._busy():
            raise Invalid('제작이 진행 중이에요. 끝난 뒤에 정해 주세요.')
        project = self.studio.store.get(project_id)
        record = production_of(project)['scenes'].get(scene_id)
        if not record:
            raise Invalid('장면을 찾지 못했어요.')
        if decision == 'accept':
            if record.get('status') != 'preview':
                raise Invalid('확인을 기다리는 장면만 받아들일 수 있어요.')
            accepted = self._put(project_id, scene_id, footage='use', status='done')
            # A Python game has no text layer to hide, so every accepted clip goes up on the home TV (a copy).
            clip, series = record.get('clip') or {}, self.studio.series.of_project(project)
            if series and clip.get('path'):
                self.studio.home.adopt(series['id'], clip['path'], '')
            return accepted
        if record.get('status') not in ('preview', 'done', 'needs_check'):
            raise Invalid('이 장면은 지금 되돌릴 수 없어요.')
        if record.get('commit'):
            folder = self._game_folder(project)
            # Later scenes build on this one, so only the latest change can be undone cleanly.
            if change_id(folder) != record['commit']:
                raise Invalid('뒤 장면이 이미 게임을 바꿨어요. 가장 최근 장면부터 되돌려 주세요.')
            try:
                restore_version(folder, record.get('version'))
            except FileNotFoundError:  # the kept file was pruned or deleted: nothing has changed yet
                raise Invalid('이전 게임 파일을 찾지 못했어요.') from None
            drop_summary(folder, f'{project_id}/{scene_id}')
        if decision == 'redo':
            return self._put(project_id, scene_id, footage='drop', status='waiting', commit=None, clip=None, note=note.strip())
        return self._put(project_id, scene_id, footage='drop', status='reverted', commit=None, clip=None)


RUN_ERRORS = {'crashed': 'The game raised an error while it ran.', 'still': 'The picture stood still.',
              'contract': 'The game does not keep the shape of game.py.', 'refused': 'The safety check refused the code.',
              'timeout': 'The run did not finish in time; look for an endless loop.',
              'cancelled': 'The run was cancelled.', 'ffmpeg': 'The video could not be written.'}


def run_failure(result):
    """The runner's failure in English for the game AI (and the scene's detail): kind, still seconds, the detail."""
    error = result.get('error') or 'failed'
    text = RUN_ERRORS.get(error, f'The run failed ({error}).')
    if result.get('still'):
        text += ' Still seconds: ' + ', '.join(str(s) for s in result['still']) + '.'
    detail = (result.get('detail') or '').strip()
    return text + ('\n' + detail[-RUN_DETAIL:] if detail else '')
