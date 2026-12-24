// MV3 service worker: only browser glue. All audio/processing lives in offscreen.

const OFFSCREEN_URL = 'src/offscreen.html';
let creating = null;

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
        justification: '实时处理标签页音频：抓取声音、本地识别私人笑声、应用音量平衡并播放。',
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
      await new Promise((resolve) => setTimeout(resolve, 120));
    }
  }
  throw lastError;
}

async function setBadge(tabId, running) {
  try {
    await chrome.action.setBadgeText({ tabId, text: running ? 'ON' : '' });
    await chrome.action.setBadgeBackgroundColor({ tabId, color: '#0f766e' });
  } catch {
    // tab may be gone
  }
}

const AUTO_STOP_PREFIX = 'autoStop:';

function clearAutoStop(tabId) {
  chrome.storage.session.remove(`${AUTO_STOP_PREFIX}${tabId}`).catch(() => {});
}

chrome.tabs.onRemoved.addListener((tabId) => clearAutoStop(tabId));
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  // A full reload or navigation is a fresh page: allow auto-enable again next time the popup opens.
  if (changeInfo.status === 'loading' || changeInfo.url) clearAutoStop(tabId);
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type !== 'capture-start') return false;

  (async () => {
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tab?.id) throw new Error('找不到当前标签页，请在网页标签页中重试。');
      if (!/^https?:|^file:/i.test(tab.url ?? '')) {
        throw new Error('当前页面不是普通网页（web/file），无法接管音频。');
      }

      await ensureOffscreen();
      const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
      const result = await sendToOffscreen({
        type: 'offscreen-start',
        streamId,
        tabId: tab.id,
        settings: message.settings,
      });
      if (result?.ok === false) throw new Error(result.error || '启动失败');
      await setBadge(tab.id, true);
      sendResponse({ ok: true, tabId: tab.id });
    } catch (error) {
      sendResponse({ ok: false, error: String(error?.message ?? error) });
    }
  })();
  return true;
});

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type === 'capture-state') {
    if (message.tabId) setBadge(message.tabId, Boolean(message.running));
  }
  return false;
});