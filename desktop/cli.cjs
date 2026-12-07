// Where the official CLIs are, for the login buttons. Claude Code: the same places in the same order as the engine
// (studio/subscriptions.py find_claude). The button used to look only in the old npm place, so a Claude Code from the
// native installer (~/.local/bin, where the app's own guide sends people) read as "공식 CLI를 찾지 못했습니다".
const fs = require('node:fs');
const path = require('node:path');

function folders(dir) {
  try { return fs.readdirSync(dir, { withFileTypes: true }).filter(entry => entry.isDirectory()).map(entry => entry.name); }
  catch { return []; }
}

function compareVersions(a, b) {
  const [x, y] = [a, b].map(name => name.split('.').map(part => /^\d+$/.test(part) ? Number(part) : -1));
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const difference = (x[i] ?? -1) - (y[i] ?? -1);
    if (difference) return difference;
  }
  return 0;
}

// The Claude Code inside the Claude desktop app, newest version first, or null. Layout seen on a Windows Store install
// (2026-12-07): %LOCALAPPDATA%/Claude-Data/<package>/claude-code/<version>/<build>/claude.exe.
function desktopClaude(home) {
  const root = path.join(home, 'AppData', 'Local', 'Claude-Data');
  const found = [];
  for (const pack of folders(root)) {
    const versions = path.join(root, pack, 'claude-code');
    for (const version of folders(versions)) for (const build of folders(path.join(versions, version))) {
      const exe = path.join(versions, version, build, 'claude.exe');
      if (fs.existsSync(exe)) found.push({ exe, version, build });
    }
  }
  found.sort((a, b) => compareVersions(a.version, b.version) || (a.build < b.build ? -1 : a.build > b.build ? 1 : 0));
  return found.length ? found[found.length - 1].exe : null;
}

function onPath(name, env) {
  for (const dir of String(env.PATH || env.Path || '').split(path.delimiter)) {
    if (dir && fs.existsSync(path.join(dir, name))) return path.join(dir, name);
  }
  return null;
}

// The program a login button starts, or null when the CLI is not on this PC.
function loginProgram(provider, home, env = process.env) {
  const places = provider === 'claude'
    ? [path.join(home, '.local', 'bin', 'claude.exe'),
       path.join(home, 'AppData', 'Roaming', 'npm', 'node_modules', '@anthropic-ai', 'claude-code', 'bin', 'claude.exe'),
       onPath('claude.exe', env), desktopClaude(home)]
    : [path.join(home, 'AppData', 'Local', 'Programs', 'OpenAI', 'Codex', 'bin', 'codex.exe')];
  return places.find(place => place && fs.existsSync(place)) || null;
}

module.exports = { desktopClaude, loginProgram };
