// "A scene is ready" while the app window is in the back: flash the taskbar button and show a Windows notification.
// Electron is not required here; main.cjs hands in Notification and the window so the tests can pass fakes.
let last = null; // Keep the latest notification alive so its click handler is not garbage-collected.

function readPayload(payload) {
  if (!payload || typeof payload !== 'object') return null;
  const { title, body } = payload;
  if (typeof title !== 'string' || typeof body !== 'string') return null;
  const trimmed = title.trim();
  if (!trimmed || trimmed.length > 60 || body.length > 120) return null;
  return { title: trimmed, body };
}

function createNotifier({ Notification, getWindow }) {
  return payload => {
    const text = readPayload(payload);
    const window = getWindow();
    if (!text || !window || window.isDestroyed() || window.isFocused()) return false;
    window.flashFrame(true);
    window.once('focus', () => { if (!window.isDestroyed()) window.flashFrame(false); });
    if (Notification.isSupported()) {
      last = new Notification({ title: text.title, body: text.body });
      last.on('click', () => {
        if (window.isDestroyed()) return;
        if (window.isMinimized()) window.restore();
        window.show();
        window.focus();
      });
      last.show();
    }
    return true;
  };
}

module.exports = { createNotifier };
