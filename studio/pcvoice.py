"""PC voice: a line read by the Korean voice Windows already has (System.Speech), free and offline.

Windows PowerShell 5.1 runs one fixed command (pwsh 7 has no System.Speech). The line never enters the command:
it is written to a UTF-8 file and only that file's path, the output path and the voice name travel, as
environment variables, so quotes, $() or backticks in a line are spoken, never run.
"""
import os
import subprocess
import uuid
from pathlib import Path

WINDOWS = os.name == 'nt'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
POWERSHELL = Path(os.environ.get('SystemRoot') or r'C:\Windows') / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
LIST_COMMAND = ("Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() "
                "| Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'ko-KR' } | ForEach-Object { $_.VoiceInfo.Name }")
SPEAK_COMMAND = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                 "$s.SelectVoice($env:AION_PCVOICE_NAME); $s.SetOutputToWaveFile($env:AION_PCVOICE_OUT); "
                 "$s.Speak([IO.File]::ReadAllText($env:AION_PCVOICE_TEXT, [Text.Encoding]::UTF8)); $s.Dispose()")
FAILED = 'PC 목소리를 만들지 못했어요.'

_voice = None  # the first Korean voice found; a missing one is asked again, so a voice added in Windows shows up


class PcVoiceError(Exception):
    pass


def _command(script):
    return [str(POWERSHELL), '-NoProfile', '-NonInteractive', '-Command', script]


def korean_voice(run=subprocess.run):
    """Name of the first enabled ko-KR voice, or None (not Windows, none installed, PowerShell failed)."""
    global _voice
    if not WINDOWS:
        return None
    if _voice:
        return _voice
    try:
        done = run(_command(LIST_COMMAND), capture_output=True, text=True, encoding='utf-8', errors='replace',
                   stdin=subprocess.DEVNULL, timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    names = [n.strip() for n in (done.stdout or '').splitlines() if n.strip()] if done.returncode == 0 else []
    _voice = names[0] if names else None
    return _voice


def synthesize(text, out_wav, voice, run=subprocess.run, timeout=60):
    """Write one line as a WAV file with the given Windows voice. Nothing is played aloud."""
    out_wav = Path(out_wav)
    text_file = out_wav.with_name(f'{out_wav.stem}-{uuid.uuid4().hex}.txt')
    text_file.write_text(text, encoding='utf-8')
    env = {**os.environ, 'AION_PCVOICE_TEXT': str(text_file), 'AION_PCVOICE_OUT': str(out_wav), 'AION_PCVOICE_NAME': voice}
    try:
        done = run(_command(SPEAK_COMMAND), env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
                   creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        raise PcVoiceError(FAILED) from None
    finally:
        text_file.unlink(missing_ok=True)
    if done.returncode != 0 or not out_wav.is_file() or out_wav.stat().st_size == 0:
        raise PcVoiceError(FAILED)
