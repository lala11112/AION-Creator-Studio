"""OBS recording of the Unity window while the agent works (obs-websocket v5 on this PC).

AION starts and stops the recording itself; it never stops a recording it did not start, and it puts back the
program scene it switched away from. The recorded file stays where OBS saved it.
"""
import logging
import time

from .store import Invalid, now

HOST, PORT = 'localhost', 4455
OWN_SLACK = 10  # seconds a recording may be shorter than AION's own and still be the one AION started
CLOSE_WAIT = 15  # seconds OBS may take to close the file after StopRecord answers


def _connect():
    import obsws_python  # loaded only when OBS is used
    # The library logs full tracebacks (and its client repr includes the password) on every refused connection;
    # AION reports OBS problems as one Korean sentence instead.
    logging.getLogger('obsws_python').setLevel(logging.CRITICAL + 1)
    return obsws_python.ReqClient(host=HOST, port=PORT, password='', timeout=3)


class ObsRecorder:
    def __init__(self, client_factory=_connect, scene=''):
        self._factory = client_factory
        self.scene = scene

    def _client(self):
        try:
            return self._factory()
        except Exception as exc:  # refused socket, handshake or auth errors all mean the same to the user
            raise Invalid('OBS에 연결하지 못했어요. OBS를 켜고 웹소켓 서버(4455)가 켜져 있는지 확인해 주세요.') from exc

    def available(self):
        try:
            self._close(self._client())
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
            if not status.output_active or status.output_duration / 1000 + OWN_SLACK < elapsed:
                return {'path': None, 'stoppedAt': now(),
                        'error': 'OBS 녹화가 도중에 멈췄거나 바뀌어서 AION이 끄지 않았어요. 녹화 파일은 OBS에서 확인해 주세요.'}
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
