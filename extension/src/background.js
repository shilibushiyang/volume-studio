// MV3 service worker: only browser glue. All audio/processing lives in offscreen.

import { DEFAULT_SETTINGS, normalizeSettings } from '../core/settings.js';

const OFFSCREEN_URL = 'src/offscreen.html';
let creating = null;

const AUTO_STOP_PREFIX = 'autoStop:';

function t(key, fallback = '', substitutions = []) {
  try {
    return chrome.i18n.getMessage(key, substitutions) || fallback;
  } catch {
    return fallback;
  }
}

function autoStopKey(tabId) {
  return `${AUTO_STOP_PREFIX}${tabId}`;
}

function clearAutoStop(tabId) {
  if (tabId == null) return Promise.resolve();
  return chrome.storage.session.remove(autoStopKey(tabId)).catch(() => {});
}

function suppressAutoStop(tabId) {
  if (tabId == null) return Promise.resolve();
  return chrome.storage.session.set({ [autoStopKey(tabId)]: true }).catch(() => {});
}

async function loadStoredSettings() {
  try {
    const stored = await chrome.storage.local.get('settings');
    const source = stored.settings ?? {};
    const settings = normalizeSettings(source);
    settings.enabled = true;
    settings.manualMute = false;
    if (Number(source.ceilingDb) > -1) settings.ceilingDb = DEFAULT_SETTINGS.ceilingDb;
    return settings;
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

async function hasOffscreen() {
  const contexts = await chrome.runtime.getContexts({ contextTypes: ['OFFSCREEN_DOCUMENT'] });
  return contexts.length > 0;
}

async function ensureOffscreen() {
  if (await hasOffscreen()) return;
  if (!creating) {
    creating = chrome.offscreen
      .createDocument({
        url: OFFSCREEN_URL,
        reasons: ['USER_MEDIA', 'AUDIO_PLAYBACK'],
        justification: t('offscreenJustification', '实时处理标签页音频：抓取声音、本地识别私人笑声、应用音量平衡并播放。'),
      })
      .catch((error) => {
        if (!String(error?.message ?? error).includes('single offscreen')) throw error;
      })
      .finally(() => {
        creating = null;
      });
  }
  await creating;
}

async function sendToOffscreen(message, attempts = 8) {
  let lastError;
  for (let i = 0; i < attempts; i += 1) {
    try {
      return await chrome.runtime.sendMessage(message);
    } catch (error) {
      lastError = error;
      if (i < attempts - 1) await new Promise((resolve) => setTimeout(resolve, 120));
    }
  }
  throw lastError;
}

async function getStateForTab(tabId) {
  if (tabId == null) return null;
  try {
    const res = await sendToOffscreen({ type: 'offscreen-get-state', tabId }, 1);
    return res?.ok ? res : null;
  } catch {
    return null;
  }
}

async function setBadge(tabId, running) {
  try {
    await chrome.action.setBadgeText({ tabId, text: running ? 'ON' : '' });
    await chrome.action.setBadgeBackgroundColor({ tabId, color: '#0f766e' });
  } catch {
    // tab may be gone
  }
}

chrome.tabs.onRemoved.addListener((tabId) => {
  clearAutoStop(tabId);
  setBadge(tabId, false);
  sendToOffscreen({ type: 'offscreen-stop', tabId }, 1).catch(() => {});
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  // A full reload or navigation is a fresh page: allow auto-enable again next time the popup opens.
  if (changeInfo.status === 'loading' || changeInfo.url) clearAutoStop(tabId);
  if (changeInfo.status === 'complete') {
    // Some navigations reset the per-tab action badge even though tabCapture stays live.
    getStateForTab(tabId)
      .then((res) => {
        if (res?.state?.running) setBadge(tabId, true);
      })
      .catch(() => {});
  }
});

function isSupportedPage(url) {
  return /^https?:|^file:/i.test(url ?? '');
}

async function resolveTab(message = {}) {
  if (message.tabId != null) {
    try {
      const tab = await chrome.tabs.get(Number(message.tabId));
      if (tab?.id != null) return tab;
    } catch {
      // fall through to the active tab query
    }
  }
  try {
    const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    if (tab) return tab;
  } catch {
    // try currentWindow below
  }
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    return tab ?? null;
  } catch {
    return null;
  }
}

async function startCaptureForTab(message = {}) {
  const tab = await resolveTab(message);
  if (!tab?.id) throw new Error(t('errorTabNotFound', '找不到当前标签页，请在网页标签页中重试。'));
  if (!isSupportedPage(tab.url)) {
    throw new Error(t('errorUnsupportedPage', '当前页面不是普通网页（web/file），无法接管音频。'));
  }

  const existing = await getStateForTab(tab.id);
  if (existing?.state?.running) {
    // Already active: do not restart and interrupt the audio graph.
    await clearAutoStop(tab.id);
    await setBadge(tab.id, true);
    return { ok: true, tabId: tab.id, alreadyRunning: true };
  }

  // An explicit start (popup button or start shortcut) always overrides a previous manual stop.
  // Request getMediaStreamId immediately (keeps the user activation window as wide as possible)
  // and prepare offscreen + settings concurrently.
  const settingsPromise = message.settings
    ? Promise.resolve(normalizeSettings({ ...message.settings, enabled: true, manualMute: false }))
    : loadStoredSettings();
  const [, settings, , streamId] = await Promise.all([
    clearAutoStop(tab.id),
    settingsPromise,
    ensureOffscreen(),
    chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id }),
  ]);
  const result = await sendToOffscreen({
    type: 'offscreen-start',
    streamId,
    tabId: tab.id,
    settings,
  });
  if (result?.ok === false) throw new Error(result.error || t('msgStartFailedShort', '启动失败'));
  await setBadge(tab.id, true);
  return { ok: true, tabId: tab.id };
}

async function stopCaptureForTab(tabId) {
  const tab = await resolveTab({ tabId });
  if (!tab?.id) return { ok: true, stopped: false };

  // Mark before stopping so a popup opened right afterwards does not auto-start again.
  await suppressAutoStop(tab.id);
  try {
    await sendToOffscreen({ type: 'offscreen-stop', tabId: tab.id }, 1);
  } catch {
    // no offscreen document yet: nothing to stop
  }
  await setBadge(tab.id, false);
  return { ok: true, tabId: tab.id, stopped: true };
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type !== 'capture-start') return false;

  startCaptureForTab(message)
    .then(sendResponse)
    .catch((error) => {
      sendResponse({ ok: false, error: String(error?.message ?? error) });
    });
  return true;
});

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type === 'capture-state') {
    if (message.tabId) setBadge(message.tabId, Boolean(message.running));
  }
  return false;
});

chrome.commands.onCommand.addListener((command, tab) => {
  if (command === 'start-capture') {
    // Dedicated command (instead of _execute_action) so a fresh shortcut press always starts,
    // even after the user manually stopped this tab earlier.
    startCaptureForTab({ tabId: tab?.id }).catch((error) => {
      console.warn('[volume-studio] shortcut start failed:', error);
    });
  } else if (command === 'stop-capture') {
    stopCaptureForTab(tab?.id).catch((error) => {
      console.warn('[volume-studio] shortcut stop failed:', error);
    });
  }
});