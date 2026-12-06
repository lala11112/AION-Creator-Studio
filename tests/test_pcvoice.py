import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from studio import pcvoice
from studio.pcvoice import PcVoiceError

TEXT = '기둥을 세웠어요'
ODD = ['"; Remove-Item -Recurse C:\\ ; "', "it's $(Get-Date) `n done", '$env:AION_PCVOICE_OUT', '\'; exit 1; \'']


class FakeRun:
    """subprocess.run stand-in: records each call; for a speak call it reads the text file and writes the WAV."""

    def __init__(self, code=0, audio=b'RIFF....WAVE', stdout=''):
        self.code, self.audio, self.stdout = code, audio, stdout
        self.calls, self.texts = [], []

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        env = kwargs.get('env') or {}
        if 'AION_PCVOICE_TEXT' in env:
            text_file = Path(env['AION_PCVOICE_TEXT'])
            self.texts.append(text_file.read_text(encoding='utf-8'))
            if self.audio is not None:
                Path(env['AION_PCVOICE_OUT']).write_bytes(self.audio)
        return subprocess.CompletedProcess(args, self.code, stdout=self.stdout, stderr='')


class PcVoiceTest(unittest.TestCase):
    def setUp(self):
        pcvoice._voice = None
        self.addCleanup(setattr, pcvoice, '_voice', None)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name) / 'line.wav'

    def test_synthesize_passes_text_by_file_not_command_line(self):
        run = FakeRun()
        pcvoice.synthesize(TEXT, self.out, 'Microsoft Heami Desktop', run=run)
        args, kwargs = run.calls[0]
        self.assertEqual(args, [str(pcvoice.POWERSHELL), '-NoProfile', '-NonInteractive', '-Command', pcvoice.SPEAK_COMMAND])
        self.assertFalse(any(TEXT in a for a in args))
        self.assertNotIn('-ExecutionPolicy', args)
        env = kwargs['env']
        self.assertEqual((env['AION_PCVOICE_OUT'], env['AION_PCVOICE_NAME']), (str(self.out), 'Microsoft Heami Desktop'))
        self.assertEqual(run.texts, [TEXT])
        self.assertEqual(Path(env['AION_PCVOICE_TEXT']).parent, self.out.parent)
        self.assertFalse(Path(env['AION_PCVOICE_TEXT']).exists())  # the text file is gone afterwards
        self.assertEqual(kwargs['creationflags'], getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertTrue(self.out.is_file())

    def test_the_command_is_the_same_for_any_text(self):
        # A line is spoken as text, never run: quotes, $(), backticks and '; Remove-Item' only travel in the text file.
        run = FakeRun()
        for text in ODD:
            pcvoice.synthesize(text, self.out, 'Microsoft Heami Desktop', run=run)
        commands = [args for args, _ in run.calls]
        self.assertEqual(commands, [commands[0]] * len(ODD))
        self.assertEqual(commands[0][-1], pcvoice.SPEAK_COMMAND)
        self.assertEqual(run.texts, ODD)

    def test_synthesize_failure(self):
        for run in (FakeRun(code=1), FakeRun(audio=b''), FakeRun(audio=None)):
            self.out.unlink(missing_ok=True)
            with self.assertRaises(PcVoiceError) as caught:
                pcvoice.synthesize(TEXT, self.out, 'Microsoft Heami Desktop', run=run)
            self.assertEqual(str(caught.exception), 'PC 목소리를 만들지 못했어요.')
            self.assertFalse(Path(run.calls[0][1]['env']['AION_PCVOICE_TEXT']).exists())

        def broken(args, **kwargs):
            raise subprocess.TimeoutExpired(args, 60)
        with self.assertRaises(PcVoiceError):
            pcvoice.synthesize(TEXT, self.out, 'Microsoft Heami Desktop', run=broken)

    def test_korean_voice_reads_first_name(self):
        run = FakeRun(stdout='Microsoft Heami Desktop\r\nMicrosoft Other\r\n')
        self.assertEqual(pcvoice.korean_voice(run=run), 'Microsoft Heami Desktop')
        self.assertEqual(pcvoice.korean_voice(run=run), 'Microsoft Heami Desktop')
        self.assertEqual(len(run.calls), 1)  # remembered
        args, kwargs = run.calls[0]
        self.assertEqual(args, [str(pcvoice.POWERSHELL), '-NoProfile', '-NonInteractive', '-Command', pcvoice.LIST_COMMAND])
        self.assertEqual(kwargs['creationflags'], getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        pcvoice._voice = None
        self.assertIsNone(pcvoice.korean_voice(run=FakeRun(stdout='')))

    def test_not_windows_has_no_voice(self):
        run = FakeRun(stdout='Microsoft Heami Desktop\r\n')
        with mock.patch.object(pcvoice, 'WINDOWS', False):
            self.assertIsNone(pcvoice.korean_voice(run=run))
        self.assertEqual(run.calls, [])

    def test_commands_are_the_fixed_text(self):
        self.assertEqual(pcvoice.SPEAK_COMMAND, (
            "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.SelectVoice($env:AION_PCVOICE_NAME); $s.SetOutputToWaveFile($env:AION_PCVOICE_OUT); "
            "$s.Speak([IO.File]::ReadAllText($env:AION_PCVOICE_TEXT, [Text.Encoding]::UTF8)); $s.Dispose()"))
        self.assertEqual(pcvoice.LIST_COMMAND, (
            "Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() "
            "| Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'ko-KR' } | ForEach-Object { $_.VoiceInfo.Name }"))
        self.assertEqual(pcvoice.POWERSHELL.parts[-4:], ('System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'))


if __name__ == '__main__':
    unittest.main()
