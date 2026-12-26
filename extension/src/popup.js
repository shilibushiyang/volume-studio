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

const MODE_TEXT = {
  off: '等待开始',
  mute: '标签页已静音',
  duck: '检测到笑声 · 压制中',
  balance: '音量平衡中',
  normal: '原声播放',
};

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
  const muteTitle = tabMuted ? '取消静音，恢复原声' : '一键静音当前标签页';
  muteBtn.title = muteTitle;
  muteBtn.setAttribute('aria-label', muteTitle);
}

function syncControls() {
  $('laughterEnabled').checked = settings.laughterEnabled;
  $('attenuationDb').value = String(Math.abs(settings.attenuationDb));
  $('attenuationValue').textContent = `${settings.attenuationDb} dB`;
  $('balanceEnabled').checked = settings.balanceEnabled;
  $('ceilingDb').value = String(settings.ceilingDb);
  $('ceilingValue').textContent = `${settings.ceilingDb} dB`;
  $('boostDb').value = String(settings.boostDb);
  $('boostValue').textContent = settings.boostDb === 0 ? '0 dB' : `+${settings.boostDb} dB`;
  syncMuteButton();
}

async function persist() {
  settings = normalizeSettings({ ...settings, manualMute: false });
  await chrome.storage.local.set({ settings });
  syncControls();
  try {
    await send({ type: 'offscreen-update-settings', settings });
  } catch {
    // offscreen may not exist yet
  }
}

function bindControls() {
  $('laughterEnabled').addEventListener('change', (e) => {
    settings.laughterEnabled = e.target.checked;
    persist();
  });
  $('attenuationDb').addEventListener('input', (e) => {
    settings.attenuationDb = -Math.abs(Number(e.target.value));
    persist();
  });
  $('balanceEnabled').addEventListener('change', (e) => {
    settings.balanceEnabled = e.target.checked;
    persist();
  });
  $('ceilingDb').addEventListener('input', (e) => {
    settings.ceilingDb = Number(e.target.value);
    persist();
  });
  $('boostDb').addEventListener('input', (e) => {
    settings.boostDb = Number(e.target.value);
    persist();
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
    setMessage('已停止当前标签页并恢复原声。', true);
    await poll();
    render();
    return;
  }

  starting = true;
  await setAutoStartSuppressed(activeTabId, false);
  setMessage(auto ? '正在自动接管当前标签页音频…' : '正在接管当前标签页音频…');
  render();
  try {
    const res = await send({
      type: 'capture-start',
      tabId: activeTabId,
      settings: { ...settings, manualMute: tabMuted },
    });
    if (!res?.ok) throw new Error(res?.error || '启动失败');
    running = true;
    setMessage(auto ? '已自动启用当前标签页，可随时手动停止。' : '处理中：正常播放即可生效。', true);
    await poll();
  } catch (error) {
    running = false;
    setMessage(`启动失败：${String(error?.message ?? error)}`);
  } finally {
    starting = false;
    render();
  }
}

function render(state = null) {
  $('toggleCapture').textContent = running ? '停止处理并恢复原声' : '开始处理当前标签页';
  $('toggleCapture').classList.toggle('running', running);
  $('toggleCapture').disabled = starting;
  $('statusPill').textContent = running ? (activeCount > 1 ? `处理中 · ${activeCount}页` : '处理中') : '未开始';
  $('statusPill').classList.toggle('on', running);
  syncMuteButton();

  if (!state) return;

  const inDb = rmsToDb(state.sourceRms ?? state.rms);
  const outDb = rmsToDb(state.outputRms);
  const balancedDb = rmsToDb(state.rms);
  $('inputDb').textContent = fmtDb(inDb);
  $('outputDb').textContent = fmtDb(outDb);
  $('inputBar').style.width = `${Math.max(0, Math.min(100, (inDb + 80) / 80 * 100))}%`;
  $('outputBar').style.width = `${Math.max(0, Math.min(100, (outDb + 80) / 80 * 100))}%`;

  $('modeText').textContent = running ? (MODE_TEXT[state.mode] ?? '处理中') : '等待开始';
  const gain = Number(state.gain ?? 1);
  $('gainText').textContent = !running
    ? '当前增益 1.00×'
    : gain <= 0.000001 ? '当前增益 0.00×（静音）' : `当前增益 ${gain.toFixed(2)}×`;
  const reduction = running ? Math.abs(Number(state.balanceReduction ?? 0)) : 0;
  $('reductionText').textContent = `压缩量 ${reduction.toFixed(1)} dB`;

  if (!running) {
    $('detectText').textContent = '未开始处理';
  } else if (state.modelState === 'ready') {
    const label = state.detectionLabel ? ` · ${state.detectionLabel}` : '';
    $('detectText').textContent = `${state.detectionActive ? '已触发 · 压制保持中' : '监听中'} · 最近分数 ${Number(state.detectionScore ?? 0).toFixed(2)}${label}`;
  } else if (state.modelState === 'error') {
    $('detectText').textContent = `模型错误：${state.modelError ?? '未知'}`;
  } else {
    $('detectText').textContent = '模型加载中…';
  }

  $('debug').textContent =
    `入 ${fmtDb(inDb)} · 平 ${fmtDb(balancedDb)} · 出 ${fmtDb(outDb)} · ctx:${state.audioContextState ?? '-'} · ${state.sampleRate ?? '-'}Hz · track:${state.trackState ?? '-'} · pcm:${state.pcmBlocks ?? 0} · 推理:${state.inferenceMs ?? 0}ms · top:${state.detectionTop || '-'}`;
}

async function poll() {
  if (activeTabId == null) return null;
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
    $('shortcutHint').textContent = `启用当前页 ${startShortcut || '未设置'} ｜ 关闭当前页 ${stopShortcut || '未设置'}`;
    $('shortcutHint').title = '可在浏览器扩展快捷键页面修改';
  } else {
    $('shortcutHint').textContent = '可在浏览器扩展快捷键页面为“一键启用/一键关闭”设置快捷键';
  }
}

async function init() {
  bindControls();
  bindButtons();
  activeTab = await getActiveTab();
  activeTabId = activeTab?.id ?? null;
  await loadSettings();
  await loadShortcutHint();
  render();
  await poll();

  // Auto-enable on popup open. Clicking the toolbar icon (or pressing the action shortcut)
  // is the user gesture that lets the browser grant tabCapture; no second click is needed.
  if (!running && settings.enabled && activeTab && activeTabId != null && isSupportedPage(activeTab.url)) {
    if (await isAutoStartSuppressed(activeTabId)) {
      setMessage('当前标签页已手动停止；点击上方按钮或按启用快捷键可重新启用。', true);
    } else {
      await startOrStop({ auto: true });
    }
  }
  setInterval(poll, 250);
}

init();