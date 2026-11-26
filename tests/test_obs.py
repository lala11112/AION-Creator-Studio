import time
import unittest
from types import SimpleNamespace

from studio.obs import ObsRecorder
from studio.store import Invalid


class FakeObs:
    def __init__(self, recording=False, stop_fails=False, start_fails=None, stopping=0):
        self.calls = []
        self.recording = recording
        self.stop_fails = stop_fails
        self.start_fails = start_fails  # None, 'before' (nothing recorded) or 'after' (recording began anyway)
        self.stopping = stopping  # status checks that still report active after stop_record answers (file closing)
        self.closing = 0
        self.scene = '평소 장면'
        self.scenes = ['평소 장면', 'AION 개발 녹화']
        self.began = time.time()

    def get_record_status(self):
        if self.closing:
            self.closing -= 1
            return SimpleNamespace(output_active=True, output_duration=int((time.time() - self.began) * 1000))
        return SimpleNamespace(output_active=self.recording, output_duration=int((time.time() - self.began) * 1000))

    def get_scene_list(self):
        return SimpleNamespace(scenes=[{'sceneName': name} for name in self.scenes])

    def get_current_program_scene(self):
        return SimpleNamespace(current_program_scene_name=self.scene)

    def set_current_program_scene(self, name):
        self.calls.append(('scene', name))
        self.scene = name

    def start_record(self):
        self.calls.append(('start',))
        if self.start_fails == 'before':
            raise RuntimeError('start failed')
        self.recording = True
        self.began = time.time()
        if self.start_fails == 'after':
            raise TimeoutError('no response')

    def stop_record(self):
        self.calls.append(('stop',))
        if self.stop_fails:
            raise RuntimeError('stop failed')
        self.recording = False
        self.closing = self.stopping
        return SimpleNamespace(output_path='D:/HaijakMedia/2026-11-03 10-00-00.mp4')

    def disconnect(self):
        pass


def refused():
    raise ConnectionRefusedError('no obs')


class ObsRecorderTest(unittest.TestCase):
    def test_start_and_stop_returns_the_file(self):
        obs = FakeObs()
        recorder = ObsRecorder(lambda: obs)
        started = recorder.start()
        self.assertTrue(started['startedAt'])
        stopped = recorder.stop(started)
        self.assertEqual(stopped['path'], 'D:/HaijakMedia/2026-11-03 10-00-00.mp4')
        self.assertEqual(obs.calls, [('start',), ('stop',)])

    def test_next_scene_can_record_right_after_a_stop(self):
        # In the 11/3 demo run scene 4 was refused with "이미 녹화 중": OBS still reported the recording active while
        # it closed scene 3's file, and the next dev scene asked to record in that moment.
        obs = FakeObs(stopping=2)
        recorder = ObsRecorder(lambda: obs)
        recorder.stop(recorder.start())
        self.assertTrue(recorder.start()['startedAt'])
        self.assertEqual(obs.calls, [('start',), ('stop',), ('start',)])

    def test_never_touches_a_recording_already_running(self):
        obs = FakeObs(recording=True)
        with self.assertRaises(Invalid) as caught:
            ObsRecorder(lambda: obs).start()
        self.assertIn('이미 녹화 중', str(caught.exception))
        self.assertEqual(obs.calls, [])

    def test_switches_scene_and_restores_it(self):
        obs = FakeObs()
        recorder = ObsRecorder(lambda: obs, scene='AION 개발 녹화')
        started = recorder.start()
        self.assertEqual(obs.scene, 'AION 개발 녹화')
        recorder.stop(started)
        self.assertEqual(obs.scene, '평소 장면')

    def test_scene_restored_even_when_stop_fails(self):
        obs = FakeObs(stop_fails=True)
        recorder = ObsRecorder(lambda: obs, scene='AION 개발 녹화')
        started = recorder.start()
        with self.assertRaises(Invalid):
            recorder.stop(started)
        self.assertEqual(obs.scene, '평소 장면')

    def test_missing_scene_is_refused_before_recording(self):
        obs = FakeObs()
        with self.assertRaises(Invalid) as caught:
            ObsRecorder(lambda: obs, scene='지운 장면').start()
        self.assertIn('지운 장면', str(caught.exception))
        self.assertEqual(obs.calls, [])

    def test_failed_start_puts_the_scene_back(self):
        # Review finding: the scene stayed switched when start_record failed.
        obs = FakeObs(start_fails='before')
        with self.assertRaises(Invalid):
            ObsRecorder(lambda: obs, scene='AION 개발 녹화').start()
        self.assertEqual(obs.scene, '평소 장면')
        self.assertNotIn(('stop',), obs.calls)

    def test_start_that_answers_late_is_stopped(self):
        # Review finding: a recording that began despite an error was left running.
        obs = FakeObs(start_fails='after')
        with self.assertRaises(Invalid):
            ObsRecorder(lambda: obs, scene='AION 개발 녹화').start()
        self.assertFalse(obs.recording)
        self.assertEqual(obs.scene, '평소 장면')

    def test_never_stops_a_recording_it_did_not_start(self):
        # Review finding: the user stopped AION's recording and started their own; AION stopped theirs.
        obs = FakeObs()
        recorder = ObsRecorder(lambda: obs)
        started = recorder.start()
        started['startedEpoch'] -= 60  # AION started a minute ago; the running recording is only seconds old
        stopped = recorder.stop(started)
        self.assertTrue(obs.recording)
        self.assertNotIn(('stop',), obs.calls)
        self.assertIsNone(stopped['path'])
        self.assertIn('OBS', stopped['error'])
        obs.recording = False
        self.assertIsNone(ObsRecorder(lambda: obs).stop(ObsRecorder(lambda: FakeObs()).start())['path'])

    def test_obs_not_running(self):
        recorder = ObsRecorder(refused)
        self.assertFalse(recorder.available())
        with self.assertRaises(Invalid) as caught:
            recorder.start()
        self.assertIn('OBS', str(caught.exception))
        self.assertTrue(ObsRecorder(lambda: FakeObs()).available())

    def test_a_refused_password_is_reported_as_a_password_problem(self):
        # Security review: AION always sent an empty password, so OBS authentication had to be switched off.
        def wrong_password():
            raise RuntimeError('failed to identify client with the server, please check connection settings')
        with self.assertRaisesRegex(Invalid, '비밀번호'):
            ObsRecorder(wrong_password).check()
        with self.assertRaisesRegex(Invalid, 'OBS에 연결하지 못했어요'):
            ObsRecorder(refused).check()

    def test_the_saved_websocket_password_is_kept_protected_and_sent(self):
        import tempfile
        from unittest.mock import patch
        from studio.obs import ObsPassword, connect
        with tempfile.TemporaryDirectory() as root, \
                patch('studio.secret_store.protect', side_effect=lambda b, *a: b), \
                patch('studio.secret_store.unprotect', side_effect=lambda b: b):
            store = ObsPassword(root)
            self.assertEqual((store.is_set(), store.load()), (False, ''))
            store.save('hunter2')
            self.assertEqual((store.is_set(), store.load()), (True, 'hunter2'))
            with patch('obsws_python.ReqClient') as client:
                connect(store.load())
            self.assertEqual(client.call_args.kwargs['password'], 'hunter2')
            store.save('')
            self.assertFalse(store.is_set())

    def test_a_long_recording_that_lags_behind_wall_time_is_still_ours(self):
        # Red team: OBS counts encoded frames; 12 s of encoder lag over 40 minutes left AION's own recording running.
        obs = FakeObs()
        recorder = ObsRecorder(lambda: obs)
        started = recorder.start()
        started['startedEpoch'] -= 40 * 60
        obs.began = time.time() - 40 * 60 + 12
        self.assertEqual(recorder.stop(started)['path'], 'D:/HaijakMedia/2026-11-03 10-00-00.mp4')
        self.assertFalse(obs.recording)


if __name__ == '__main__':
    unittest.main()
