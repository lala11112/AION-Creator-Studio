"""Loopback-only editor API and static app server, with a launch-scoped session."""
from __future__ import annotations

import copy
import hmac
import http.server
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import threading
from urllib.parse import parse_qs, unquote, urlsplit, quote

from . import ai_router, images, manual, setup_tools, toolopen, unity_cli, unitypackage
from .ai import AIService, AIError, MODEL_ID
from .fal import FalVideoService, FalError, RESOLUTIONS, DURATIONS, spent_usd
from .jobs import JobManager
from .media import MediaEngine
from .store import Conflict, Invalid, ProjectStore, DEFAULT_SCENE, atomic_json, identifier, now, uid
from .youtube import YouTubeService, YouTubeError
from .brief import document_snapshot, reapply_candidates
from .planning import PlanningStore, build_packet, parse_reply, clean_references
from .subscriptions import Subscriptions
from .fonts import font_catalog, validate_font
from .channel_setup import (ChannelProfiles, MAX_DOCUMENTS, channel_key, display_name, load_document, normalize_review, plan_documents,
                            planning_brief, resolve_folder, review_style, run_analysis, scan_folder, structure_steps)
from .scene_split import apply_draft, make_draft, split_prompt, validated_scenes
from .build import ACTIONS as BUILD_ACTIONS, JOBS as BUILD_JOBS, BuildService
from .episode import ACTIONS as EPISODE_ACTIONS, JOBS as EPISODE_JOBS, EpisodeService
from .lines import LineService
from .tts import MODELS as TTS_MODELS, TtsService
from .assemble import EpisodeAssembler
from .publish import PublishService
from .footage import FootageService
from .home import HomeService
from .materials import MaterialsService
from .models3d import Models3D
from .needs import Needs
from .screens import ScreenService
from .sounds import Sounds
from .production import CREATOR
from .series_store import SeriesStore, settings_for
from .voice import VoiceService
from .obs import ObsPassword

# Python's mimetypes reads the Windows registry, where some installers map .js to text/plain; with nosniff
# the window then stays blank. Known types come from this fixed table first.
CONTENT_TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
                 '.css': 'text/css; charset=utf-8', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png',
                 '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif', '.ico': 'image/x-icon',
                 '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.otf': 'font/otf',
                 '.mp4': 'video/mp4', '.m4v': 'video/mp4', '.webm': 'video/webm', '.mov': 'video/quicktime',
                 '.wav': 'audio/wav', '.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.txt': 'text/plain; charset=utf-8'}


# The YouTube finish of an episode video (assemble.py): all on unless switched off.
FINISH_FLAGS = ('videoFinish', 'videoBgm', 'videoHook', 'videoShorts', 'videoLongform')


class Studio:
    def __init__(self, root, ai=None, media=None, youtube=None, media_config=None):
        self.store = ProjectStore(root)
        self.root = self.store.root
        self.jobs = JobManager(root)
        self.settings_path = self.root / 'settings.json'
        # A new install starts with an empty AI choice that the first save writes along, so the next start does not
        # take it for an earlier user's file without 'ai' (ai_legacy: text by Codex, the game by Claude Code).
        self.settings = json.loads(self.settings_path.read_text(encoding='utf-8')) if self.settings_path.exists() \
            else {'provider': 'codex', 'ai': ai_router.empty_block()}
        self.ai_legacy = 'ai' not in self.settings
        self.ai_connections = ai_router.load_connections(self.root)
        # Earlier game settings and episodes become the first series on the first run with series.
        self.series = SeriesStore(self.root, self.settings,
                                  has_projects=lambda: any(True for _ in (self.root / 'projects').glob('*/project.json')))
        self.ai = ai or AIService(self.settings, self.root / 'ai')
        self.media = media or MediaEngine(config_path=media_config)
        self.youtube = youtube or YouTubeService(self.root)
        self.settings_lock = threading.RLock()
        self.planning = PlanningStore(self.store)
        self.subscriptions = Subscriptions(self.root, self.ai)
        self.profiles = ChannelProfiles(self.root)
        self.fal = FalVideoService(self.root)
        for job in self.jobs.interrupted:
            if job.get('kind') == 'video-generate' and job.get('projectId') and job.get('resourceId'):
                self.fal.recover_interrupted(self.store, job['projectId'], job['resourceId'])
        self.episode = EpisodeService(self)
        self.obs_password = ObsPassword(self.root)
        self.build = BuildService(self)
        self.voice = VoiceService(self)
        self.lines = LineService(self)
        self.tts = TtsService(self)
        self.models3d = Models3D(self)
        self.models3d.recover()   # a model the closed app was making can be made again or removed
        self.sounds = Sounds(self)
        self.sounds.recover()
        self.needs = Needs(self)
        self.screens = ScreenService(self)
        self.footage = FootageService(self)
        self.materials = MaterialsService(self)
        self.assembly = EpisodeAssembler(self)
        self.publish = PublishService(self)
        self.home = HomeService(self)
        self.toolopen = toolopen.ToolOpener(self)

    def series_setting(self, project, key):
        """The episode's series value; with no series at all (episodes from before series), the old global setting."""
        series = self.series.of_project(project)
        if series is None:
            return self.settings.get(key) or ''
        return series.get(key) or ''

    def settings_of(self, project):
        """The settings a render of this episode reads: the app's, with its series' AI defaults over them."""
        return settings_for(self.settings, self.series.of_project(project))

    def creator_of(self, project):
        """The speaker whose lines are mine (recorded, not TTS): the series' creator name."""
        return (self.series.of_project(project) or {}).get('creatorName') or CREATOR

    def series_overview(self):
        state = self.series.state()
        return {**state, 'context': self.episode.context() if state['activeId'] else None}

    def public_settings(self):
        return {k: v for k, v in self.settings.items() if k != 'apiKey'} | {'apiConfigured': bool(self.settings.get('apiKey')),
                                                                             'obsPasswordSet': self.obs_password.is_set(),
                                                                             'ai': ai_router.effective(self), 'aiLegacy': self.ai_legacy,
                                                                             'imageModel': images.chosen(self.settings),
                                                                             'imageModels': images.listing()}

    def set_settings(self, values):
        with self.settings_lock:
            allowed = {'provider', 'codexPath', 'model', 'apiKey', 'apiModel', 'uiFontFamily', 'chatProvider',
                       'activeChannelProfileId', 'lastProjectId', 'gameProjectPath', 'styleDocPath', 'mediaRoot', 'obsScene', 'ttsModel',
                       'imageModel'}
            flags = {'channelTemplateEnabled', 'previewCheck', 'expertMode', 'fxSound', 'fxScreen', *FINISH_FLAGS}
            maps = {'ttsVoices'}
            updated = {**self.settings, **{k: v for k, v in values.items() if k in allowed | flags | maps}}
            # Written only when sent: an earlier user who saves other settings keeps reading as before (no 'ai').
            if 'ai' in values:
                updated['ai'] = ai_router.validate(values['ai'])
            if updated.get('provider') not in ('codex', 'api'):
                raise Invalid('AI 연결 방식을 확인해 주세요.')
            for key in allowed:
                if key in updated and (not isinstance(updated[key], str) or len(updated[key]) > 4096):
                    raise Invalid('AI 설정을 확인해 주세요.')
            if 'channelTemplateEnabled' in updated and not isinstance(updated['channelTemplateEnabled'], bool):
                raise Invalid('채널 템플릿 설정을 확인해 주세요.')
            if 'previewCheck' in updated and not isinstance(updated['previewCheck'], bool):
                raise Invalid('미리보기 확인 설정을 확인해 주세요.')
            if 'expertMode' in updated and not isinstance(updated['expertMode'], bool):
                raise Invalid('세부 조정 표시 설정을 확인해 주세요.')
            if any(key in updated and not isinstance(updated[key], bool) for key in ('fxSound', 'fxScreen')):
                raise Invalid('AI 꾸미기 설정을 확인해 주세요.')
            if any(key in updated and not isinstance(updated[key], bool) for key in FINISH_FLAGS):
                raise Invalid('영상 다듬기 설정을 확인해 주세요.')
            if updated.get('ttsModel') and updated['ttsModel'] not in TTS_MODELS:
                raise Invalid('TTS 모델을 다시 골라 주세요.')
            if 'imageModel' in values:
                images.check(updated['imageModel'])
            voices = updated.get('ttsVoices', {})
            if not isinstance(voices, dict) or len(voices) > 20 or any(
                    not isinstance(k, str) or not isinstance(v, str) or not 0 < len(k) <= 20 or not 0 < len(v) <= 60
                    for k, v in voices.items()):
                raise Invalid('캐릭터 목소리 설정을 확인해 주세요.')
            for key in ('activeChannelProfileId', 'lastProjectId'):
                if updated.get(key):
                    identifier(updated[key])
            # Empty means "account default", resolved at call time. Any other value must be a plain model id.
            if updated.get('model') and not MODEL_ID.fullmatch(updated['model']):
                raise Invalid('Codex 모델 이름을 확인해 주세요.')
            if updated.get('activeChannelProfileId') and updated['activeChannelProfileId'] != self.settings.get('activeChannelProfileId'):
                if not self.profiles.get_or_none(updated['activeChannelProfileId']):
                    raise Invalid('채널 기획을 찾을 수 없습니다. 다시 분석해 주세요.')
            if 'uiFontFamily' in updated:
                validate_font(updated['uiFontFamily'])
            if updated.get('chatProvider', 'codex') not in ('codex', 'claude', 'gemini'):
                raise Invalid('기획 AI를 선택해 주세요.')
            service = AIService(updated, self.root / 'ai')
            # API key lives in this process only. Never persist it as plaintext.
            atomic_json(self.settings_path, {k: v for k, v in updated.items() if k != 'apiKey'})
            self.settings = updated
            self.ai_legacy = self.ai_legacy and 'ai' not in values
            self.ai = service
            self.subscriptions.ai = service
            return self.public_settings()

    def bootstrap(self):
        ai = self.ai.status()
        media = {'available': Path(self.media.ffmpeg).is_file(),
                 'transcription': bool(self.media.config.get('fasterWhisperPython') or self.media.config.get('python')),
                 'message': '설치된 로컬 영상 도구를 사용합니다.'}
        fal = self.fal_status()
        return {'projects': self.store.list(), 'styles': self.store.styles(), 'settings': self.public_settings(),
                'capabilities': {**ai.get('capabilities', {}), 'ai': ai, 'media': media,
                                 'video': {'available': fal['connected'], 'message': 'fal.ai 키가 연결되어 있어요.' if fal['connected'] else 'fal.ai 키를 연결하면 콘티 이미지로 영상을 만들 수 있어요.'}},
                'youtube': self.youtube.status(), 'fal': fal, 'channel': self.active_channel(), 'series': self.series.state()}

    def fal_status(self):
        """Key state plus the app's own estimate: requests that reached fal, or uncertain ones, count (dismissed ones too)."""
        spent = 0.0
        for summary in self.store.list():
            try:
                project = self.store.get(summary['id'])
            except Invalid:
                continue
            spent += spent_usd(project)
        return {**self.fal.status(), 'spentEstimateUsd': round(spent, 2)}

    def active_profile(self):
        profile = self.profiles.get_or_none(self.settings.get('activeChannelProfileId'))
        return profile if profile and profile.get('review') else None

    def active_channel(self):
        profile = self.active_profile()
        if not profile:
            return None
        return {'id': profile['id'], 'name': profile['review']['name'], 'version': profile['version'],
                'structureCount': len(profile['review']['structure']), 'styleId': profile.get('appliedStyleId')}

    def new_project(self, title, mode, series_id=None):
        if series_id is not None:
            self.series.get(identifier(series_id))
        elif mode == 'script':
            series_id = self.series.state()['activeId']
        project = self.store.create(title, mode, series_id)
        profile = self.active_profile()
        if mode != 'script' or not self.settings.get('channelTemplateEnabled', True) or not profile:
            return project
        review = profile['review']
        scenes = [{**copy.deepcopy(DEFAULT_SCENE), 'id': uid(), 'title': step['title'], 'description': step['purpose']}
                  for step in structure_steps(profile)]
        def apply(value):
            value['style'] = copy.deepcopy(review['style'])
            value['scenes'] = scenes
        return self.store.mutate(project['id'], apply)

    def channel_analyze(self, data):
        root = resolve_folder(data.get('path'))
        raw = data.get('files')
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_DOCUMENTS:
            raise Invalid('분석할 기획 파일을 하나 이상 선택해 주세요.')
        notices, documents, seen = [], [], set()
        for entry in raw:
            if isinstance(entry, str):
                rel, expected = entry, None
            elif isinstance(entry, dict):
                rel, expected = entry.get('relPath'), entry.get('sha256')
            else:
                raise Invalid('분석할 파일 정보를 확인해 주세요.')
            document = load_document(root, rel)
            if document['relPath'] in seen:
                raise Invalid('같은 파일이 여러 번 선택됐습니다.')
            seen.add(document['relPath'])
            if expected and expected != document['sha256']:
                notices.append(f"{document['relPath']}: 스캔 후 파일이 바뀌어 최신 내용으로 분석했습니다.")
            documents.append(document)
        plan = plan_documents(documents)
        ai, key, name = self.ai, channel_key(root), display_name(data.get('path'))
        def run(progress, cancel):
            analysis = run_analysis(ai, documents, progress, cancel)
            analysis['warnings'] = notices + analysis.pop('warnings')
            record = {'id': uid(), 'channelKey': key, 'version': self.profiles.next_version(key), 'name': name,
                      'sourceFolder': str(root), 'analyzedAt': now(), 'provider': getattr(ai, 'provider', 'codex'),
                      'files': [{'relPath': d['relPath'], 'sha256': d['sha256'], 'chars': d['chars']} for d in documents],
                      'plan': plan, 'analysis': analysis, 'review': None, 'appliedStyleId': None}
            self.profiles.save(record)
            return {'profileId': record['id'], 'version': record['version'], 'ruleCount': len(analysis['rules'])}
        return self.jobs.submit('channel-setup', run, None, None)

    def channel_apply(self, profile_id, data):
        profile = self.profiles.get(profile_id)
        review = normalize_review(profile, data.get('review'))
        review['style'] = review_style(review)
        with self.settings_lock:
            label = f"{review['name']} 채널 스타일"
            if profile.get('appliedStyleId') and self.store.has_style(profile['appliedStyleId']):
                record = self.store.replace_style(profile['appliedStyleId'], label, review['style'])
            else:
                record = self.store.add_style(label, review['style'])
            review['styleId'] = record['id']
            review['appliedAt'] = now()
            profile['review'] = review
            profile['appliedStyleId'] = record['id']
            self.profiles.save(profile)
            settings = self.set_settings({'activeChannelProfileId': profile['id']})
        return {'profiles': self.profiles.summaries(), 'style': record, 'settings': settings, 'channel': self.active_channel()}

    def asset_metadata(self, project_id, asset):
        try:
            meta = self.media.probe(self.store.resolve_asset(project_id, asset['id']))
            safe = {k: meta[k] for k in ('duration', 'width', 'height', 'audioStreams', 'frameRate', 'videoCodec') if k in meta}
            if asset['kind'] == 'video':
                safe['previewNeeded'] = Path(asset['name']).suffix.lower() not in ('.mp4', '.m4v', '.webm') or meta.get('videoCodec') not in ('h264', 'vp8', 'vp9', 'av1')
            self.store.mutate(project_id, lambda p: next(a for a in p['assets'] if a['id'] == asset['id']).update(safe))
        except (ValueError, RuntimeError, OSError):
            # Keep a copied file visible so the user can diagnose unsupported codecs.
            self.store.mutate(project_id, lambda p: next(a for a in p['assets'] if a['id'] == asset['id']).update(
                {'probeWarning': '미디어 정보를 읽지 못했습니다. 파일과 FFmpeg 설정을 확인해 주세요.'}))
        project = self.store.get(project_id)
        record = next(a for a in project['assets'] if a['id'] == asset['id'])
        response = {'asset': record, 'project': project}
        if record.get('previewNeeded') and hasattr(self.media, 'preview'):
            response['job'] = self.project_job(project_id, 'preview', {'assetId': asset['id']})
        return response

    @staticmethod
    def scene(project, scene_id):
        scene = next((s for s in project['scenes'] if s['id'] == scene_id), None)
        if not scene:
            raise Invalid('장면을 찾지 못했습니다.')
        return scene

    def import_brief(self, project_id, data):
        document = document_snapshot(data.get('name', ''), data.get('text', ''))
        def apply(project):
            if 'expectedDocumentId' in data and (project.get('brief') or {}).get('id') != data['expectedDocumentId']:
                raise Conflict('기획 문서가 변경되었습니다. 현재 문서를 확인한 뒤 새 대화로 이어가 주세요.')
            if project.get('brief'):
                project.setdefault('briefHistory', []).append(project['brief'])
            document['baseStyle'] = copy.deepcopy(project['style'])
            project['brief'] = document
        return self.store.mutate(project_id, apply)

    def planning_chat(self, project_id, data):
        project = self.store.get(project_id)
        document = project.get('brief') or {}
        text = document.get('text', '') if data.get('includeDocument', True) else ''
        history = self.planning.read(project_id)['messages']
        profile = self.active_profile() if data.get('includeProfile', True) is not False else None
        references = clean_references(data.get('references'))
        packet = build_packet(data.get('message'), text, history, planning_brief(profile) if profile else None, references)
        provider = data.get('provider', 'codex')
        message = self.planning.begin(project_id, provider, data['message'], packet, document.get('id'))
        def run(progress, cancel):
            try:
                response, evidence = self.subscriptions.chat(provider, packet, progress, cancel)
                self.check_cancel(cancel)
                result = parse_reply(response)
                saved = self.planning.finish(project_id, message['id'], result, evidence)
                return {'messageId': saved['id']}
            except Exception as exc:
                self.planning.fail(project_id, message['id'], str(exc), cancel.is_set(), code=getattr(exc, 'code', None))
                raise
        try:
            job = self.jobs.submit('planning-chat', run, project_id, 'planning')
            self.planning.set_job(project_id, message['id'], job['id'])
            return job
        except Exception as exc:
            self.planning.fail(project_id, message['id'], str(exc))
            raise

    def apply_planning(self, project_id, data):
        proposal = self.planning.proposal(project_id, data.get('messageId'))
        return self.import_brief(project_id, {'name':data.get('name', 'AI와 정리한 기획.md'),
            'text':data.get('text'), 'expectedDocumentId':proposal.get('baseDocumentId')})

    def get_planning(self, project_id):
        data = self.planning.read(project_id)
        for message in data['messages']:
            if message['status'] == 'pending' and message.get('jobId'):
                job = self.jobs.get(message['jobId'])
                if job['status'] in ('cancelled', 'failed'):
                    self.planning.fail(project_id, message['id'], job.get('error', '대화가 중단됐습니다.'), job['status']=='cancelled')
        return self.planning.read(project_id)

    def approve_style(self, project_id, data):
        def apply(project):
            document = project.get('brief') or {}
            if document.get('id') != data.get('documentId'):
                raise Conflict('문서가 변경되었습니다. 최신 문서를 확인해 주세요.')
            result = reapply_candidates(project['style'], document.get('baseStyle', project['style']),
                                        document.get('approved', []), document.get('candidates', []), data.get('selections'))
            project['style'] = result['style']
            document['approved'] = result['approved']
            document['appliedAt'] = now()
        return self.store.mutate(project_id, apply)

    @staticmethod
    def check_cancel(cancel):
        if cancel.is_set():
            raise RuntimeError('작업을 취소했습니다.')

    def apply_scene_split(self, project_id, data):
        draft_id, item_ids = data.get('draftId'), data.get('itemIds')
        def apply(project):
            apply_draft(project, draft_id, item_ids, (project.get('brief') or {}).get('id'))
        return self.store.mutate(project_id, apply)

    @staticmethod
    def ai_video_ids(project):
        ids = []
        for scene in project['scenes']:
            if not scene.get('included', True) or not scene.get('videoAssetId'):
                continue
            asset = next((a for a in project['assets'] if a['id'] == scene['videoAssetId']), None)
            if asset and asset.get('source') == 'ai-video' and asset['id'] not in ids:
                ids.append(asset['id'])
        return ids

    @staticmethod
    def annotate_render(result, project, ai_ids):
        if not ai_ids or not result.get('metadataPath'):
            return
        path = Path(result['metadataPath'])
        if not path.is_file():
            return
        provenance = []
        for asset_id in ai_ids:
            asset = next(a for a in project['assets'] if a['id'] == asset_id)
            provenance.append({'assetId': asset_id, 'provider': asset.get('provider'), 'endpoint': asset.get('endpoint'),
                               'requestId': asset.get('requestId'), 'generatedAt': asset.get('generatedAt')})
        value = json.loads(path.read_text(encoding='utf-8'))
        value['aiVideo'] = provenance
        atomic_json(path, value)

    def video_prepare(self, project_id, data):
        """Returns (record, created). A repeated request key replays the record and never starts a second request."""
        return self.fal.prepare_request(self.store, project_id, data)

    def video_start(self, project_id, record_id, action):
        """Start a background job for one generation record. Resource id is the record, not the scene.

        One owner per record: a generate and a resume for the same record never run together (C-08).
        """
        store, media, fal = self.store, self.media, self.fal
        if action == 'generate':
            def run(progress, cancel):
                return fal.run_generation(store, media, project_id, record_id, progress, cancel)
        else:
            def run(progress, cancel):
                return fal.resume(store, media, project_id, record_id, progress, cancel)
        with self.jobs.lock:
            if self.jobs.active_for(project_id, record_id):
                raise Invalid('이 영상 요청은 이미 처리 중이에요. 끝난 뒤 다시 눌러 주세요.')
            job = self.jobs.submit('video-generate' if action == 'generate' else 'video-resume', run, project_id, record_id)
        fal.attach_job(store, project_id, record_id, job['id'])
        return job

    def video_dismiss(self, project_id, record_id, confirmed):
        with self.jobs.lock:
            if self.jobs.active_for(project_id, record_id):
                raise Invalid('이 영상 요청은 아직 처리 중이라 지울 수 없어요. 끝난 뒤 다시 눌러 주세요.')
            self.fal.dismiss(self.store, project_id, record_id, confirmed=confirmed)

    def video_cancel(self, project_id, record_id):
        record = self.fal.record(self.store, project_id, record_id)
        if record.get('jobId'):
            try:
                job = self.jobs.get(record['jobId'])
                if job['status'] in ('queued', 'running'):
                    return {'job': self.jobs.cancel(record['jobId'])}
            except Invalid:
                pass
        return {'record': self.fal.cancel_record(self.store, project_id, record_id)}

    def project_job(self, project_id, kind, data):
        snapshot = self.store.get(project_id)
        scene = copy.deepcopy(self.scene(snapshot, data['sceneId'])) if data.get('sceneId') else None
        ai, media, store = self.ai, self.media, self.store
        job_output = store.project_dir(project_id) / 'work' / uid()

        def run(progress, cancel):
            if kind == 'style-extract':
                document = snapshot.get('brief')
                if not document:
                    raise Invalid('기획 문서를 먼저 불러와 주세요.')
                candidates = ai.extract_style(document, progress=progress, cancel=cancel)
                self.check_cancel(cancel)
                def apply(project):
                    if (project.get('brief') or {}).get('id') != document['id']:
                        raise Conflict('분석 중 문서가 바뀌었습니다. 새 문서로 다시 요청해 주세요.')
                    project['brief']['candidates'] = candidates
                    project['brief']['analyzedAt'] = now()
                store.mutate(project_id, apply)
                return {'candidates': candidates}
            if kind == 'preview':
                asset_id = data['assetId']
                source = store.resolve_asset(project_id, asset_id)
                output_dir = store.project_dir(project_id) / 'previews'
                result = media.preview(source, output_dir, progress=progress, cancel=cancel)
                self.check_cancel(cancel)
                output = Path(result['path']).resolve()
                if not output.is_relative_to(output_dir.resolve()) or not output.is_file():
                    raise Invalid('미리보기 파일 경로가 올바르지 않습니다.')
                relative = output.relative_to(store.project_dir(project_id)).as_posix()
                store.mutate(project_id, lambda p: next(a for a in p['assets'] if a['id'] == asset_id).update(previewRelativePath=relative, previewReady=True))
                return {'assetId': asset_id, 'previewReady': True}
            if kind == 'scene-split':
                document = snapshot.get('brief')
                if not document or not document.get('text'):
                    raise Invalid('기획 문서를 먼저 불러와 주세요.')
                profile = self.active_profile()
                steps = structure_steps(profile) if profile else []
                items = validated_scenes(ai.structured(split_prompt(document, steps), progress, cancel))
                self.check_cancel(cancel)
                draft = make_draft(document, items, profile['id'] if steps else None)
                def apply(project):
                    if (project.get('brief') or {}).get('id') != document['id']:
                        raise Conflict('분석 중 기획 문서가 바뀌었습니다. 새 문서로 다시 요청해 주세요.')
                    project['sceneDraft'] = draft
                store.mutate(project_id, apply)
                return {'draftId': draft['id'], 'count': len(items)}
            if kind == 'scene-plan':
                if not scene:
                    raise Invalid('장면을 선택해 주세요.')
                result = ai.plan_scene(scene, snapshot['style'], progress=progress, cancel=cancel, request=data.get('request', ''))
                self.check_cancel(cancel)
                def apply(project):
                    current = self.scene(project, scene['id'])
                    if any(current.get(k) != scene.get(k) for k in ('script', 'description', 'shotPrompt')):
                        raise Conflict('생성 중 장면을 수정했습니다. 최신 대본으로 다시 생성해 주세요.')
                    current.update({k: result[k] for k in ('description', 'shotPrompt') if k in result})
                store.mutate(project_id, apply)
                return result
            if kind == 'storyboard':
                if not scene:
                    raise Invalid('장면을 선택해 주세요.')
                prompt = data.get('prompt') or scene.get('shotPrompt') or scene.get('description')
                if not isinstance(prompt, str) or not prompt.strip():
                    raise Invalid('먼저 장면 설명을 작성해 주세요.')
                references = [store.resolve_asset(project_id, a) for a in data.get('referenceAssetIds', [])]
                references += [store.resolve_style_reference(ref['id']) for ref in snapshot['style'].get('referenceImages', [])]
                notes = '\n'.join(f'{key}: {snapshot["style"][key]}' for key in ('compositionNotes', 'cutNotes', 'captionNotes', 'referenceNotes') if snapshot['style'].get(key))
                if notes:
                    prompt += '\n\nUser style guidance:\n' + notes
                result = ai.generate_image(prompt, job_output, references=references, progress=progress, cancel=cancel)
                self.check_cancel(cancel)
                asset, _ = store.import_asset(project_id, Path(result['path']), {'provider': result['provider'], 'generated': True})
                self.asset_metadata(project_id, asset)
                board = {'id': uid(), 'assetId': asset['id'], 'prompt': prompt, 'provider': result['provider'], 'createdAt': now()}
                def apply(project):
                    current = self.scene(project, scene['id'])
                    current.setdefault('storyboards', []).append(board)
                    # Preserve a selection the user changed while generation was running.
                    if not data.get('candidateOnly') and current.get('imageAssetId') == scene.get('imageAssetId'):
                        current['imageAssetId'] = asset['id']
                store.mutate(project_id, apply)
                return {'assetId': asset['id'], 'storyboard': board, 'actual': result.get('actual', False)}
            if kind in ('transcribe', 'highlights'):
                asset_id = data.get('assetId') or (scene and (scene.get('voiceAssetId') or scene.get('videoAssetId')))
                if not asset_id:
                    raise Invalid('영상이나 내레이션 파일을 먼저 연결해 주세요.')
                path = store.resolve_asset(project_id, asset_id)
                source_asset = next(a for a in snapshot['assets'] if a['id'] == asset_id)
                default_track = (scene.get('voiceAudioStream', 0) if asset_id == scene.get('voiceAssetId') else scene.get('audioStream', 0)) if scene else 0
                audio_stream = data.get('audioStream', default_track)
                transcript = data.get('transcript') if kind == 'highlights' else None
                provenance = {'sha256': source_asset.get('sha256'), 'audioStream': audio_stream}
                if kind == 'highlights' and transcript is None and source_asset.get('transcriptSource') == provenance:
                    transcript = source_asset.get('transcript')
                if transcript is None:
                    result = media.transcribe(path, job_output, progress=progress, cancel=cancel, audio_stream=audio_stream)
                    transcript = result['segments']
                    store.mutate(project_id, lambda p: next(a for a in p['assets'] if a['id'] == asset_id).update(
                        transcript=transcript, transcriptSource=provenance))
                self.check_cancel(cancel)
                if kind == 'highlights':
                    candidates = ai.suggest_highlights(transcript, snapshot['style'], progress=progress, cancel=cancel)
                    self.check_cancel(cancel)
                    candidates = [{**c, 'id': uid(), 'sourceAssetId': asset_id, 'included': False} for c in candidates]
                    def apply_candidates(project):
                        current = [h for h in project['highlights'] if h['sourceAssetId'] == asset_id]
                        before = [h for h in snapshot['highlights'] if h['sourceAssetId'] == asset_id]
                        if current != before:
                            raise Conflict('분석 중 후보를 수정했습니다. 현재 선택을 저장하고 다시 분석해 주세요.')
                        project['highlights'] = [h for h in project['highlights'] if h['sourceAssetId'] != asset_id] + candidates
                    atomic_json(job_output / 'highlight-candidates.json', candidates)
                    store.mutate(project_id, apply_candidates)
                    return {'highlights': candidates}
                if scene:
                    start = scene.get('videoIn', 0) if asset_id == scene.get('videoAssetId') else 0
                    end = start + (scene.get('videoOut') - start if scene.get('videoOut') is not None and asset_id == scene.get('videoAssetId') else scene.get('duration', 6))
                    captions = [{'id': uid(), 'start': max(0, s['start'] - start), 'end': min(end, s['end']) - start, 'text': s['text']}
                                for s in transcript if s['end'] > start and s['start'] < end]
                    def apply(project):
                        current = self.scene(project, scene['id'])
                        if any(current.get(k) != scene.get(k) for k in ('captions', 'duration', 'videoIn', 'videoOut', 'voiceAssetId', 'videoAssetId', 'audioStream', 'voiceAudioStream')):
                            raise Conflict('전사 중 장면을 수정했습니다. 최신 장면에서 다시 실행해 주세요.')
                        current['captions'] = captions
                        # Transcription never silently overwrites the user's authored script.
                    store.mutate(project_id, apply)
                return {'segments': transcript, 'engine': result.get('engine', 'local')}
            if kind == 'render':
                output = store.project_dir(project_id) / 'exports'
                result = media.render(snapshot, lambda aid: store.resolve_asset(project_id, aid), output, progress=progress, cancel=cancel)
                self.check_cancel(cancel)
                ai_ids = self.ai_video_ids(snapshot)
                self.annotate_render(result, snapshot, ai_ids)
                record = store.register_export(project_id, result['path'], result['duration'], result.get('validation', {}), snapshot['revision'], ai_ids)
                return {'export': record}
            if kind == 'upload':
                path = store.resolve_export(project_id, data['exportId'])
                result = self.youtube.upload(path, data['metadata'], data['confirmationToken'], progress=progress, cancel=cancel)
                # Retain a confirmed receipt even if a late cancellation follows a completed upload.
                store.mutate(project_id, lambda p: next(e for e in p['exports'] if e['id'] == data['exportId']).update(youtube=result))
                return result
            raise Invalid('지원하지 않는 작업입니다.')
        if kind == 'upload':
            export = next((e for e in snapshot.get('exports', []) if e.get('id') == data.get('exportId')), None)
            if export and (export.get('youtube') or {}).get('url') and data.get('allowDuplicate') is not True:
                # Same MP4 again is a second public video on the channel: only an explicit confirmation may do it (C-10).
                raise Invalid('이 MP4는 이미 올렸어요. 같은 파일을 한 번 더 올리면 채널에 영상이 하나 더 생겨요. 확인 후 다시 올려 주세요.')
        return self.jobs.submit(kind, run, project_id, data.get('sceneId') or data.get('assetId'))


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = 'HaijakStudio/1'
    protocol_version = 'HTTP/1.1'

    def log_message(self, format, *args):
        # Request URLs may contain the one-time launch token. Never log them.
        pass

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def do_PUT(self):
        self.dispatch()

    def common_headers(self):
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data: blob: https://i.ytimg.com https://yt3.ggpht.com; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

    def json(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.common_headers()
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def discard_body(self):
        """Read and drop a request body before an error reply (C-15).

        Replying and closing while the body is still unread makes Windows reset the socket,
        so the client can lose the 401/403 it was sent.
        """
        try:
            length = int(self.headers.get('Content-Length', '0') or 0)
        except ValueError:
            length = 0
        if 0 < length <= 10 * 1024 * 1024:
            self.rfile.read(length)

    def data(self):
        if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            raise Invalid('JSON 요청 형식이 필요합니다.')
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= 10 * 1024 * 1024:
            raise Invalid('요청 크기가 올바르지 않습니다.')
        value = json.loads(self.rfile.read(length))
        if not isinstance(value, dict):
            raise Invalid('요청 내용이 올바르지 않습니다.')
        return value

    def authorized(self, parsed):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        if self.headers.get('Host') not in hosts:
            self.discard_body()
            self.json({'error': '로컬 앱 주소로 접속해 주세요.'}, 403)
            return False
        origin = self.headers.get('Origin')
        if origin is not None and origin not in {'http://' + h for h in hosts}:
            self.close_connection = True
            self.discard_body()
            self.json({'error': '다른 사이트에서 요청할 수 없습니다.'}, 403)
            return False
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            self.close_connection = True
            self.discard_body()
            self.json({'error': '다른 사이트에서 요청할 수 없습니다.'}, 403)
            return False
        token = parse_qs(parsed.query).get('token', [''])[0]
        if self.command == 'GET' and parsed.path == '/' and token and hmac.compare_digest(token, self.server.launch_token):
            self.send_response(303)
            self.common_headers()
            self.send_header('Location', '/')
            self.send_header('Set-Cookie', f'creator_session={self.server.session_token}; HttpOnly; SameSite=Strict; Path=/')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return False
        cookies = dict(part.strip().split('=', 1) for part in self.headers.get('Cookie', '').split(';') if '=' in part)
        if not hmac.compare_digest(cookies.get('creator_session', ''), self.server.session_token):
            self.close_connection = True
            self.discard_body()
            self.json({'error': '실행 창의 링크로 앱을 다시 열어 주세요.'}, 401)
            return False
        return True

    def dispatch(self):
        try:
            self.connection.settimeout(60)
            parsed = urlsplit(self.path)
            if not self.authorized(parsed):
                return
            parts = unquote(parsed.path).strip('/').split('/')
            query = parse_qs(parsed.query)
            app = self.server.studio
            store = app.store
            method = self.command
            if method == 'GET' and parts == ['api', 'bootstrap']:
                return self.json(app.bootstrap())
            if method == 'GET' and parts == ['api', 'home']:
                return self.json(app.home.state())
            if method == 'POST' and parts == ['api', 'home', 'connect']:
                return self.json(app.home.connect(self.data()))
            if method == 'POST' and parts == ['api', 'home', 'clip']:
                return self.json(app.home.start_clip(self.data()), 202)
            if method == 'POST' and parts == ['api', 'shutdown']:
                self.data()
                self.json({'closing': True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if method == 'GET' and parts == ['api', 'episode', 'library']:
                return self.json(app.episode.library())
            if parts[:2] == ['api', 'series']:
                if method == 'GET' and len(parts) == 2:
                    return self.json(app.series_overview())
                if method == 'POST' and len(parts) == 2:
                    app.series.create(self.data())
                    return self.json(app.series_overview())
                if method == 'PUT' and len(parts) == 3:
                    app.series.update(parts[2], self.data())
                    return self.json(app.series_overview())
                if method == 'POST' and len(parts) == 4 and parts[3] == 'activate':
                    self.data()
                    app.series.activate(parts[2])
                    return self.json(app.series_overview())
                if method == 'GET' and len(parts) == 4 and parts[3] == 'materials':
                    return self.json(app.materials.series_items(identifier(parts[2])))
                if method == 'GET' and len(parts) == 4 and parts[3] == 'home-clip':
                    return self.file(app.home.clip_path(parts[2]))
                if method == 'POST' and len(parts) == 4 and parts[3] == 'play':
                    # Opens a window: only on a press (a Python series' [▶ 해보기] / [▶ 직접 해보기]).
                    return self.json(app.home.play(parts[2], self.data()))
                if len(parts) >= 4 and parts[3] == 'models':
                    # The series' 3D models (models3d.py). Only [만들기] spends money, and only the amount it was shown.
                    series_id = identifier(parts[2])
                    if method == 'GET' and len(parts) == 4:
                        return self.json(app.models3d.listing(series_id))
                    if method == 'POST' and len(parts) == 4:
                        return self.json(app.models3d.add(series_id, self.data()))
                    if method == 'POST' and len(parts) == 5 and parts[4] == 'import':
                        return self.json(app.models3d.import_files(series_id, self.data()))
                    if method == 'PUT' and len(parts) == 5:
                        return self.json(app.models3d.update(series_id, identifier(parts[4]), self.data()))
                    if len(parts) == 6:
                        model_id = identifier(parts[4])
                        if method == 'GET' and parts[5] == 'image':
                            return self.file(app.models3d.concept_path(series_id, model_id))
                        if method == 'POST' and parts[5] == 'make':
                            return self.json(app.models3d.make(series_id, model_id, self.data()), 202)
                        if method == 'POST' and parts[5] == 'release':
                            self.data()
                            return self.json(app.models3d.release(series_id, model_id))
                        if method == 'POST' and parts[5] == 'remove':
                            self.data()
                            return self.json(app.models3d.remove(series_id, model_id))
                if len(parts) >= 4 and parts[3] == 'sounds':
                    # The series' music and sound effects (sounds.py). Only [만들기] spends money, for the amount shown.
                    series_id = identifier(parts[2])
                    if method == 'GET' and len(parts) == 4:
                        return self.json(app.sounds.listing(series_id))
                    if len(parts) == 6:
                        sound_id = identifier(parts[4])
                        if method == 'GET' and parts[5] == 'audio':
                            return self.file(app.sounds.audio_path(series_id, sound_id))
                        if method == 'POST' and parts[5] == 'make':
                            return self.json(app.sounds.make(series_id, sound_id, self.data()), 202)
                        if method == 'POST' and parts[5] == 'release':
                            self.data()
                            return self.json(app.sounds.release(series_id, sound_id))
            if method == 'GET' and len(parts) == 5 and parts[:3] == ['api', 'sounds', 'free']:
                # One of the app's own sounds, to listen to before choosing it: only ids its library lists.
                return self.file(app.sounds.free_path(parts[3], parts[4]))
            if method == 'GET' and parts == ['api', 'asset-packs']:
                # The Asset Store packages Unity already downloaded to this PC. Reads file names only.
                folder = unitypackage.store_folder()
                return self.json({'packs': unitypackage.cached(folder), 'folder': str(folder or '')})
            if method == 'GET' and parts == ['api', 'fonts']:
                return self.json({'fonts':font_catalog()})
            if method == 'GET' and parts == ['api', 'connections']:
                return self.json({'connections':app.subscriptions.list()})
            if method == 'GET' and parts == ['api', 'ai']:
                return self.json(ai_router.ai_state(app))
            if method == 'POST' and parts == ['api', 'ai', 'check']:
                # Reads login states only; no AI is called.
                return self.json(ai_router.check(app, self.data().get('ai')))
            if method == 'GET' and parts == ['api', 'setup']:
                # The programs this app needs and whether each is ready. Starts no process.
                return self.json(setup_tools.state(app))
            if method == 'POST' and parts[:2] == ['api', 'setup'] and len(parts) == 3:
                # Only on a press. The body names a tool by its id; every command is fixed in setup_tools.
                data = self.data()
                if parts[2] == 'check':
                    return self.json(setup_tools.check(app, data.get('tool'), data.get('scope')))
                if parts[2] == 'install':
                    return self.json(setup_tools.install(app, data.get('tool')))
                if parts[2] == 'login':
                    return self.json(setup_tools.login(app, data.get('tool')))
            if method == 'GET' and parts == ['api', 'unity']:
                # Whether a new Unity project can be made on this PC (the Unity CLI is there). Starts no process.
                return self.json(unity_cli.state(app))
            if method == 'GET' and parts == ['api', 'unity', 'options']:
                # The Editors on this PC and their starter projects: the Unity CLI's listing commands, on a press.
                return self.json(unity_cli.options(app, query.get('fresh') == ['1']))
            if method == 'POST' and parts == ['api', 'unity', 'create']:
                # Only on a press. The body may name only an Editor and a template that options() listed.
                return self.json(unity_cli.create(app, self.data()), 202)
            if method == 'POST' and parts == ['api', 'manual', 'open']:
                # Only the bundled guide; the body is dropped unread, so no path from the screen can reach the opener.
                self.discard_body()
                manual.open_pdf(self.server.web_root, self.server.manual_opener)
                return self.json({'ok': True})
            if method == 'GET' and parts == ['api', 'codex', 'models']:
                if app.ai.provider != 'codex':
                    raise Invalid('Codex 구독 모드를 선택해 주세요. API 모드에서는 모델 목록을 보지 않습니다.')
                return self.json(app.ai.list_models())
            if method == 'GET' and parts == ['api', 'fal']:
                return self.json(app.fal_status())
            if method == 'PUT' and parts == ['api', 'obs', 'password']:
                # Write-only: the password is never sent back, only whether one is saved.
                app.obs_password.save(self.data().get('password'))
                return self.json({'obsPasswordSet': app.obs_password.is_set()})
            if method == 'PUT' and parts == ['api', 'fal', 'key']:
                app.fal.keys.save(self.data().get('key'))
                return self.json(app.fal_status())
            if method == 'POST' and parts == ['api', 'fal', 'check']:
                self.data()
                return self.json(app.fal.check_key())
            if method == 'POST' and parts == ['api', 'fal', 'disconnect']:
                self.data()
                app.fal.keys.delete()
                return self.json(app.fal_status())
            if method == 'GET' and parts == ['api', 'youtube', 'analytics']:
                return self.json(app.youtube.analytics_summary())
            if method == 'GET' and parts == ['api', 'youtube', 'popular']:
                return self.json(app.youtube.popular_videos())
            if method == 'POST' and parts == ['api', 'youtube', 'search']:
                return self.json(app.youtube.search_videos(self.data().get('query')))
            if len(parts) == 4 and parts[:2] == ['api', 'connections'] and parts[3] == 'check' and method == 'POST':
                self.data()
                return self.json(app.subscriptions.check(parts[2]))
            if method == 'POST' and parts[:2] == ['api', 'channel-setup']:
                if parts == ['api', 'channel-setup', 'scan']:
                    return self.json(scan_folder(self.data().get('path')))
                if parts == ['api', 'channel-setup', 'analyze']:
                    return self.json({'job': app.channel_analyze(self.data())}, 202)
                if len(parts) == 5 and parts[2] == 'profiles' and parts[4] == 'apply':
                    return self.json(app.channel_apply(parts[3], self.data()))
            if method == 'GET' and parts[:2] == ['api', 'channel-setup']:
                if parts == ['api', 'channel-setup', 'profiles']:
                    return self.json({'profiles': app.profiles.summaries(), 'activeId': app.settings.get('activeChannelProfileId', '')})
                if len(parts) == 4 and parts[2] == 'profiles':
                    return self.json(app.profiles.get(parts[3]))
            if parts == ['api', 'projects'] and method == 'GET':
                return self.json({'projects': store.list()})
            if parts == ['api', 'projects'] and method == 'POST':
                data = self.data()
                return self.json(app.new_project(data.get('title', ''), data.get('mode'), data.get('seriesId')))
            if len(parts) >= 3 and parts[:2] == ['api', 'projects']:
                pid = parts[2]
                if len(parts) == 4 and parts[3] == 'planning' and method == 'GET':
                    return self.json(app.get_planning(pid))
                if len(parts) == 4 and parts[3] == 'draft' and method == 'GET':
                    return self.json(app.episode.draft_state(pid))
                if len(parts) == 4 and parts[3] == 'production' and method == 'GET':
                    return self.json(app.episode.production(pid))
                if len(parts) == 5 and parts[3] == 'cut-sketch' and method == 'GET':
                    return self.file(app.screens.path(pid, parts[4]))
                if len(parts) == 4 and parts[3] == 'voice' and method == 'GET':
                    return self.json(app.voice.lines(pid))
                if len(parts) == 4 and parts[3] == 'voice-tts-quote' and method == 'GET':
                    return self.json(app.tts.quote(pid, mine=query.get('mine', [''])[0] == '1'))
                if len(parts) == 4 and parts[3] == 'footage' and method == 'GET':
                    return self.json(app.footage.plan(pid))
                if len(parts) == 4 and parts[3] == 'publish' and method == 'GET':
                    return self.json(app.publish.state(pid))
                if len(parts) >= 4 and parts[3] == 'video-generations' and method == 'POST':
                    if len(parts) == 4:
                        record, created = app.video_prepare(pid, self.data())
                        if not created:
                            # Same request key again (a retry after a dropped response): report the existing record, start nothing.
                            try:
                                job = app.jobs.get(record['jobId']) if record.get('jobId') else None
                            except Invalid:
                                job = None
                            return self.json({'record': record, 'job': job, 'replayed': True}, 200)
                        return self.json({'record': record, 'job': app.video_start(pid, record['id'], 'generate')}, 202)
                    if len(parts) == 6 and parts[5] == 'resume':
                        self.data()
                        return self.json({'job': app.video_start(pid, parts[4], 'resume')}, 202)
                    if len(parts) == 6 and parts[5] == 'cancel':
                        self.data()
                        return self.json(app.video_cancel(pid, parts[4]))
                    if len(parts) == 6 and parts[5] == 'dismiss':
                        data = self.data()
                        app.video_dismiss(pid, parts[4], data.get('confirmedDashboard') is True)
                        return self.json(store.get(pid))
                if len(parts) == 3:
                    if method == 'GET':
                        return self.json(store.get(pid))
                    if method == 'PUT':
                        data = self.data()
                        return self.json(store.save(pid, data['project'], data['expectedRevision']))
                if len(parts) == 4 and method == 'POST':
                    action = parts[3]
                    if action == 'assets':
                        asset, _ = store.add_stream(pid, query.get('name', [''])[0], query.get('kind', [''])[0], self.rfile, int(self.headers.get('Content-Length', '0')))
                        return self.json(app.asset_metadata(pid, asset))
                    if action == 'voice-record':
                        return self.json(app.voice.record(pid, query.get('key', [''])[0], self.rfile, int(self.headers.get('Content-Length', '0'))))
                    data = self.data()
                    if action == 'brief':
                        return self.json(app.import_brief(pid, data))
                    if action == 'apply-style':
                        return self.json(app.approve_style(pid, data))
                    if action == 'planning-chat':
                        return self.json({'job':app.planning_chat(pid, data)}, 202)
                    if action == 'planning-apply':
                        return self.json(app.apply_planning(pid, data))
                    if action == 'planning-new':
                        return self.json(app.planning.archive(pid))
                    if action == 'planning-scratch':
                        return self.json(app.planning.scratch(pid, data))
                    if action == 'import':
                        asset, _ = store.import_asset(pid, Path(data['path']))
                        return self.json(app.asset_metadata(pid, asset))
                    if action == 'scene-split-apply':
                        return self.json(app.apply_scene_split(pid, data))
                    if action in EPISODE_JOBS:
                        return self.json({'job': app.episode.start(pid, action, data)}, 202)
                    if action in EPISODE_ACTIONS:
                        return self.json(app.episode.apply(pid, action, data))
                    if action in BUILD_JOBS:
                        return self.json({'job': app.build.start(pid, data)}, 202)
                    if action in BUILD_ACTIONS:
                        return self.json(app.build.decide(pid, data))
                    if action == 'production-reshoot':
                        return self.json({'job': app.build.reshoot(pid, data)}, 202)
                    if action == 'production-resume':
                        return self.json({'job': app.build.resume(pid, data)}, 202)
                    if action == 'tool-open':
                        # Only which program: the engine finds this game's editor or OBS itself, never a given path.
                        return self.json(app.toolopen.open(pid, data.get('tool'), self.server.tool_starter))
                    if action == 'line-edit':
                        return self.json(app.lines.edit(pid, data))
                    if action == 'cut-edit':
                        return self.json(app.screens.edit(pid, data))
                    if action == 'cut-sketch':
                        # Paid: only on a press, for the amount the button showed.
                        return self.json({'job': app.screens.sketch(pid, data)}, 202)
                    if action == 'cut-sketch-release':
                        return self.json(app.screens.release(pid, data))
                    if action == 'needs-suggest':
                        return self.json({'job': app.needs.start(pid)}, 202)
                    if action == 'needs-choose':
                        return self.json(app.needs.choose(pid, data))
                    if action == 'needs-decide':
                        return self.json(app.needs.decide(pid))
                    if action == 'voice-tts':
                        return self.json({'job': app.tts.start(pid, data)}, 202)
                    if action == 'voice-tts-fetch':
                        return self.json({'job': app.tts.fetch(pid, data)}, 202)
                    if action == 'voice-tts-release':
                        return self.json(app.tts.release(pid, data))
                    if action == 'footage-capture':
                        return self.json({'job': app.footage.capture(pid, data)}, 202)
                    if action == 'footage-attach':
                        return self.json(app.footage.attach(pid, data))
                    if action == 'footage-clear':
                        return self.json(app.footage.clear(pid, data))
                    if action == 'voice-attach':
                        return self.json(app.voice.attach_file(pid, data))
                    if action == 'materials-match':
                        return self.json({'job': app.materials.match(pid)}, 202)
                    if action == 'episode-render':
                        return self.json({'job': app.assembly.start(pid, data)}, 202)
                    if action == 'episode-publish':
                        return self.json({'job': app.publish.start(pid)}, 202)
                    if action == 'publish-apply':
                        return self.json(app.publish.apply(pid, data))
                    if action in ('style-extract', 'scene-plan', 'scene-split', 'storyboard', 'transcribe', 'highlights', 'render', 'upload', 'preview'):
                        return self.json({'job': app.project_job(pid, action, data)}, 202)
                if parts[3:] == ['upload', 'prepare'] and method == 'POST':
                    data = self.data()
                    return self.json(app.youtube.prepare_upload(store.resolve_export(pid, data['exportId']), data['metadata']))
            if len(parts) == 3 and parts[0] == 'media' and method == 'GET':
                record = next((a for a in store.get(parts[1])['assets'] if a['id'] == parts[2]), None)
                if record and record.get('previewRelativePath'):
                    return self.file(store._resolve(parts[1], record['previewRelativePath'], 'previews'))
                return self.file(store.resolve_asset(parts[1], parts[2]))
            if len(parts) == 2 and parts[0] == 'style-media' and method == 'GET':
                return self.file(store.resolve_style_reference(parts[1]))
            if len(parts) == 4 and parts[:2] == ['api', 'exports'] and method == 'GET':
                return self.file(store.resolve_export(parts[2], parts[3]), query.get('download') == ['1'])
            if len(parts) == 5 and parts[:2] == ['api', 'exports'] and parts[4] in ('shorts', 'thumbnail') and method == 'GET':
                # The vertical video and the thumbnail made beside the export.
                return self.file(store.resolve_export(parts[2], parts[3], parts[4]), query.get('download') == ['1'])
            if len(parts) == 5 and parts[:2] == ['api', 'exports'] and parts[4] == 'open-folder' and method == 'POST':
                # The body is dropped unread: only the file the app made for this export is shown in Explorer.
                self.discard_body()
                toolopen.reveal_file(store.resolve_export(parts[2], parts[3]), self.server.folder_opener)
                return self.json({'ok': True})
            if len(parts) >= 3 and parts[:2] == ['api', 'jobs']:
                if len(parts) == 3 and method == 'GET':
                    return self.json(app.jobs.get(parts[2]))
                if parts[3:] == ['cancel'] and method == 'POST':
                    self.data()
                    return self.json(app.jobs.cancel(parts[2]))
            if parts == ['api', 'styles']:
                if method == 'GET':
                    return self.json(store.styles())
                if method == 'POST':
                    data = self.data()
                    return self.json(store.add_style(data.get('name', ''), data['style']))
            if parts == ['api', 'style-references'] and method == 'POST':
                return self.json(store.add_style_reference(query.get('name', [''])[0], self.rfile, int(self.headers.get('Content-Length', '0'))))
            if parts == ['api', 'settings'] and method == 'PUT':
                return self.json(app.set_settings(self.data()))
            if parts == ['api', 'youtube'] and method == 'GET':
                return self.json(app.youtube.status())
            if parts == ['api', 'youtube', 'inventory'] and method == 'GET':
                return self.json(app.youtube.inventory())
            if parts == ['api', 'youtube', 'disconnect'] and method == 'POST':
                self.data()
                return self.json(app.youtube.disconnect())
            if parts == ['api', 'youtube', 'connect'] and method == 'POST':
                data = self.data()
                client = Path(data['clientPath'])
                if str(client).startswith(('\\\\', '//')) or client.suffix.lower() != '.json':
                    raise Invalid('로컬 OAuth 데스크톱 앱 설정 JSON 파일을 선택해 주세요.')
                job = app.jobs.submit('youtube-connect', lambda progress, cancel: app.youtube.connect(client, progress=progress, cancel=cancel))
                return self.json({'job': job}, 202)
            if method == 'GET' and parts[0] != 'api':
                path = (self.server.web_root / unquote(parsed.path).lstrip('/')).resolve()
                if not path.is_relative_to(self.server.web_root):
                    raise Invalid('잘못된 경로입니다.')
                if not path.is_file():
                    path = self.server.web_root / 'index.html'
                if path.is_file():
                    return self.file(path)
                return self.json({'error': '화면 파일이 없습니다. web 폴더에서 npm ci와 npm run build를 실행해 주세요.'}, 503)
            return self.json({'error': '요청한 항목이 없습니다.'}, 404)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Conflict as exc:
            self.json({'error': str(exc), 'code': 'revision_conflict'}, 409)
        except (Invalid, ValueError, KeyError, TypeError) as exc:
            self.close_connection = True
            payload = {'error': str(exc)}
            if getattr(exc, 'code', None):
                payload['code'] = exc.code
            self.json(payload, 400)
        except YouTubeError as exc:
            self.close_connection = True
            self.json({'error': str(exc), 'code': getattr(exc, 'code', None)}, 400)
        except AIError as exc:
            self.close_connection = True
            # ai: which AI the AI choice was calling, so the screen can offer its settings.
            self.json({'error': str(exc), 'code': exc.code, 'ai': exc.ai}, 400)
        except (OSError, RuntimeError) as exc:
            self.close_connection = True
            self.json({'error': str(exc)}, 500)

    def file(self, path, download=False):
        path = Path(path)
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        requested = self.headers.get('Range')
        if requested:
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', requested.strip())
            valid = bool(match and (match[1] or match[2]))
            if valid:
                if match[1]:
                    start = int(match[1])
                    end = min(size - 1, int(match[2])) if match[2] else size - 1
                else:
                    start = max(0, size - int(match[2]))
                valid = 0 <= start <= end < size
            if not valid:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.common_headers()
        self.send_header('Content-Type', CONTENT_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
                         or 'application/octet-stream')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(end - start + 1))
        if status == 206:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        if download:
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(path.name))
        self.end_headers()
        with path.open('rb') as stream:
            stream.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = stream.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def make_server(studio, port=0, web_root=None):
    server = http.server.ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.daemon_threads = True
    server.studio = studio
    server.launch_token = secrets.token_urlsafe(32)
    server.session_token = secrets.token_urlsafe(32)
    server.web_root = Path(web_root or Path(__file__).resolve().parents[1] / 'web' / 'dist').resolve()
    server.manual_opener = None
    server.tool_starter = None    # None: toolopen.start_detached
    server.folder_opener = None   # None: Explorer (toolopen.reveal_file)
    return server
