const { test } = require('node:test');
const assert = require('node:assert');
const { createNotifier } = require('./notify.cjs');

function fakes({ focused = false, minimized = false, supported = true } = {}) {
  const calls = [];
  const focusHandlers = [];
  const made = [];
  class Notification {
    static isSupported() { return supported; }
    constructor(options) {
      this.options = options;
      this.handlers = {};
      this.shown = 0;
      made.push(this);
    }
    on(name, fn) { this.handlers[name] = fn; return this; }
    show() { this.shown += 1; }
  }
  const window = {
    isFocused: () => focused,
    isDestroyed: () => false,
    isMinimized: () => minimized,
    flashFrame: value => calls.push(['flashFrame', value]),
    once: (name, fn) => { calls.push(['once', name]); if (name === 'focus') focusHandlers.push(fn); },
    show: () => calls.push(['show']),
    focus: () => calls.push(['focus']),
    restore: () => calls.push(['restore']),
  };
  return { Notification, window, calls, focusHandlers, made };
}

const payload = { title: '장면 1이 준비됐어요', body: '딸깍 PD · 확인하러 가기' };

test('shows a toast and flashes when the window is in the back', () => {
  const f = fakes();
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  assert.strictEqual(notify(payload), true);
  assert.deepStrictEqual(f.calls.filter(c => c[0] === 'flashFrame'), [['flashFrame', true]]);
  assert.strictEqual(f.made.length, 1);
  assert.deepStrictEqual(f.made[0].options, { title: payload.title, body: payload.body });
  assert.strictEqual(f.made[0].shown, 1);
});

test('trims the title', () => {
  const f = fakes();
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  assert.strictEqual(notify({ title: '  장면 2  ', body: '' }), true);
  assert.deepStrictEqual(f.made[0].options, { title: '장면 2', body: '' });
});

test('does nothing while the window is focused', () => {
  const f = fakes({ focused: true });
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  assert.strictEqual(notify(payload), false);
  assert.deepStrictEqual(f.calls, []);
  assert.strictEqual(f.made.length, 0);
});

test('does nothing without a window or with a destroyed window', () => {
  const f = fakes();
  assert.strictEqual(createNotifier({ Notification: f.Notification, getWindow: () => null })(payload), false);
  assert.strictEqual(createNotifier({ Notification: f.Notification, getWindow: () => undefined })(payload), false);
  const destroyed = { ...f.window, isDestroyed: () => true };
  assert.strictEqual(createNotifier({ Notification: f.Notification, getWindow: () => destroyed })(payload), false);
  assert.deepStrictEqual(f.calls, []);
  assert.strictEqual(f.made.length, 0);
});

test('ignores a payload that is not two short strings', () => {
  const f = fakes();
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  const bad = [
    null,
    undefined,
    'text',
    { title: 5, body: '' },
    { title: '장면' },
    { title: '장면', body: 7 },
    { title: '', body: '' },
    { title: '   ', body: '' },
    { title: 'a'.repeat(61), body: '' },
    { title: '장면', body: 'b'.repeat(121) },
  ];
  for (const value of bad) assert.strictEqual(notify(value), false, JSON.stringify(value));
  assert.deepStrictEqual(f.calls, []);
  assert.strictEqual(f.made.length, 0);
});

test('accepts the longest allowed title and body', () => {
  const f = fakes();
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  assert.strictEqual(notify({ title: 'a'.repeat(60), body: 'b'.repeat(120) }), true);
  assert.strictEqual(f.made.length, 1);
});

test('still flashes where toasts are not supported', () => {
  const f = fakes({ supported: false });
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  assert.strictEqual(notify(payload), true);
  assert.deepStrictEqual(f.calls.filter(c => c[0] === 'flashFrame'), [['flashFrame', true]]);
  assert.strictEqual(f.made.length, 0);
});

test('stops flashing on focus', () => {
  const f = fakes();
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  notify(payload);
  assert.strictEqual(f.focusHandlers.length, 1);
  f.focusHandlers[0]();
  assert.deepStrictEqual(f.calls.filter(c => c[0] === 'flashFrame'), [['flashFrame', true], ['flashFrame', false]]);
});

test('a click brings the window back', () => {
  const f = fakes({ minimized: true });
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  notify(payload);
  f.made[0].handlers.click();
  const after = f.calls.filter(c => ['restore', 'show', 'focus'].includes(c[0]));
  assert.deepStrictEqual(after, [['restore'], ['show'], ['focus']]);
});

test('a click does not restore a window that is not minimized', () => {
  const f = fakes();
  const notify = createNotifier({ Notification: f.Notification, getWindow: () => f.window });
  notify(payload);
  f.made[0].handlers.click();
  const after = f.calls.filter(c => ['restore', 'show', 'focus'].includes(c[0]));
  assert.deepStrictEqual(after, [['show'], ['focus']]);
});
