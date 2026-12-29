import { DEFAULT_SETTINGS, normalizeSettings } from '../core/settings.js';

const $ = (id) => document.getElementById(id);

let settings = { ...DEFAULT_SETTINGS };
let running = false;
let starting = false;
let activeTab = null;
let activeTabId = null;
let tabMuted = false;
let activeCount = 0;

const AUTO_STOP_PREFIX = 'autoStop:';

const MODE_KEYS = {
  off: ['modeWaiting', '等待开始'],
  mute: ['modeMute', '标签页已静音'],
  duck: ['modeDuck', '检测到笑声 · 压制中'],
  balance: ['modeBalance', '音量平衡中'],
  normal: ['modeNormal', '原声播放'],
  processing: ['modeProcessing', '处理中'],
};

function t(key, fallback = '', substitutions = []) {
  try {
    return chrome.i18n.getMessage(key, substitutions) || fallback;
  } catch {
    return fallback;
  }
}

function applyStaticTranslations() {
  for (const el of document.querySelectorAll('[data-i18n]')) {
    const text = t(el.dataset.i18n);
    if (text) el.textContent = text;
  }
  for (const el of document.querySelectorAll('[data-i18n-title]')) {
    const text = t(el.dataset.i18nTitle);
    if (text) el.title = text;
  }
  for (const el of document.querySelectorAll('[data-i18n-aria-label]')) {
    const text = t(el.dataset.i18nAriaLabel);
    if (text) el.setAttribute('aria-label', text);
  }
  try {
    const uiLang = chrome.i18n.getUILanguage?.() || '';
    document.documentElement.lang = /^zh/i.test(uiLang) ? 'zh-CN' : 'en';
  } catch {
    // keep the HTML fallback language
  }
  try {
    const version = chrome.runtime.getManifest?.().version;
    const versionEl = $('appVersion');
    if (versionEl && version) versionEl.textContent = ` · v${version}`;
  } catch {
    // keep version hidden if manifest is unavailable
  }
}

function rmsToDb(rms) {
  if (!rms || rms < 1e-7) return -Infinity;
  return 20 * Math.log10(rms);
}

function fmtDb(db) {
  return Number.isFinite(db) ? `${db.toFixed(1)} dB` : '-∞ dB';
}

function send(message) {
  return chrome.runtime.sendMessage(message);
}

async function loadSettings() {
  const stored = await chrome.storage.local.get('settings');
  settings = normalizeSettings(stored.settings ?? {});
  // 总开关已移除：旧版本可能存过 enabled:false，这里强制回到启用状态。
  settings.enabled = true;
  // 静音现在按标签页独立管理，不再把旧版全局 manualMute 套到所有页面。
  settings.manualMute = false;
  // 旧版本 clamp bug 会把压缩点存成 -0.001，这里迁移回默认值。
  if (Number(stored.settings?.ceilingDb) > -1) settings.ceilingDb = DEFAULT_SETTINGS.ceilingDb;
  syncControls();
}

function syncMuteButton() {
  const muteBtn = $('muteToggle');
  muteBtn.classList.toggle('active', tabMuted);
  muteBtn.setAttribute('aria-pressed', String(tabMuted));
  const muteTitle = tabMuted
    ? t('muteOff', '取消静音，恢复原声')
    : t('muteOn', '一键静音当前标签页');
  muteBtn.title = muteTitle;
  muteBtn.setAttribute('aria-label', muteTitle);
}

function syncValueLabels() {
  $('attenuationValue').textContent = `${settings.attenuationDb} dB`;
  $('ceilingValue').textContent = `${settings.ceilingDb} dB`;
  $('boostValue').textContent = settings.boostDb === 0 ? '0 dB' : `+${settings.boostDb} dB`;
}

function syncRangeValues(preserveFocused = false) {
  const pairs = [['attenuationDb', String(Math.abs(settings.attenuationDb))], ['ceilingDb', String(settings.ceilingDb)], ['boostDb', String(settings.boostDb)]];
  for (const [id, val] of pairs) {
    const el = $(id);
    if (preserveFocused && document.activeElement === el) continue;
    el.value = val;
  }
}

function syncControls(preserveFocused = false) {
  $('laughterEnabled').checked = settings.laughterEnabled;
  $('balanceEnabled').checked = settings.balanceEnabled;
  syncRangeValues(preserveFocused);
  syncValueLabels();
  syncMuteButton();
}

let saveTimer = null;
let saveDirty = false;
let liveTimer = null;

function pushLiveSettings() {
  if (liveTimer) return;
  liveTimer = setTimeout(() => {
    liveTimer = null;
    send({ type: 'offscreen-update-settings', settings }).catch(() => {
      // offscreen may not exist yet
    });
  }, 35);
}

function flushSave() {
  if (saveTimer) {
    clearTimeout(saveTimer);
    saveTimer = null;
  }
  if (!saveDirty) return Promise.resolve();
  saveDirty = false;
  const toWrite = normalizeSettings({ ...settings, manualMute: false });
  return chrome.storage.local.set({ settings: toWrite }).catch(() => {});
}

function scheduleSave() {
  saveDirty = true;
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = setTimeout(() => { saveTimer = null; flushSave(); }, 140);
  pushLiveSettings();
  syncControls(true);
}

async function persist() {
  if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; }
  saveDirty = false;
  settings = normalizeSettings({ ...settings, manualMute: false });
  syncControls();
  await chrome.storage.local.set({ settings }).catch(() => {});
  try {
    await send({ type: 'offscreen-update-settings', settings });
  } catch {
    // offscreen may not exist yet
  }
}

window.addEventListener('pagehide', () => { flushSave(); });
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') flushSave();
});

function bindControls() {
  $('laughterEnabled').addEventListener('change', (e) => {
    settings.laughterEnabled = e.target.checked;
    persist();
  });
  $('attenuationDb').addEventListener('input', (e) => {
    settings.attenuationDb = -Math.abs(Number(e.target.value));
    scheduleSave();
  });
  $('balanceEnabled').addEventListener('change', (e) => {
    settings.balanceEnabled = e.target.checked;
    persist();
  });
  $('ceilingDb').addEventListener('input', (e) => {
    settings.ceilingDb = Number(e.target.value);
    scheduleSave();
  });
  $('boostDb').addEventListener('input', (e) => {
    settings.boostDb = Number(e.target.value);
    scheduleSave();
  });
  $('muteToggle').addEventListener('click', async () => {
    tabMuted = !tabMuted;
    syncMuteButton();
    if (activeTabId != null) {
      try {
        await send({ type: 'offscreen-set-mute', tabId: activeTabId, muted: tabMuted });
      } catch {
        // Not running yet: startOrStop will pass this state when starting.
      }
    }
  });
}

function setMessage(text, ok = false) {
  const el = $('message');
  el.textContent = text || '';
  el.className = `message${ok ? ' ok' : ''}`;
}

async function getActiveTab() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    return tab ?? null;
  } catch {
    return null;
  }
}

function isSupportedPage(url) {
  return /^https?:|^file:/i.test(url ?? '');
}

async function isAutoStartSuppressed(tabId) {
  if (tabId == null) return false;
  try {
    const key = `${AUTO_STOP_PREFIX}${tabId}`;
    const stored = await chrome.storage.session.get(key);
    return stored[key] === true;
  } catch {
    return false;
  }
}

async function setAutoStartSuppressed(tabId, suppressed) {
  if (tabId == null) return;
  try {
    const key = `${AUTO_STOP_PREFIX}${tabId}`;
    if (suppressed) await chrome.storage.session.set({ [key]: true });
    else await chrome.storage.session.remove(key);
  } catch {
    // storage.session may be unavailable in older browsers; manual stop still works for this popup session.
  }
}

async function startOrStop(options = {}) {
  const auto = Boolean(options.auto);
  if (starting) return;
  if (running) {
    await send({ type: 'offscreen-stop', tabId: activeTabId });
    running = false;
    tabMuted = false;
    await setAutoStartSuppressed(activeTabId, true);
    setMessage(t('msgStopped', '已停止当前标签页并恢复原声。'), true);
    await poll();
    render();
    return;
  }

  starting = true;
  await setAutoStartSuppressed(activeTabId, false);
  setMessage(auto
    ? t('msgStartingAuto', '正在自动接管当前标签页音频…')
    : t('msgStarting', '正在接管当前标签页音频…'));
  render();
  try {
    const res = await send({
      type: 'capture-start',
      tabId: activeTabId,
      settings: { ...settings, manualMute: tabMuted },
    });
    if (!res?.ok) throw new Error(res?.error || t('msgStartFailedShort', '启动失败'));
    running = true;
    setMessage(auto
      ? t('msgStartedAuto', '已自动启用当前标签页，可随时手动停止。')
      : t('msgStarted', '处理中：正常播放即可生效。'), true);
    await poll();
  } catch (error) {
    running = false;
    const detail = String(error?.message ?? error);
    setMessage(t('msgStartFailed', `启动失败：${detail}`, [detail]));
  } finally {
    starting = false;
    render();
  }
}

function render(state = null) {
  $('toggleCapture').textContent = running
    ? t('buttonStop', '停止处理并恢复原声')
    : t('buttonStart', '开始处理当前标签页');
  $('toggleCapture').classList.toggle('running', running);
  $('toggleCapture').disabled = starting;
  $('statusPill').textContent = running
    ? (activeCount > 1
      ? t('statusProcessingTabs', `处理中 · ${activeCount}页`, [String(activeCount)])
      : t('statusProcessing', '处理中'))
    : t('statusIdle', '未开始');
  $('statusPill').classList.toggle('on', running);
  syncMuteButton();

  if (!state) {
    $('inputDb').textContent = '-∞ dB';
    $('outputDb').textContent = '-∞ dB';
    $('inputBar').style.width = '0%';
    $('outputBar').style.width = '0%';
    $('modeText').textContent = t('modeWaiting', '等待开始');
    $('gainText').textContent = t('gainIdle', '当前增益 1.00×');
    $('reductionText').textContent = t('reductionZero', '压缩量 0.0 dB');
    $('detectText').textContent = t('detectIdle', '未开始处理');
    $('debug').textContent = '';
    return;
  }

  const inDb = rmsToDb(state.sourceRms ?? state.rms);
  const outDb = rmsToDb(state.outputRms);
  const balancedDb = rmsToDb(state.rms);
  $('inputDb').textContent = fmtDb(inDb);
  $('outputDb').textContent = fmtDb(outDb);
  $('inputBar').style.width = `${Math.max(0, Math.min(100, (inDb + 80) / 80 * 100))}%`;
  $('outputBar').style.width = `${Math.max(0, Math.min(100, (outDb + 80) / 80 * 100))}%`;

  const [modeKey, modeFallback] = MODE_KEYS[state.mode] ?? MODE_KEYS.processing;
  $('modeText').textContent = running
    ? t(modeKey, modeFallback)
    : t('modeWaiting', '等待开始');

  const gain = Number(state.gain ?? 1);
  $('gainText').textContent = !running
    ? t('gainIdle', '当前增益 1.00×')
    : gain <= 0.000001
      ? t('gainMuted', '当前增益 0.00×（静音）')
      : t('gainValue', `当前增益 ${gain.toFixed(2)}×`, [gain.toFixed(2)]);

  const reduction = running ? Math.abs(Number(state.balanceReduction ?? 0)) : 0;
  const reductionText = reduction.toFixed(1);
  $('reductionText').textContent = t('reductionLabel', `压缩量 ${reductionText} dB`, [reductionText]);

  if (!running) {
    $('detectText').textContent = t('detectIdle', '未开始处理');
  } else if (state.modelState === 'ready') {
    const label = state.detectionLabel ? ` · ${state.detectionLabel}` : '';
    const phase = state.detectionActive
      ? t('detectTriggered', '已触发 · 压制保持中')
      : t('detectListening', '监听中');
    const score = Number(state.detectionScore ?? 0).toFixed(2);
    const scoreText = t('detectScore', `最近分数 ${score}`, [score]);
    $('detectText').textContent = `${phase} · ${scoreText}${label}`;
  } else if (state.modelState === 'error') {
    const modelError = state.modelError ?? t('detectUnknown', '未知');
    $('detectText').textContent = t('detectError', `模型错误：${modelError}`, [modelError]);
  } else {
    $('detectText').textContent = t('detectLoading', '模型加载中…');
  }

  const debugArgs = [
    fmtDb(inDb),
    fmtDb(balancedDb),
    fmtDb(outDb),
    state.audioContextState ?? '-',
    state.sampleRate ?? '-',
    state.trackState ?? '-',
    state.pcmBlocks ?? 0,
    state.inferenceMs ?? 0,
    state.detectionTop || '-',
  ];
  $('debug').textContent = t(
    'debugLine',
    `入 ${debugArgs[0]} · 平 ${debugArgs[1]} · 出 ${debugArgs[2]} · ctx:${debugArgs[3]} · ${debugArgs[4]}Hz · track:${debugArgs[5]} · pcm:${debugArgs[6]} · 推理:${debugArgs[7]}ms · top:${debugArgs[8]}`,
    debugArgs.map(String),
  );
}

let pollInFlight = false;

async function poll() {
  if (activeTabId == null || pollInFlight) return null;
  pollInFlight = true;
  try {
    const res = await send({ type: 'offscreen-get-state', tabId: activeTabId });
    if (res?.ok) {
      activeCount = Array.isArray(res.activeTabs) ? res.activeTabs.length : 0;
      const state = res.state;
      const forThisTab = Boolean(state?.running) && (activeTabId == null || state.tabId === activeTabId);
      const wasRunning = running;
      running = forThisTab;
      if (forThisTab) tabMuted = Boolean(state.settings?.manualMute);
      else if (wasRunning) tabMuted = false;
      render(forThisTab ? state : null);
      return state;
    }
    if (!starting) {
      running = false;
      render(null);
    }
  } catch {
    // offscreen not created yet
    activeCount = 0;
    if (!starting) {
      running = false;
      render(null);
    }
  } finally {
    pollInFlight = false;
  }
  return null;
}

function bindButtons() {
  $('toggleCapture').addEventListener('click', () => startOrStop());
}

async function loadShortcutHint() {
  let commands = [];
  try {
    commands = (await chrome.commands?.getAll?.()) ?? [];
  } catch {
    // commands API unavailable
  }
  const startShortcut = commands.find((cmd) => cmd.name === 'start-capture')?.shortcut || '';
  const stopShortcut = commands.find((cmd) => cmd.name === 'stop-capture')?.shortcut || '';
  if (commands.length) {
    const unset = t('shortcutUnset', '未设置');
    const startLabel = startShortcut || unset;
    const stopLabel = stopShortcut || unset;
    $('shortcutHint').textContent = t(
      'shortcutHint',
      `启用当前页 ${startLabel} ｜ 关闭当前页 ${stopLabel}`,
      [startLabel, stopLabel],
    );
    $('shortcutHint').title = t('shortcutHintTitle', '可在浏览器扩展快捷键页面修改');
  } else {
    $('shortcutHint').textContent = t(
      'shortcutHintMissing',
      '可在浏览器扩展快捷键页面为“一键启用/一键关闭”设置快捷键',
    );
  }
}

async function init() {
  applyStaticTranslations();
  bindControls();
  bindButtons();
  // Shortcut hints do not block audio takeover; load settings and tab concurrently.
  const shortcutHintPromise = loadShortcutHint().catch(() => {});
  const [tab] = await Promise.all([getActiveTab(), loadSettings()]);
  activeTab = tab;
  activeTabId = activeTab?.id ?? null;
  render();
  await poll();

  // Auto-enable on popup open. Clicking the toolbar icon (or pressing the action shortcut)
  // is the user gesture that lets the browser grant tabCapture; no second click is needed.
  if (!running && settings.enabled && activeTab && activeTabId != null && isSupportedPage(activeTab.url)) {
    if (await isAutoStartSuppressed(activeTabId)) {
      setMessage(
        t('msgSuppressed', '当前标签页已手动停止；点击上方按钮或按启用快捷键可重新启用。'),
        true,
      );
    } else {
      await startOrStop({ auto: true });
    }
  }
  setInterval(poll, 250);
  await shortcutHintPromise;
}

init();