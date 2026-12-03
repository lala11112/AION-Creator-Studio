"""Bounded background work with cancellation and honest restart recovery."""
import copy
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .store import Invalid, atomic_json, identifier, now, uid

# Heavy local work (ffmpeg, speech recognition) keeps the small pool. Everything else mostly waits on another
# program or service (fal queues, uploads, OAuth, AI CLIs, Unity) and gets its own pool, so an hour-long wait
# never leaves a render or a quick AI call sitting in 'queued' (bulkhead).
CPU_KINDS = frozenset({'render', 'preview', 'transcribe', 'highlights', 'episode-render'})


class CancelSignal(threading.Event):
    """Cancellation token passed to job functions.

    `closing` is True only when the whole app is shutting down. Remote, billable work
    (fal.ai generations) must then stop polling without cancelling the remote request.
    A user's cancel leaves `closing` False.
    """

    def __init__(self):
        super().__init__()
        self.closing = False


class JobManager:
    def __init__(self, root, workers=2, waiting_workers=6):
        self.directory = Path(root) / 'jobs'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.jobs = {}
        self.events = {}
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='creator-job')
        self.waiting = ThreadPoolExecutor(max_workers=waiting_workers, thread_name_prefix='creator-wait')
        # Jobs the closed app interrupted, so their owners can settle half-done work (e.g. a paid request in flight).
        self.interrupted = []
        for path in self.directory.glob('*.json'):
            try:
                job = json.loads(path.read_text(encoding='utf-8'))
                if job['status'] in ('queued', 'running'):
                    job.update(status='failed', error='앱이 종료되어 작업이 중단됐습니다. 결과를 확인하고 다시 실행해 주세요.', message='중단된 작업')
                    atomic_json(path, job)
                    self.interrupted.append(copy.deepcopy(job))
                self.jobs[job['id']] = job
            except (ValueError, KeyError):
                continue

    def _save(self, job):
        job['updatedAt'] = now()
        atomic_json(self.directory / (job['id'] + '.json'), job)

    def submit(self, kind, function, project_id=None, resource_id=None, exclusive=False):
        """exclusive: no other job of any kind may run on this resource (e.g. two voice jobs attaching the same line)."""
        with self.lock:
            # Avoid two render jobs fighting for one project's output state.
            if any(j.get('projectId') == project_id and j.get('resourceId') == resource_id and (exclusive or j['kind'] == kind)
                   and j['status'] in ('queued', 'running') for j in self.jobs.values()):
                raise Invalid('같은 작업이 진행 중입니다. 완료하거나 취소한 뒤 다시 실행해 주세요.')
            job = {'id': uid(), 'kind': kind, 'projectId': project_id, 'resourceId': resource_id, 'status': 'queued',
                   'progress': 0, 'message': '기다리는 중', 'createdAt': now()}
            self.jobs[job['id']] = job
            event = self.events[job['id']] = CancelSignal()
            self._save(job)
            (self.executor if kind in CPU_KINDS else self.waiting).submit(self._run, job, function, event)
            return copy.deepcopy(job)

    def _run(self, job, function, cancel):
        def progress(fraction, message):
            with self.lock:
                job.update(progress=max(0, min(1, float(fraction))), message=str(message))
                self._save(job)
        try:
            with self.lock:
                if cancel.is_set():
                    job['status'] = 'cancelled'
                    self._save(job)
                    return
                job.update(status='running', message='진행 중')
                self._save(job)
            result = function(progress, cancel)
            with self.lock:
                # Once a function has safely committed a result it succeeds even if
                # a late cancel raced its return. Cancellation before commit raises.
                job.update(status='succeeded', result=result, progress=1, message='완료')
                self._save(job)
        except Exception as exc:
            with self.lock:
                job.update(status='cancelled' if cancel.is_set() else 'failed',
                           message='취소됨' if cancel.is_set() else '작업 실패', error=str(exc),
                           errorCode=getattr(exc, 'code', None))
                self._save(job)
        finally:
            with self.lock:
                self.events.pop(job['id'], None)

    def get(self, job_id):
        with self.lock:
            job = self.jobs.get(identifier(job_id))
            if not job:
                raise Invalid('작업을 찾을 수 없습니다.')
            return copy.deepcopy(job)

    def active_for(self, project_id, resource_id):
        """The queued or running job for one resource, whatever its kind (one owner per resource)."""
        with self.lock:
            return next((copy.deepcopy(j) for j in self.jobs.values()
                         if j.get('projectId') == project_id and j.get('resourceId') == resource_id and j['status'] in ('queued', 'running')), None)

    def active_in_project(self, project_id):
        """Every queued or running job of one project, whatever its kind or resource."""
        with self.lock:
            return [copy.deepcopy(j) for j in self.jobs.values()
                    if j.get('projectId') == project_id and j['status'] in ('queued', 'running')]

    def latest(self, project_id, kind):
        """The newest job of one kind in a project, finished or not."""
        with self.lock:
            found = [j for j in self.jobs.values() if j.get('projectId') == project_id and j['kind'] == kind]
            return copy.deepcopy(max(found, key=lambda j: j['createdAt'])) if found else None

    def cancel(self, job_id):
        with self.lock:
            job = self.get(job_id)
            event = self.events.get(job_id)
            if event:
                event.set()
                self.jobs[job_id]['message'] = '취소 요청됨 — 처리 중인 단계를 정리하고 있습니다.'
                self._save(self.jobs[job_id])
            return self.get(job_id)

    def shutdown(self):
        with self.lock:
            for event in self.events.values():
                event.closing = True
                event.set()
        self.executor.shutdown(wait=True, cancel_futures=False)
        self.waiting.shutdown(wait=True, cancel_futures=False)
