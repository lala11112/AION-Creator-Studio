// How the desktop app starts the Python engine, and what it says when the engine does not start.
// Packaged, the engine is the official Python (signed by the Python Software Foundation) with the app's source beside
// it: resources/backend/python and resources/backend/app, put together by tools/build_engine.py. It used to be one exe
// frozen by us. That exe carries no signature, and Windows security on another PC refused to start it; all the app
// could say was "spawn UNKNOWN" (real report 2026-12-07).
const path = require('node:path');
const { spawnSync } = require('node:child_process');

// The program and its first arguments. From source: the project's own venv, as before.
function engineCommand(packaged, resources, here) {
  if (!packaged) {
    return { executable: path.resolve(here, '..', '.venv', 'Scripts', 'python.exe'), args: [path.resolve(here, '..', 'launch.py')] };
  }
  const engine = path.join(resources, 'backend');
  // -s: not this Windows user's own site-packages. -B: an installed program writes nothing into its own folder.
  return { executable: path.join(engine, 'python', 'python.exe'), args: ['-s', '-B', path.join(engine, 'app', 'launch.py')] };
}

// This PC's environment without the settings that point one Python at another Python's library.
function engineEnv(env = process.env) {
  return Object.fromEntries(Object.entries(env).filter(([name]) => !/^(PYTHONHOME|PYTHONPATH|__PYVENV_LAUNCHER__)$/i.test(name)));
}

// Windows' own reason for not starting a program. Node keeps none of it: every error it has no name for is "UNKNOWN"
// (a file that is not a program is one: Windows error 216). PowerShell tries the same start and prints the system
// error number and its text, in this PC's language. '' when the start works there or nothing can be learned.
function windowsReason(executable, run = spawnSync) {
  const script = 'try{[Console]::OutputEncoding=[Text.Encoding]::UTF8}catch{};'
    + "try{$i=New-Object Diagnostics.ProcessStartInfo $env:AION_ENGINE,'-V';$i.UseShellExecute=$false;$i.CreateNoWindow=$true;"
    + '[void][Diagnostics.Process]::Start($i)}'
    + 'catch{$e=$_.Exception;while($e.InnerException){$e=$e.InnerException};"$($e.NativeErrorCode): $($e.Message)"}';
  try {
    const done = run('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script],
      { env: { ...process.env, AION_ENGINE: executable }, encoding: 'utf8', timeout: 15000, windowsHide: true });
    const said = String(done.stdout || '').trim().split(/\r?\n/)[0].replace(/^: /, '');
    return /^\d+: /.test(said) ? `Windows 오류 ${said}` : said;
  } catch {
    return '';
  }
}

// What to tell the user when the engine's program cannot be started at all: Windows refused it (Node throws then, with
// "spawn UNKNOWN") or the file is gone (an 'error' event, ENOENT). A security program does either to a file it distrusts.
function refusedMessage(error, executable, reason = '') {
  // Node's own words for a missing file repeat the whole path, which this message ends with anyway.
  const why = error && error.code === 'ENOENT' ? '파일이 없습니다' : reason || (error && error.message ? error.message : error);
  return `편집 엔진을 시작하지 못했습니다 (${why}).\n`
    + '백신이나 Windows 보안이 아래 파일을 막았거나 지웠을 수 있습니다. 보호 기록에서 허용한 뒤 다시 실행하고, 파일이 없으면 다시 설치해 주세요.\n'
    + executable;
}

// The end of what the engine wrote to its error output, kept as whole lines within the limit.
function keepTail(kept, chunk, limit = 4000) {
  const all = Buffer.concat([kept, chunk]);
  if (all.length <= limit) return all;
  const tail = all.subarray(-limit);
  const line = tail.indexOf(10);
  return line < 0 ? tail : tail.subarray(line + 1);
}

// Those bytes as text, last lines only. Python writes to a pipe in the PC's own code page; on a Korean Windows that is
// cp949 (euc-kr here), not UTF-8.
function lastWords(bytes, lines = 8) {
  let text;
  for (const encoding of ['utf-8', 'euc-kr']) {
    try {
      text = new TextDecoder(encoding, { fatal: true }).decode(bytes);
      break;
    } catch { /* the next encoding */ }
  }
  if (text === undefined) text = Buffer.from(bytes).toString('latin1');
  return text.split(/\r?\n/).map(line => line.trimEnd()).filter(Boolean).slice(-lines).join('\n');
}

// What to tell the user when the engine started and ended before it was ready: its own last words say why.
function endedMessage(bytes) {
  const words = lastWords(bytes);
  return '편집 엔진을 시작하지 못했습니다. 이미 열린 딸깍 PD 창이 있는지 확인해 주세요.' + (words ? `\n\n엔진이 남긴 기록:\n${words}` : '');
}

module.exports = { engineCommand, engineEnv, windowsReason, refusedMessage, keepTail, lastWords, endedMessage };
