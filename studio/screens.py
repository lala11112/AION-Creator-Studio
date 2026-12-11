"""What is on screen while a line is spoken: one cut's words, changed from the lines view, and a picture of it.

A cut says in words what the screen shows (episode_prompts.py); the lines view shows those words beside each line
and lets the creator change them there. A picture of a cut is one paid fal.ai request (paid.py), made only on a
press for the amount shown: a sketch to judge the plan by, never footage. It is drawn from the cut's words as they
were then, and says so when the words have changed since. The picture model and its price are the settings' (images.py).
"""
from pathlib import Path

from . import images, paid
from .store import CUT_CAMERAS, GAME_SOURCES, Invalid, identifier, now

JOB = 'cut-sketch'
MAX_CONTENT = 300
BUSY = {'episode-draft': '줄거리를 받는 중에는 화면을 고칠 수 없어요. 끝난 뒤에 다시 해 주세요.'}
GONE = '그 사이에 대본이 바뀌었어요. 다시 열어 주세요.'
AUTO_CUT = 'AI가 만드는 과정은 앱이 알아서 찍어요. 고칠 내용이 없어요.'
NO_KEY = 'fal.ai 키를 연결하면 화면을 그림으로 미리 볼 수 있어요.'
IMAGE_FILES = ('.png', '.jpg', '.jpeg', '.webp')
GAME_WORDS = ('One frame of a video game as it is seen on screen: {content}. {about}A 16:9 gameplay screenshot of a '
              'stylized 3D game, a clear composition with the main subject large in the frame. No captions, no '
              'subtitles, no user interface text, no watermark.')
FILM_WORDS = ('One frame of a YouTube video: {content}. {about}A clean, well-lit 16:9 still with the main subject large '
              'in the frame. No captions, no subtitles, no watermark.')


def find_cut(project, cut_id):
    """→ (scene, cut) of the cut with this id."""
    for scene in project.get('scenes') or []:
        for cut in scene.get('cuts') or []:
            if cut.get('id') == cut_id:
                return scene, cut
    raise Invalid(GONE)


def sketch_payload(scene, cut, series, model=images.DEFAULT):
    about = (series or {}).get('description') or ''
    about = f'The game: {about[:200].rstrip(". ")}. Scene: {scene.get("title") or ""}. ' if about else ''
    words = GAME_WORDS if cut.get('source') in GAME_SOURCES else FILM_WORDS
    return images.payload(model, words.format(content=(cut.get('content') or '').rstrip('. '), about=about), '16:9')


class ScreenService:
    def __init__(self, studio, client=None, poll=3, deadline=600):
        self.studio = studio
        self.client = client or (lambda: studio.fal.client())
        self.poll, self.deadline = poll, deadline

    def _refuse_busy(self, project_id):
        for job in self.studio.jobs.active_in_project(project_id):
            if job['kind'] in BUSY:
                raise Invalid(BUSY[job['kind']])

    def edit(self, project_id, data):
        """Change what one cut shows: its words and, for a cut the app films in the game, its camera."""
        if not isinstance(data, dict) or not isinstance(data.get('cutId'), str):
            raise Invalid('할 수 없는 일이에요.')
        content = data.get('content')
        content = ' '.join(content.split()) if isinstance(content, str) else ''
        if not 1 <= len(content) <= MAX_CONTENT:
            raise Invalid(f'화면에 무엇이 보이는지 {MAX_CONTENT}자 안으로 써 주세요.')
        camera = data.get('camera')
        if camera is not None and camera not in CUT_CAMERAS:
            raise Invalid('카메라를 다시 골라 주세요.')
        self._refuse_busy(project_id)

        def apply(project):
            _, cut = find_cut(project, data['cutId'])
            if cut.get('source') == 'dev':
                raise Invalid(AUTO_CUT)
            cut['content'] = content
            if 'camera' in data:
                cut['camera'] = camera if cut.get('source') in GAME_SOURCES else None
            project.setdefault('episode', {})['linesEditedAt'] = now()     # a new outline would replace this edit
        # Not store.save: like an edited line, an edited screen keeps the episode confirmed.
        return self.studio.store.mutate(project_id, apply)

    # A picture of one cut.

    def folder(self, project_id):
        return self.studio.store.project_dir(project_id) / 'sketches'

    def _record(self, project_id, cut_id, **fields):
        def apply(project):
            record = project.setdefault('sketches', {}).setdefault(cut_id, {})
            for key, value in fields.items():
                if key == 'request' and isinstance(value, dict) and value:
                    record.setdefault('request', {}).update(value)
                else:
                    record[key] = value
        project = self.studio.store.mutate(project_id, apply)
        return project['sketches'][cut_id]

    def sketch(self, project_id, data):
        if not isinstance(data, dict) or not isinstance(data.get('cutId'), str):
            raise Invalid('할 수 없는 일이에요.')
        cut_id = identifier(data['cutId'])
        project = self.studio.store.get(project_id)
        scene, cut = find_cut(project, cut_id)
        if cut.get('source') == 'dev':
            raise Invalid(AUTO_CUT)
        record = (project.get('sketches') or {}).get(cut_id) or {}
        state = (record.get('request') or {}).get('state')
        if state == 'submitting':
            raise Invalid(paid.UNSURE)
        resumed = state == 'pending'            # sent before, its answer not fetched yet: nothing new is paid
        usd = images.price(self.studio.settings)
        if data.get('confirmUsd') != (0 if resumed else usd):
            raise Invalid('금액이 바뀌었어요. 새 금액을 확인한 뒤 다시 눌러 주세요.')
        if not self.studio.fal.keys.status().get('connected'):
            raise Invalid(NO_KEY)
        series = self.studio.series.of_project(project)
        model = images.chosen(self.studio.settings)
        payload, content = sketch_payload(scene, cut, series, model), cut.get('content') or ''
        if not resumed:
            self._record(project_id, cut_id, request={}, content=content)   # a new picture is a new request

        def run(progress, cancel):
            progress(.1, '화면을 그림으로 그리는 중')
            client = self.client()
            now_record = (self.studio.store.get(project_id).get('sketches') or {}).get(cut_id) or {}
            result = paid.answer(client, now_record.get('request'),
                                 lambda **fields: self._record(project_id, cut_id, request=fields)['request'],
                                 lambda: self.studio.store.mutate(project_id, lambda p: p['sketches'][cut_id].update(request={})),
                                 model, payload, usd, lambda: self.studio.check_cancel(cancel),
                                 poll=self.poll, deadline=self.deadline)
            url = paid.file_url(result, 'images')
            if not url:
                raise Invalid('그림을 받지 못했어요.')
            tail = '.' + url.split('?')[0].rsplit('.', 1)[-1].lower()
            name = cut_id + (tail if tail in IMAGE_FILES else '.png')
            folder = self.folder(project_id)
            folder.mkdir(parents=True, exist_ok=True)
            part = folder / (name + '.part')
            client.download(url, part)
            part.replace(folder / name)
            self._record(project_id, cut_id, file=name, at=now())
            return {'cutId': cut_id}

        return self.studio.jobs.submit(JOB, run, project_id, cut_id)

    def release(self, project_id, data):
        """The creator checked fal.ai and chose to send an uncertain or failed request again (it may be billed twice)."""
        cut_id = identifier((data or {}).get('cutId'))

        def apply(project):
            record = (project.get('sketches') or {}).get(cut_id)
            if record and (record.get('request') or {}).get('state') in ('submitting', 'failed'):
                record['request'] = {}
        return self.studio.store.mutate(project_id, apply)

    def path(self, project_id, cut_id):
        record = (self.studio.store.get(project_id).get('sketches') or {}).get(identifier(cut_id)) or {}
        name = record.get('file')
        path = self.folder(project_id) / Path(name).name if name else None
        if not path or not path.is_file():
            raise Invalid('이 화면에는 아직 그림이 없어요.')
        return path
