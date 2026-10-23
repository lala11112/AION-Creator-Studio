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

from .ai import AIService
from .jobs import JobManager
from .media import MediaEngine
from .store import Conflict, Invalid, ProjectStore, atomic_json, now, uid
from .youtube import YouTubeService
from .brief import document_snapshot, reapply_candidates
from .planning import PlanningStore, build_packet, parse_reply
from .subscriptions import Subscriptions
from .fonts import font_catalog, validate_font


class Studio:
    def __init__(self, root, ai=None, media=None, youtube=None, media_config=None):
        self.store = ProjectStore(root)
        self.root = self.store.root
        self.jobs = JobManager(root)
        self.settings_path = self.root / 'settings.json'
        self.settings = json.loads(self.settings_path.read_text(encoding='utf-8')) if self.settings_path.exists() else {'provider': 'codex'}
        self.ai = ai or AIService(self.settings, self.root / 'ai')
        self.media = media or MediaEngine(config_path=media_config)
        self.youtube = youtube or YouTubeService(self.root)
        self.settings_lock = threading.RLock()
        self.planning = PlanningStore(self.store)
        self.subscriptions = Subscriptions(self.root, self.ai)

    def public_settings(self):
        return {k: v for k, v in self.settings.items() if k != 'apiKey'} | {'apiConfigured': bool(self.settings.get('apiKey'))}

    def set_settings(self, values):
        with self.settings_lock:
            allowed = {'provider', 'codexPath', 'model', 'apiKey', 'apiModel', 'uiFontFamily', 'chatProvider'}
            updated = {**self.settings, **{k: v for k, v in values.items() if k in allowed}}
            if updated.get('provider') not in ('codex', 'api'):
                raise Invalid('AI 연결 방식을 확인해 주세요.')
            for key in allowed:
                if key in updated and (not isinstance(updated[key], str) or len(updated[key]) > 4096):
                    raise Invalid('AI 설정을 확인해 주세요.')
            if 'uiFontFamily' in updated:
                validate_font(updated['uiFontFamily'])
            if updated.get('chatProvider', 'codex') not in ('codex', 'claude', 'gemini'):
                raise Invalid('기획 AI를 선택해 주세요.')
            service = AIService(updated, self.root / 'ai')
            # API key lives in this process only. Never persist it as plaintext.
            atomic_json(self.settings_path, {k: v for k, v in updated.items() if k != 'apiKey'})
            self.settings = updated
            self.ai = service
            self.subscriptions.ai = service
            return self.public_settings()

    def bootstrap(self):
        ai = self.ai.status()
        media = {'available': Path(self.media.ffmpeg).is_file(),
                 'transcription': bool(self.media.config.get('fasterWhisperPython') or self.media.config.get('python')),
                 'message': '설치된 로컬 영상 도구를 사용합니다.'}
        return {'projects': self.store.list(), 'styles': self.store.styles(), 'settings': self.public_settings(),
                'capabilities': {**ai.get('capabilities', {}), 'ai': ai, 'media': media},
                'youtube': self.youtube.status()}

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
        packet = build_packet(data.get('message'), text, history)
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
                self.planning.fail(project_id, message['id'], str(exc), cancel.is_set())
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
            if kind == 'scene-plan':
                if not scene:
                    raise Invalid('장면을 선택해 주세요.')
                result = ai.plan_scene(scene, snapshot['style'], progress=progress, cancel=cancel)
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
                record = store.register_export(project_id, result['path'], result['duration'], result.get('validation', {}), snapshot['revision'])
                return {'export': record}
            if kind == 'upload':
                path = store.resolve_export(project_id, data['exportId'])
                result = self.youtube.upload(path, data['metadata'], data['confirmationToken'], progress=progress, cancel=cancel)
                # Retain a confirmed receipt even if a late cancellation follows a completed upload.
                store.mutate(project_id, lambda p: next(e for e in p['exports'] if e['id'] == data['exportId']).update(youtube=result))
                return result
            raise Invalid('지원하지 않는 작업입니다.')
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
            self.json({'error': '로컬 앱 주소로 접속해 주세요.'}, 403)
            return False
        origin = self.headers.get('Origin')
        if origin is not None and origin not in {'http://' + h for h in hosts}:
            self.close_connection = True
            self.json({'error': '다른 사이트에서 요청할 수 없습니다.'}, 403)
            return False
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            self.close_connection = True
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
            if method == 'POST' and parts == ['api', 'shutdown']:
                self.data()
                self.json({'closing': True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if method == 'GET' and parts == ['api', 'fonts']:
                return self.json({'fonts':font_catalog()})
            if method == 'GET' and parts == ['api', 'connections']:
                return self.json({'connections':app.subscriptions.list()})
            if len(parts) == 4 and parts[:2] == ['api', 'connections'] and parts[3] == 'check' and method == 'POST':
                self.data()
                return self.json(app.subscriptions.check(parts[2]))
            if parts == ['api', 'projects'] and method == 'POST':
                data = self.data()
                return self.json(store.create(data.get('title', ''), data.get('mode')))
            if len(parts) >= 3 and parts[:2] == ['api', 'projects']:
                pid = parts[2]
                if len(parts) == 4 and parts[3] == 'planning' and method == 'GET':
                    return self.json(app.get_planning(pid))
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
                    if action in ('style-extract', 'scene-plan', 'storyboard', 'transcribe', 'highlights', 'render', 'upload', 'preview'):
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
            self.json({'error': str(exc)}, 400)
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
        self.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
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
    return server
