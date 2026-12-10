"""One episode's planning flow: topic cards, story recipe, script-and-screen draft, confirmation."""
import copy
import json
import time
from datetime import datetime

from . import ai_router, gamekit
from .ai_router import JOB_PARTS
from .episode_prompts import (LENGTHS_OF_VIDEO, build_film, draft_prompt, game_mode, recipe_prompt, sources_for, topic_prompt,
                              validated_draft, validated_recipe_suggestion, validated_topics)
from .capture import unity_project_open, unity_root
from .materials import for_prompt
from .production import build_board, needs_game, process_running, python_readiness, readiness, scene_time
from .pygame_game import game_folder, game_title, read_game, summaries
from .recipe import default_recipe, load_library, validate_recipe
from .series import describe, series_context
from .series_store import game_kind
from .store import DEFAULT_EPISODE, DEFAULT_SCENE, Conflict, Invalid, now, uid

JOBS = ('topic-suggest', 'recipe-suggest', 'episode-draft')
# Reasoning effort per task: ai_router.AUTO_EFFORT (by JOB_PARTS), unless the AI choice sets one.
ACTIONS = ('topic-apply', 'recipe-apply', 'episode-confirm')
TOPIC_MATERIALS = 20
DRAFTING = '줄거리를 받는 중이에요. 끝난 뒤에 다시 해 주세요.'
SCENE_TIME_KEPT = 60          # seconds the scene times are kept before every episode is read again
SCENE_TIME_COUNT = 10         # the latest finished scenes that make the range
SCENE_SECONDS = (20, 3 * 3600)  # shorter or longer than this was not a normal run (a crash, a night left open)


def refuse_while_drafting(jobs, project_id):
    """A draft on its way replaces every scene when it arrives: game work, paid voices or a confirmation started now
    would belong to scenes that are about to go."""
    if any(j['kind'] == 'episode-draft' for j in jobs.active_in_project(project_id)):
        raise Invalid(DRAFTING)


def episode_of(project):
    return {**copy.deepcopy(DEFAULT_EPISODE), **copy.deepcopy(project.get('episode') or {})}


def _topic(episode, data):
    """The topic a creator typed ({'custom': text}) or picked from the cards ({'candidateId': id})."""
    if not isinstance(data, dict):
        raise Invalid('주제를 다시 골라 주세요.')
    custom = data.get('custom')
    if custom is not None:
        if not isinstance(custom, str) or not 1 <= len(custom.strip()) <= 120:
            raise Invalid('주제는 1~120자로 써 주세요.')
        return {'id': uid(), 'title': custom.strip(), 'logline': '', 'workload': None, 'custom': True}
    topic = next((t for t in episode['topicCandidates'] if t['id'] == data.get('candidateId')), None)
    if not topic:
        raise Invalid('주제 카드를 다시 골라 주세요.')
    return copy.deepcopy(topic)


def _retitle(project, episode, topic):
    """An episode still named by the flow takes its topic's title, so the episode list tells them apart."""
    if project.get('title') in ('새 편', (episode.get('topic') or {}).get('title')):
        project['title'] = topic['title'][:160]


def _same(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


class EpisodeService:
    def __init__(self, studio):
        self.studio = studio
        # A new topic or mood riding on a running redraft, by project: written with the new scenes, never before.
        self._carry = {}
        # Scene times by game kind: (read at, value). The board asks every 4 s while it waits for Unity or OBS.
        self._scene_times = {}
        self.clock = time.monotonic

    def draft_state(self, project_id):
        """The draft job running for this episode and the topic it will bring, for a screen that was opened later;
        and why the last draft failed, for as long as that is news (no newer draft, the episode not changed since).
        Reading starts nothing."""
        project = self.studio.store.get(project_id)
        job = next((j for j in self.studio.jobs.active_in_project(project_id) if j['kind'] == 'episode-draft'), None)
        topic = (self._carry.get(project_id) or {}).get('topic') if job else None
        last = None if job else self.studio.jobs.latest(project_id, 'episode-draft')
        # Both times are UTC ISO strings written by store.now(), so they compare as text.
        failed = last and last['status'] == 'failed' and last['updatedAt'] >= project['updatedAt']
        return {'job': job, 'topic': {'title': topic['title']} if topic else None,
                'error': (last.get('error') or None) if failed else None}

    def library(self):
        return load_library()

    def _episodes(self, series, skip=None):
        """Topics of this series' other episodes, newest first, so the AI does not suggest them again."""
        default = self.studio.series.state()['defaultId']
        return [p['episode']['topic'] for p in self.studio.store.list()
                if (p.get('seriesId') or default) == series['id'] and p['id'] != skip and (p.get('episode') or {}).get('topic')]

    def context(self, project=None):
        """The series of this episode (or the active series): description, style, materials and, for a game series,
        the game. Before any series exists, the old global settings stand in (episodes made before series)."""
        series = self.studio.series.of_project(project) if project is not None else self.studio.series.active()
        if series is None:
            settings = self.studio.settings
            return series_context(settings.get('gameProjectPath'), settings.get('styleDocPath'))
        context = describe(series, self.studio.materials.summary(series), self._episodes(series, (project or {}).get('id')))
        if game_kind(series) == 'python':
            # The game is one file the AI writes: its title and the changes earlier scenes made stand for the status.
            folder = game_folder(self.studio.root, series['id'])
            title = game_title(read_game(folder))
            context['game'] = {'path': '', 'status': f'Game title: {title}' if title else 'No game file yet: the first scene writes it.',
                               'recentCommits': summaries(folder)}
        elif series.get('gameProjectPath'):
            kit = gamekit.summary(self.studio, series)
            if kit:
                context['kit'] = kit
        return context

    def production(self, project_id):
        project = self.studio.store.get(project_id)
        if not episode_of(project)['confirmedAt']:
            raise Invalid('대본·화면을 확정하면 제작 보드가 열려요.')
        series = self.studio.series.of_project(project)
        kind = game_kind(series)
        if kind == 'python':
            return {'board': build_board(project, self.studio.creator_of(project)), 'readiness': python_readiness(self.studio),
                    'gameMode': True, 'gameKind': 'python', 'materials': self.studio.materials.summary(series),
                    'job': self.studio.build.active_job(project_id), 'sceneTime': self.scene_time(kind)}
        game = self.studio.series_setting(project, 'gameProjectPath')
        rows = []
        # Readiness of Unity, OBS, Claude Code and git only matters to a series built around a game.
        if game or any(needs_game(s) for s in project['scenes']):
            editor_open = bool(game) and unity_project_open(unity_root(game))
            rows = readiness(ai_router.readiness_row(self.studio), editor_open, process_running('obs64.exe'),
                             self.context(project), obs_scene=bool(self.studio.series_setting(project, 'obsScene')))
        return {'board': build_board(project, self.studio.creator_of(project)), 'readiness': rows,
                'gameMode': bool(game), 'materials': self.studio.materials.summary(series),
                'job': self.studio.build.active_job(project_id), 'sceneTime': self.scene_time(kind)}

    def scene_time(self, kind):
        """How long scenes of this game kind took on this PC (production.scene_time), kept for a minute."""
        at = self.clock()
        kept = self._scene_times.get(kind)
        if kept and at - kept[0] < SCENE_TIME_KEPT:
            return kept[1]
        value = scene_time(self._scene_seconds(kind))
        self._scene_times[kind] = (at, value)
        return value

    def _scene_seconds(self, kind):
        """Seconds of the latest finished scenes (preview or done) in every episode of a series of this kind."""
        finished = []
        for summary in self.studio.store.list():
            try:
                project = self.studio.store.get(summary['id'])
            except Invalid:
                continue
            if game_kind(self.studio.series.of_project(project)) != kind:
                continue
            for record in (((project.get('production') or {}).get('scenes')) or {}).values():
                if not isinstance(record, dict) or record.get('status') not in ('preview', 'done'):
                    continue
                try:
                    began = datetime.fromisoformat(record['startedAt'])
                    ended = datetime.fromisoformat(record['finishedAt'])
                    seconds = (ended - began).total_seconds()
                except (KeyError, TypeError, ValueError):
                    continue
                if SCENE_SECONDS[0] <= seconds <= SCENE_SECONDS[1]:
                    finished.append((ended.timestamp(), seconds))
        finished.sort(key=lambda item: item[0], reverse=True)
        return [seconds for _, seconds in finished[:SCENE_TIME_COUNT]]

    def _set(self, project_id, change):
        def apply(project):
            episode = episode_of(project)
            change(project, episode)
            project['episode'] = episode
        return self.studio.store.mutate(project_id, apply)

    def _materials(self, project, limit=None):
        """The series' newest materials (video and photo lengths probed) for a prompt; [] without a folder."""
        series = self.studio.series.of_project(project)
        if not self.studio.materials.folder_of(series):
            return []
        try:
            items = self.studio.materials.items(series)['items']
        except Invalid:
            return []  # an unplugged USB stick must not stop the AI; the series screen shows the warning
        return items[:limit] if limit else items

    def _mood(self, project):
        """The mood of an episode that has none (8.1): the one of the series' most recently touched other episode,
        or the "development achievement" preset."""
        series = self.studio.series.of_project(project)
        default = self.studio.series.state()['defaultId']
        for other in self.studio.store.list():  # newest first
            if other['id'] != project['id'] and other['episode']['recipe'] \
                    and (other.get('seriesId') or default) == (series or {}).get('id'):
                return copy.deepcopy(self.studio.store.get(other['id'])['episode']['recipe'])
        return default_recipe(self.library())

    def start(self, project_id, action, data):
        if action not in JOBS:
            raise Invalid('지원하지 않는 작업입니다.')
        # No AI chosen, or the chosen one found logged out by its last check: refused before anything is written.
        ai_router.choose(self.studio, JOB_PARTS[action])
        snapshot = self.studio.store.get(project_id)
        episode = episode_of(snapshot)
        note, carry, length = '', {}, 'short'
        if action == 'episode-draft':
            # A redraft may bring a new topic or mood (8.3). They are checked now and written only when the new
            # scenes arrive: a refused, failed or cancelled redraft must leave a finished episode as it was.
            if data.get('topic') is not None:
                carry['topic'] = _topic(episode, data['topic'])
            if data.get('recipe') is not None:
                carry['recipe'] = validate_recipe(data['recipe'], self.library())
        if action in ('recipe-suggest', 'episode-draft') and not (episode['topic'] or carry.get('topic')):
            raise Invalid('먼저 주제를 골라 주세요.')
        if action == 'episode-draft':
            note = data.get('note') or ''
            if not isinstance(note, str) or len(note.strip()) > 200:
                raise Invalid('바라는 점은 200자 안쪽으로 써 주세요.')
            note = note.strip()
            # How long the video is: asked on the topic screen and kept with the episode, so 다시 받기 keeps it.
            length = data.get('length') or episode.get('length') or 'short'
            if length not in LENGTHS_OF_VIDEO:
                raise Invalid('영상 길이를 다시 골라 주세요.')
            if snapshot['scenes'] and data.get('replace') is not True:
                raise Invalid('이미 장면이 있어요. 새 초안으로 바꾸려면 바꾸기를 확인해 주세요.')
            if snapshot['scenes']:
                # A new draft gives every scene a new id: work in flight would land on scenes that no longer exist.
                if any(j['kind'] != 'episode-draft' for j in self.studio.jobs.active_in_project(project_id)):
                    raise Invalid('제작·목소리·렌더 같은 다른 작업이 끝난 뒤에 초안을 다시 받아 주세요.')
                records = ((snapshot.get('production') or {}).get('scenes')) or {}
                if any(r.get('status') == 'preview' or (r.get('status') == 'running' and r.get('commit'))
                       for sid, r in records.items() if any(s['id'] == sid for s in snapshot['scenes'])):
                    raise Invalid('제작 화면에서 장면 영상을 먼저 정해 주세요([이대로 쓰고 다음 장면]·[다시 만들기]·[되돌리기]). '
                                  '새 초안으로 바꾸면 그 게임 변경을 정할 곳이 없어져요.')
        if action == 'episode-draft' and not (episode['recipe'] or carry.get('recipe')):
            # Nobody is asked for a mood before the first draft (8.1); it is saved so the mood screen shows it.
            mood = self._mood(snapshot)
            snapshot = self._set(project_id, lambda project, ep: ep.update(recipe=ep['recipe'] or mood))
            episode = episode_of(snapshot)
        library, context = self.library(), self.context(snapshot)

        def ask(prompt, progress, cancel):
            return ai_router.run(self.studio, JOB_PARTS[action], prompt, progress=progress, cancel=cancel)

        def run(progress, cancel):
            if action == 'topic-suggest':
                recent = [{'name': m['relative'], 'kind': m['kind']} for m in self._materials(snapshot, TOPIC_MATERIALS)]
                topics = validated_topics(ask(topic_prompt(context, materials=recent), progress, cancel))
                self.studio.check_cancel(cancel)
                self._set(project_id, lambda project, ep: ep.update(topicCandidates=topics))
                return {'count': len(topics)}
            if action == 'recipe-suggest':
                suggestion = validated_recipe_suggestion(ask(recipe_prompt(episode['topic'], library, context), progress, cancel), library)
                self.studio.check_cancel(cancel)
                def keep(project, ep):
                    if not _same(ep['topic'], episode['topic']):
                        raise Conflict('추천하는 동안 주제가 바뀌었어요. 새 주제로 다시 추천받아 주세요.')
                    ep['recipeSuggestion'] = suggestion
                self._set(project_id, keep)
                return {'recipe': suggestion}
            try:
                return draft_job(progress, cancel)
            finally:
                self._carry.pop(project_id, None)

        def draft_job(progress, cancel):
            listed, ids = for_prompt(self._materials(snapshot))
            # The script's AI speaker is the AI that builds the game ("[Claude]", "[Codex]", "[Gemini]").
            builder = ai_router.SPEAKERS.get(ai_router.resolve(ai_router.effective(self.studio), 'game')['ai'], 'Claude')
            prompt = draft_prompt(carry.get('topic') or episode['topic'], carry.get('recipe') or episode['recipe'],
                                  library, context, listed, note, builder, length)
            draft = validated_draft(ask(prompt, progress, cancel), sources_for(context), ids, trim=game_mode(context),
                                    build=build_film(context))
            self.studio.check_cancel(cancel)
            scenes = [{**copy.deepcopy(DEFAULT_SCENE), **scene} for scene in draft['scenes']]
            def replace(project, ep):
                if not _same(ep['topic'], episode['topic']) or not _same(ep['recipe'], episode['recipe']) \
                        or not _same(project['scenes'], snapshot['scenes']):
                    raise Conflict('초안을 만드는 동안 주제·레시피·장면이 바뀌었어요. 다시 초안을 받아 주세요.')
                project['scenes'] = scenes
                # Files the AI matched from the materials folder start on their cuts (new ids: nothing to overwrite).
                cuts = project.setdefault('footage', {}).setdefault('cuts', {})
                for cut_id, material in draft['materials'].items():
                    cuts[cut_id] = {'source': 'file', 'path': material['path'], 'media': material['kind'],
                                    'duration': material.get('duration'), 'via': 'ai', 'at': now()}
                if 'topic' in carry:
                    _retitle(project, ep, carry['topic'])
                    ep.update(topic=copy.deepcopy(carry['topic']), recipeSuggestion=None)
                if 'recipe' in carry:
                    ep['recipe'] = copy.deepcopy(carry['recipe'])
                # draftedAt: these scenes came from a draft, so an untouched outline may be replaced without asking.
                ep.update(flow=draft['flow'], confirmedAt=None, draftedAt=now(), length=length)
                ep.pop('linesEditedAt', None)       # the edited lines went with the old scenes
                ep.pop('needs', None)               # and so did what those scenes needed (needs.py)
            self._set(project_id, replace)
            return {'scenes': len(scenes), 'materials': len(draft['materials'])}

        # A draft already running keeps what it carries: the submit below refuses this second one.
        mine = bool(carry) and not any(j['kind'] == action for j in self.studio.jobs.active_in_project(project_id))
        if mine:
            self._carry[project_id] = carry
        try:
            return self.studio.jobs.submit(action, run, project_id, 'episode')
        except Exception:
            if mine:
                self._carry.pop(project_id, None)
            raise

    def apply(self, project_id, action, data):
        if action not in ACTIONS:
            raise Invalid('지원하지 않는 작업입니다.')
        if action == 'topic-apply':
            def choose(project, ep):
                topic = _topic(ep, data)
                _retitle(project, ep, topic)
                ep.update(topic=topic, recipeSuggestion=None, confirmedAt=None)
            return self._set(project_id, choose)
        if action == 'recipe-apply':
            recipe = validate_recipe(data.get('recipe'), self.library())
            return self._set(project_id, lambda project, ep: ep.update(recipe=recipe, confirmedAt=None))
        def confirm(project, ep):
            missing = [name for name, ok in (('주제', ep['topic']), ('레시피', ep['recipe']), ('장면', project['scenes']))
                       if not ok]
            if project['scenes'] and any(not scene.get('cuts') for scene in project['scenes']):
                missing.append('컷이 없는 장면의 컷')
            if missing:
                raise Invalid('확정하려면 ' + ', '.join(missing) + '이(가) 필요해요.')
            ep['confirmedAt'] = now()
        refuse_while_drafting(self.studio.jobs, project_id)
        return self._set(project_id, confirm)
