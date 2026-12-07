const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { spawn } = require('node:child_process');
const { engineCommand, engineEnv, windowsReason, refusedMessage, keepTail, lastWords, endedMessage } = require('./engine.cjs');

test('the packaged engine is the signed Python with the app source, not an exe of our own', () => {
  const resources = path.join('C:', 'Apps', 'AION Creator Studio', 'resources');
  const { executable, args } = engineCommand(true, resources, __dirname);
  assert.equal(executable, path.join(resources, 'backend', 'python', 'python.exe'));
  assert.deepEqual(args, ['-s', '-B', path.join(resources, 'backend', 'app', 'launch.py')]);
});

test('from source the engine is the project venv running launch.py', () => {
  const here = path.join('C:', 'work', 'app', 'desktop');
  const { executable, args } = engineCommand(false, 'unused', here);
  assert.equal(executable, path.resolve(here, '..', '.venv', 'Scripts', 'python.exe'));
  assert.deepEqual(args, [path.resolve(here, '..', 'launch.py')]);
});

test('each call gives its own argument list (the caller adds to it)', () => {
  const first = engineCommand(true, 'r', __dirname);
  first.args.push('--no-browser');
  assert.equal(engineCommand(true, 'r', __dirname).args.includes('--no-browser'), false);
});

test("another Python's settings on the PC do not reach the engine", () => {
  const env = engineEnv({ Path: 'C:\\Windows', PYTHONHOME: 'C:\\Python27', pythonpath: 'C:\\libs', __PYVENV_LAUNCHER__: 'x', PYTHONUTF8: '1', USERPROFILE: 'C:\\Users\\me' });
  assert.deepEqual(env, { Path: 'C:\\Windows', PYTHONUTF8: '1', USERPROFILE: 'C:\\Users\\me' });
});

test('a start that failed is said in Korean, with the cause and the file', () => {
  const file = 'C:\\Apps\\backend\\python\\python.exe';
  const said = refusedMessage(new Error('spawn UNKNOWN'), file);
  assert.match(said, /^편집 엔진을 시작하지 못했습니다 \(spawn UNKNOWN\)\.\n/);
  assert.match(said, /보호 기록/);
  assert.ok(said.endsWith(file));
  // Windows' own reason, when there is one, replaces Node's "UNKNOWN".
  assert.match(refusedMessage(new Error('spawn UNKNOWN'), file, 'Windows 오류 225: 바이러스'), /^편집 엔진을 시작하지 못했습니다 \(Windows 오류 225: 바이러스\)\.\n/);
  // A missing file: Node's message would repeat the path.
  const missing = Object.assign(new Error(`spawn ${file} ENOENT`), { code: 'ENOENT' });
  assert.match(refusedMessage(missing, file), /^편집 엔진을 시작하지 못했습니다 \(파일이 없습니다\)\.\n/);
  assert.equal(refusedMessage(missing, file).split(file).length, 2);
});

test("Windows' reason is the first line PowerShell prints, with the error number named", () => {
  let asked;
  const run = (program, args, options) => {
    asked = { program, args, options };
    return { stdout: '225: 파일에 바이러스가 있습니다.\r\n' };
  };
  assert.equal(windowsReason('C:\\a b\\python.exe', run), 'Windows 오류 225: 파일에 바이러스가 있습니다.');
  assert.equal(asked.program, 'powershell.exe');
  // The path goes by environment: no quoting of spaces or quotes inside the command.
  assert.equal(asked.options.env.AION_ENGINE, 'C:\\a b\\python.exe');
  assert.equal(asked.args.join(' ').includes('a b'), false);
  assert.equal(windowsReason('x', () => ({ stdout: ': no number here\r\n' })), 'no number here');
  assert.equal(windowsReason('x', () => ({ stdout: '' })), '');
  assert.equal(windowsReason('x', () => ({ stdout: null, error: new Error('no powershell') })), '');
  assert.equal(windowsReason('x', () => { throw new Error('boom'); }), '');
});

test('a file that is not a program: Node says UNKNOWN, Windows says which error', { skip: process.platform !== 'win32' }, () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'aion-engine-'));
  const file = path.join(folder, '엔진 python.exe');
  try {
    fs.writeFileSync(file, 'not a program');
    assert.throws(() => spawn(file, ['-V'], { windowsHide: true }), /spawn UNKNOWN/);
    assert.match(windowsReason(file), /^Windows 오류 216: \S/);
  } finally {
    fs.rmSync(folder, { recursive: true, force: true });
  }
});

test('the kept end of the error output stays within the limit and starts at a whole line', () => {
  let kept = Buffer.alloc(0);
  kept = keepTail(kept, Buffer.from('first line\nsecond line\n'), 30);
  assert.equal(kept.toString(), 'first line\nsecond line\n');
  kept = keepTail(kept, Buffer.from('third line\n'), 30);
  assert.equal(kept.toString(), 'second line\nthird line\n');
  assert.equal(keepTail(Buffer.alloc(0), Buffer.from('x'.repeat(50)), 30).length, 30);
});

test('the last words are the last lines, read as UTF-8 or as the Korean code page', () => {
  const lines = Array.from({ length: 12 }, (_, i) => `line ${i + 1}`).join('\r\n') + '\r\n\r\n';
  assert.equal(lastWords(Buffer.from(lines), 3), 'line 10\nline 11\nline 12');
  assert.equal(lastWords(Buffer.from('ImportError: 모듈 없음\n')), 'ImportError: 모듈 없음');
  // "모듈" in cp949
  assert.equal(lastWords(Buffer.from([0xb8, 0xf0, 0xb5, 0xe2, 0x0a])), '모듈');
  assert.equal(lastWords(Buffer.alloc(0)), '');
});

test('an engine that ended early is reported with its own last words', () => {
  assert.equal(endedMessage(Buffer.alloc(0)), '편집 엔진을 시작하지 못했습니다. 이미 열린 딸깍 PD 창이 있는지 확인해 주세요.');
  assert.equal(endedMessage(Buffer.from("Traceback\nModuleNotFoundError: No module named 'PIL'\n")),
    "편집 엔진을 시작하지 못했습니다. 이미 열린 딸깍 PD 창이 있는지 확인해 주세요.\n\n엔진이 남긴 기록:\nTraceback\nModuleNotFoundError: No module named 'PIL'");
});
