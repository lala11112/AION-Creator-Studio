"""OBS recording of the Unity window while the agent works (obs-websocket v5 on this PC).

AION starts and stops the recording itself; it never stops a recording it did not start, and it puts back the
program scene it switched away from. The recorded file stays where OBS saved it.
"""
import logging
import time
from pathlib import Path

from .secret_store import SecretError, read_json_secret, write_json_secret
from .store import Invalid, now

HOST, PORT = 'localhost', 4455
OWN_SLACK = 10  # seconds a recording may be shorter than AION's own and still be the one AION started
# OBS counts encoded frames, which fall behind wall time under encoder lag: a share of the elapsed time is tolerated too.
OWN_DRIFT = .1
CLOSE_WAIT = 15  # seconds OBS may take to close the file after StopRecord answers


class ObsPassword:
    """The obs-websocket server password, kept with DPAPI like the fal key, so OBS authentication can stay on."""

    def __init__(self, root):
        self.path = Path(root) / 'obs' / 'password.dpapi'

    def is_set(self):
        return self.path.is_file()

    def load(self):
        if not self.path.is_file():
            return ''
        try:
            return str(read_json_secret(self.path).get('password') or '')
        except (SecretError, OSError, ValueError):
            return ''

    def save(self, value):
        if not isinstance(value, str) or len(value) > 256:
            raise Invalid('OBS 비밀번호를 확인해 주세요.')
        if not value:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_json_secret(self.path, {'password': value})


def connect(password=''):
    import obsws_python  # loaded only when OBS is used
    # The library logs full tracebacks (and its client repr includes the password) on every refused connection;
    # AION reports OBS problems as one Korean sentence instead.
    logging.getLogger('obsws_python').setLevel(logging.CRITICAL + 1)
    return obsws_python.ReqClient(host=HOST, port=PORT, password=password, timeout=3)


_connect = connect


class ObsAuthError(Invalid):
    """OBS answered but refused the websocket password (or wants one AION does not have)."""


class ObsRecorder:
    def __init__(self, client_factory=_connect, scene=''):
        self._factory = client_factory
        self.scene = scene

    def _client(self):
        try:
            return self._factory()
        except Exception as exc:
            # obsws_python: "authentication enabled but no password provided" / "failed to identify client ..."
            if any(word in str(exc) for word in ('authentication', 'identify')):
                raise ObsAuthError('OBS 웹소켓 비밀번호가 맞지 않아요. OBS › 도구 › WebSocket 서버 설정의 서버 비밀번호를 '
                                   '고급 설정에 넣어 주세요. 인증은 켜 둔 채로 쓰세요.') from exc
            raise Invalid('OBS에 연결하지 못했어요. OBS를 켜고 웹소켓 서버(4455)가 켜져 있는지 확인해 주세요.') from exc

    def check(self):
        """Connect once; raises ObsAuthError for a password problem, Invalid when OBS cannot be reached."""
        self._close(self._client())

    def available(self):
        try:
            self.check()
            return True
        except Invalid:
            return False

    def start(self):
        client = self._client()
        try:
            if client.get_record_status().output_active:
                raise Invalid('OBS가 이미 녹화 중이에요. 그 녹화를 끝낸 뒤 다시 시작해 주세요.')
            previous = None
            if self.scene:
                if self.scene not in [s.get('sceneName') for s in client.get_scene_list().scenes]:
                    raise Invalid(f"OBS에 '{self.scene}' 장면이 없어요. 고급 설정에서 개발 과정 녹화 장면을 다시 골라 주세요.")
                previous = client.get_current_program_scene().current_program_scene_name
                client.set_current_program_scene(self.scene)
            epoch = time.time()
            try:
                client.start_record()
            except Exception as exc:
                self._undo_start(client, previous)
                raise Invalid('OBS 녹화를 시작하지 못했어요. OBS 화면을 확인해 주세요.') from exc
            return {'startedAt': now(), 'startedEpoch': epoch, 'previousScene': previous}
        finally:
            self._close(client)

    @staticmethod
    def _undo_start(client, previous):
        try:
            if client.get_record_status().output_active:
                client.stop_record()  # it began although the request failed; it is ours to stop
        except Exception:
            pass
        if previous:
            client.set_current_program_scene(previous)

    def stop(self, started):
        client = self._client()
        try:
            status = client.get_record_status()
            elapsed = time.time() - started.get('startedEpoch', time.time())
            # Stopped by the user, or a newer recording someone started since: not AION's to stop.
            if not status.output_active or status.output_duration / 1000 + max(OWN_SLACK, elapsed * OWN_DRIFT) < elapsed:
                return {'path': None, 'stoppedAt': now(),
                        'error': 'OBS 녹화가 도중에 멈췄거나 바뀌어서 딸깍 PD가 끄지 않았어요. 녹화 파일은 OBS에서 확인해 주세요.'}
            try:
                path = client.stop_record().output_path
            except Exception as exc:
                raise Invalid('OBS 녹화를 끝내지 못했어요. OBS에서 직접 녹화를 멈춰 주세요.') from exc
            # StopRecord answers while OBS is still closing the file; the next dev scene's start would be refused.
            deadline = time.time() + CLOSE_WAIT
            while client.get_record_status().output_active and time.time() < deadline:
                time.sleep(.25)
            return {'path': path, 'stoppedAt': now()}
        finally:
            if started.get('previousScene'):
                client.set_current_program_scene(started['previousScene'])
            self._close(client)

    @staticmethod
    def _close(client):
        try:
            client.disconnect()
        except Exception:
            pass
