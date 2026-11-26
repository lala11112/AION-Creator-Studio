"""One episode's planning flow: topic cards, story recipe, script-and-screen draft, confirmation."""
import copy
import json

from .episode_prompts import (draft_prompt, recipe_prompt, topic_prompt, validated_draft,
                              validated_recipe_suggestion, validated_topics)
from .capture import unity_project_open, unity_root
from .production import build_board, process_running, readiness
from .recipe import load_library, validate_recipe
from .series import series_context
from .store import DEFAULT_EPISODE, DEFAULT_SCENE, Conflict, Invalid, now, uid
from .subscriptions import CLAUDE_EXE

JOBS = ('topic-suggest', 'recipe-suggest', 'episode-draft')
# Reasoning effort per task. Measured 2026-11-02 on gpt-6.1-sol: topic cards took 141 s at the Codex default (max)
# and 34 s at medium with cards of the same quality; the draft is the creative work, so it keeps more thinking.
EFFORT = {'topic-suggest': 'medium', 'recipe-suggest': 'medium', 'episode-draft': 'high'}
ACTIONS = ('topic-apply', 'recipe-apply', 'episode-confirm')


def episode_of(project):
    return {**copy.deepcopy(DEFAULT_EPISODE), **copy.deepcopy(project.get('episode') or {})}


def _same(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


class EpisodeService:
    def __init__(self, studio):
        self.studio = studio

    def library(self):
        return load_library()

    def context(self):
        settings = self.studio.settings
        return series_context(settings.get('gameProjectPath'), settings.get('styleDocPath'))

    def production(self, project_id):
        project = self.studio.store.get(project_id)
        if not episode_of(project)['confirmedAt']:
            raise Invalid('대본·화면을 확정하면 제작 보드가 열려요.')
        game = self.studio.settings.get('gameProjectPath')
        editor_open = bool(game) and unity_project_open(unity_root(game))
        return {'board': build_board(project),
                'readiness': readiness(CLAUDE_EXE.is_file(), editor_open,
                                       process_running('obs64.exe'), self.context()),
                'job': self.studio.build.active_job(project_id)}

    def _set(self, project_id, change):
        def apply(project):
            episode = episode_of(project)
            change(project, episode)
            project['episode'] = episode
        return self.studio.store.mutate(project_id, apply)

    def start(self, project_id, action, data):
        if action not in JOBS:
            raise Invalid('지원하지 않는 작업입니다.')
        snapshot = self.studio.store.get(project_id)
        episode = episode_of(snapshot)
        if action in ('recipe-suggest', 'episode-draft') and not episode['topic']:
            raise Invalid('먼저 주제를 골라 주세요.')
        if action == 'episode-draft':
            if not episode['recipe']:
                raise Invalid('먼저 이야기 레시피를 정해 주세요.')
            if snapshot['scenes'] and data.get('replace') is not True:
                raise Invalid('이미 장면이 있어요. 새 초안으로 바꾸려면 바꾸기를 확인해 주세요.')
            if snapshot['scenes']:
                # A new draft gives every scene a new id: work in flight would land on scenes that no longer exist.
                if any(j['kind'] != 'episode-draft' for j in self.studio.jobs.active_in_project(project_id)):
                    raise Invalid('제작·목소리·렌더 같은 다른 작업이 끝난 뒤에 초안을 다시 받아 주세요.')
                records = ((snapshot.get('production') or {}).get('scenes')) or {}
                if any(r.get('status') == 'preview' or (r.get('status') == 'running' and r.get('commit'))
                       for sid, r in records.items() if any(s['id'] == sid for s in snapshot['scenes'])):
                    raise Invalid('제작 보드에서 미리보기를 먼저 정해 주세요([이대로 찍기]·[다시 만들기]·[되돌리기]). '
                                  '새 초안으로 바꾸면 그 게임 변경을 정할 곳이 없어져요.')
        ai, library, context = self.studio.ai, self.library(), self.context()

        def run(progress, cancel):
            if action == 'topic-suggest':
                topics = validated_topics(ai.structured(topic_prompt(context), progress, cancel, EFFORT[action]))
                self.studio.check_cancel(cancel)
                self._set(project_id, lambda project, ep: ep.update(topicCandidates=topics))
                return {'count': len(topics)}
            if action == 'recipe-suggest':
                suggestion = validated_recipe_suggestion(ai.structured(recipe_prompt(episode['topic'], library, context), progress, cancel, EFFORT[action]), library)
                self.studio.check_cancel(cancel)
                def keep(project, ep):
                    if not _same(ep['topic'], episode['topic']):
                        raise Conflict('추천하는 동안 주제가 바뀌었어요. 새 주제로 다시 추천받아 주세요.')
                    ep['recipeSuggestion'] = suggestion
                self._set(project_id, keep)
                return {'recipe': suggestion}
            draft = validated_draft(ai.structured(draft_prompt(episode['topic'], episode['recipe'], library, context), progress, cancel, EFFORT[action]))
            self.studio.check_cancel(cancel)
            scenes = [{**copy.deepcopy(DEFAULT_SCENE), **scene} for scene in draft['scenes']]
            def replace(project, ep):
                if not _same(ep['topic'], episode['topic']) or not _same(ep['recipe'], episode['recipe']) \
                        or not _same(project['scenes'], snapshot['scenes']):
                    raise Conflict('초안을 만드는 동안 주제·레시피·장면이 바뀌었어요. 다시 초안을 받아 주세요.')
                project['scenes'] = scenes
                ep.update(flow=draft['flow'], confirmedAt=None)
            self._set(project_id, replace)
            return {'scenes': len(scenes)}

        return self.studio.jobs.submit(action, run, project_id, 'episode')

    def apply(self, project_id, action, data):
        if action not in ACTIONS:
            raise Invalid('지원하지 않는 작업입니다.')
        if action == 'topic-apply':
            custom = data.get('custom')
            def choose(project, ep):
                if custom is not None:
                    if not isinstance(custom, str) or not 1 <= len(custom.strip()) <= 120:
                        raise Invalid('주제는 1~120자로 써 주세요.')
                    topic = {'id': uid(), 'title': custom.strip(), 'logline': '', 'workload': None, 'custom': True}
                else:
                    topic = next((t for t in ep['topicCandidates'] if t['id'] == data.get('candidateId')), None)
                    if not topic:
                        raise Invalid('주제 카드를 다시 골라 주세요.')
                # An episode still named by the flow takes its topic's title, so the episode list tells them apart.
                if project.get('title') in ('새 편', (ep.get('topic') or {}).get('title')):
                    project['title'] = topic['title'][:160]
                ep.update(topic=copy.deepcopy(topic), recipeSuggestion=None, confirmedAt=None)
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
        return self._set(project_id, confirm)
