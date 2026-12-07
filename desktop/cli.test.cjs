const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');
const { desktopClaude, loginProgram } = require('./cli.cjs');

function home(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'aion-cli-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function put(...parts) {
  const file = path.join(...parts);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, '');
  return file;
}

const NPM = ['AppData', 'Roaming', 'npm', 'node_modules', '@anthropic-ai', 'claude-code', 'bin', 'claude.exe'];
const DESKTOP = ['AppData', 'Local', 'Claude-Data', 'claude_pzs8sxrjxfjjc', 'claude-code'];

test('a Claude Code from the native installer is found (the button used to look only in the npm place)', t => {
  const dir = home(t);
  assert.equal(loginProgram('claude', dir, {}), null);
  const native = put(dir, '.local', 'bin', 'claude.exe');
  assert.equal(loginProgram('claude', dir, {}), native);
});

test('Claude Code is looked for in the engine\'s order: native, npm, PATH, the desktop app', t => {
  const dir = home(t);
  const desktop = put(dir, ...DESKTOP, '2.1.335', 'b4d854cb6e07', 'claude.exe');
  assert.equal(loginProgram('claude', dir, {}), desktop);
  const tools = path.join(dir, 'tools');
  const pathed = put(tools, 'claude.exe');
  const env = { PATH: [path.join(dir, 'missing'), tools].join(path.delimiter) };
  assert.equal(loginProgram('claude', dir, env), pathed);
  const npm = put(dir, ...NPM);
  assert.equal(loginProgram('claude', dir, env), npm);
  const native = put(dir, '.local', 'bin', 'claude.exe');
  assert.equal(loginProgram('claude', dir, env), native);
});

test('the desktop app\'s newest Claude Code is the one used', t => {
  const dir = home(t);
  assert.equal(desktopClaude(dir), null);
  put(dir, ...DESKTOP, '2.1.99', 'aaaa', 'claude.exe');
  const newest = put(dir, ...DESKTOP, '2.1.335', 'b4d8', 'claude.exe');
  put(dir, ...DESKTOP, '2.1.334', 'ffff', 'claude.exe');
  fs.mkdirSync(path.join(dir, ...DESKTOP, '2.1.400', 'empty'), { recursive: true });  // a version folder with no program
  assert.equal(desktopClaude(dir), newest);  // 335 is after 99 as a number, not as text
});

test('Codex is looked for where its app installs it', t => {
  const dir = home(t);
  assert.equal(loginProgram('codex', dir, {}), null);
  const codex = put(dir, 'AppData', 'Local', 'Programs', 'OpenAI', 'Codex', 'bin', 'codex.exe');
  assert.equal(loginProgram('codex', dir, {}), codex);
});
