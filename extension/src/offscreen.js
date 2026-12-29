// Offscreen document: browser adapter around the pure core modules.
// Owns one independent capture session per tab, a shared local YAMNet classifier
// and a shared calibration/gate factory.

import { AudioClassifier, FilesetResolver } from '../vendor/mediapipe/audio_bundle.mjs';
import { normalizeSettings, dbToLinear } from '../core/settings.js';
import { scoreFromCategories, LaughterGate } from '../core/detector.js';

const WINDOW_SAMPLES = 15600; // YAMNet input: 0.975 s @ 16 kHz
const TICK_MS = 100;
const MIN_RMS = 0.0015;

const sessions = new Map(); // tabId -> CaptureSession (only running sessions)
const startingTabs = new Set();

function t(key, fallback = '', substitutions = []) {
  try {
    return chrome.i18n.getMessage(key, substitutions) || fallback;
  } catch {
    return fallback;
  }
}

let classifier = null;
let calibration = null;
let modelLoadPromise = null;
let modelState = 'idle';
let modelError = null;
let classifierBusy = false;

function createEmptyState(tabId, settings) {
  return {
    running: false,
    error: null,
    tabId,
    rms: 0,
    sourceRms: 0,
    outputRms: 0,
    gain: 1,
    mode: 'off',
    detectionScore: 0,
    detectionLabel: '',
    detectionActive: false,
    detectionTop: '',
    modelState,
    modelError,
    inferenceMs: 0,
    pcmBlocks: 0,
    audioContextState: null,
    sampleRate: null,
    trackState: null,
    balanceReduction: 0,
    settings: normalizeSettings(settings),
    stoppedReason: null,
  };
}

function resetRing(session) {
  session.ring.write = 0;
  session.ring.count = 0;
}

function pushRing(session, samples) {
  const ring = session.ring;
  const data = ring.data;
  for (let i = 0; i < samples.length; i += 1) {
    data[ring.write] = samples[i];
    ring.write = (ring.write + 1) % WINDOW_SAMPLES;
    if (ring.count < WINDOW_SAMPLES) ring.count += 1;
  }
}

function readWindow(session) {
  const ring = session.ring;
  const out = new Float32Array(WINDOW_SAMPLES);
  const n = ring.count;
  const start = (ring.write - n + WINDOW_SAMPLES) % WINDOW_SAMPLES;
  for (let i = 0; i < n; i += 1) out[WINDOW_SAMPLES - n + i] = ring.data[(start + i) % WINDOW_SAMPLES];
  return out;
}

async function loadDetector() {
  if (classifier && calibration) {
    modelState = 'ready';
    modelError = null;
    return;
  }
  if (modelLoadPromise) return modelLoadPromise;

  modelState = 'loading';
  modelError = null;
  modelLoadPromise = (async () => {
    const calRes = await fetch(chrome.runtime.getURL('models/laughter-calibration.json'));
    calibration = await calRes.json();

    const fileset = await FilesetResolver.forAudioTasks(chrome.runtime.getURL('vendor/mediapipe/wasm'), false);
    const modelRes = await fetch(chrome.runtime.getURL('models/yamnet.tflite'));
    if (!modelRes.ok) throw new Error(t('errorModelLoad', `模型加载失败 ${modelRes.status}`, [String(modelRes.status)]));
    const modelBuffer = new Uint8Array(await modelRes.arrayBuffer());
    classifier = await AudioClassifier.createFromOptions(fileset, {
      baseOptions: { modelAssetBuffer: modelBuffer },
      maxResults: 600,
      scoreThreshold: 0,
    });
    modelState = 'ready';
    modelError = null;
  })().catch((error) => {
    modelState = 'error';
    modelError = String(error?.message ?? error);
    modelLoadPromise = null;
    throw error;
  });

  return modelLoadPromise;
}

function syncModelState(session) {
  session.state.modelState = modelState;
  session.state.modelError = modelError;
}

function topCategories(categories, limit = 5) {
  const top = [];
  for (const item of categories) {
    if (top.length < limit) {
      top.push(item);
      let j = top.length - 1;
      while (j > 0 && top[j - 1].score < top[j].score) {
        const tmp = top[j - 1]; top[j - 1] = top[j]; top[j] = tmp;
        j -= 1;
      }
    } else if (item.score > top[limit - 1].score) {
      top[limit - 1] = item;
      let j = limit - 1;
      while (j > 0 && top[j - 1].score < top[j].score) {
        const tmp = top[j - 1]; top[j - 1] = top[j]; top[j] = tmp;
        j -= 1;
      }
    }
  }
  return top;
}

async function classifyOnce(session) {
  if (session.cleaned || classifierBusy || !classifier || !calibration) return;
  if (session.ring.count < WINDOW_SAMPLES * 0.5) return;
  if (session.state.rms * 1000 < MIN_RMS * 1000) return; // near-silence, skip

  classifierBusy = true;
  const started = performance.now();
  try {
    const wave = readWindow(session);
    const results = classifier.classify(wave, 16000);
    const categories = [];
    for (const res of results ?? []) {
      for (const cls of res?.classifications ?? []) {
        for (const c of cls?.categories ?? []) {
          const name = c.categoryName || c.displayName || '';
          if (name) categories.push({ name, score: Number(c.score ?? 0) });
        }
      }
    }
    if (session.cleaned) return;
    if (!session.gate) session.gate = new LaughterGate(calibration);
    const { score, label, scores, topScore, topClass } = scoreFromCategories(categories, calibration);
    const res = session.gate.update(score, performance.now(), { scores, topScore, topClass });
    session.state.inferenceMs = Math.round(performance.now() - started);
    session.state.detectionScore = score;
    session.state.detectionLabel = label;
    session.state.detectionActive = Boolean(res.active);
    // Push to the worklet immediately instead of waiting for the next tick.
    session.workletNode?.port.postMessage({ type: 'detection', active: session.state.detectionActive });
    // Non-mutating single-pass top 5 (avoids full sort + preserves stable tie order).
    session.state.detectionTop = topCategories(categories, 5)
      .map((c) => `${c.name}:${c.score.toFixed(2)}`)
      .join(' · ');
  } catch (error) {
    session.state.modelState = 'error';
    session.state.modelError = String(error?.message ?? error);
    session.state.detectionActive = false;
    session.workletNode?.port.postMessage({ type: 'detection', active: false });
  } finally {
    classifierBusy = false;
  }
}

function applySettingsToNodes(session) {
  const s = session.state.settings;
  if (!session.ctx) return;
  const now = session.ctx.currentTime;
  if (session.makeupNode) {
    const active = s.enabled && s.balanceEnabled;
    session.makeupNode.gain.setTargetAtTime(active ? dbToLinear(s.boostDb) : 1, now, 0.03);
  }
  if (session.compressorNode) {
    const active = s.enabled && s.balanceEnabled;
    session.compressorNode.threshold.setTargetAtTime(s.ceilingDb, now, 0.03);
    session.compressorNode.knee.setTargetAtTime(active ? 4 : 6, now, 0.03);
    session.compressorNode.ratio.setTargetAtTime(active ? 8 : 1, now, 0.03);
    session.compressorNode.attack.setTargetAtTime(0.005, now, 0.03);
    session.compressorNode.release.setTargetAtTime(0.18, now, 0.03);
  }
  if (session.workletNode) {
    session.workletNode.port.postMessage({
      type: 'config',
      enabled: s.enabled,
      manualMute: s.manualMute,
      laughterEnabled: s.laughterEnabled,
      attenuationDb: s.attenuationDb,
    });
  }
}

function computeMode(session) {
  const s = session.state.settings;
  if (!s.enabled) return { gain: 1, mode: 'off' };
  if (s.manualMute) return { gain: 0, mode: 'mute' };
  if (s.laughterEnabled && session.state.detectionActive) {
    return { gain: dbToLinear(s.attenuationDb), mode: 'duck' };
  }
  if (s.balanceEnabled) return { gain: 1, mode: 'balance' };
  return { gain: 1, mode: 'normal' };
}

function tick(session) {
  if (session.cleaned || !session.state.running) return;
  syncModelState(session);
  if (session.workletNode) {
    session.workletNode.port.postMessage({ type: 'detection', active: session.state.detectionActive });
  }
  const m = computeMode(session);
  session.state.gain = m.gain;
  session.state.mode = m.mode;
  session.state.balanceReduction = (session.state.settings.enabled && session.state.settings.balanceEnabled && session.compressorNode)
    ? session.compressorNode.reduction
    : 0;
  session.state.audioContextState = session.ctx?.state ?? null;
  session.state.sampleRate = session.ctx?.sampleRate ?? null;
  if (session.sourceAnalyser) {
    if (!session.sourceTimeBuf || session.sourceTimeBuf.length !== session.sourceAnalyser.fftSize) {
      session.sourceTimeBuf = new Float32Array(session.sourceAnalyser.fftSize);
    }
    session.sourceAnalyser.getFloatTimeDomainData(session.sourceTimeBuf);
    let sum = 0;
    for (let i = 0; i < session.sourceTimeBuf.length; i += 1) sum += session.sourceTimeBuf[i] * session.sourceTimeBuf[i];
    session.state.sourceRms = Math.sqrt(sum / session.sourceTimeBuf.length);
  } else {
    session.state.sourceRms = 0;
  }
  const track = session.stream?.getAudioTracks?.()[0];
  session.state.trackState = track ? track.readyState : null;
  classifyOnce(session);
}

function cleanupSession(session, reason = 'stopped') {
  if (!session || session.cleaned) return;
  session.cleaned = true;
  if (sessions.get(session.tabId) === session) sessions.delete(session.tabId);

  const s = session.state;
  s.running = false;
  s.error = null;
  s.stoppedReason = reason;
  s.rms = 0;
  s.sourceRms = 0;
  s.outputRms = 0;
  s.gain = 1;
  s.balanceReduction = 0;
  s.mode = 'off';
  s.detectionScore = 0;
  s.detectionActive = false;
  s.detectionTop = '';
  s.pcmBlocks = 0;
  s.audioContextState = null;
  s.sampleRate = null;
  s.trackState = null;

  if (session.tickTimer) clearInterval(session.tickTimer);
  session.tickTimer = null;
  session.gate?.reset();
  resetRing(session);

  try { session.workletNode?.disconnect(); } catch {}
  try { session.compressorNode?.disconnect(); } catch {}
  try { session.makeupNode?.disconnect(); } catch {}
  try { session.sourceAnalyserSink?.disconnect(); } catch {}
  try { session.sourceAnalyser?.disconnect(); } catch {}
  try { session.sourceNode?.disconnect(); } catch {}
  session.workletNode = null;
  session.compressorNode = null;
  session.makeupNode = null;
  session.sourceAnalyserSink = null;
  session.sourceAnalyser = null;
  session.sourceTimeBuf = null;
  session.sourceNode = null;
  if (session.stream) {
    for (const t of session.stream.getTracks()) {
      try { t.stop(); } catch {}
    }
    session.stream = null;
  }
  if (session.ctx) {
    session.ctx.close().catch(() => {});
    session.ctx = null;
  }
  chrome.runtime.sendMessage({ type: 'capture-state', running: false, tabId: session.tabId }).catch(() => {});
}

function createSession(tabId, rawSettings) {
  return {
    tabId,
    cleaned: false,
    state: createEmptyState(tabId, rawSettings),
    ctx: null,
    stream: null,
    sourceNode: null,
    sourceAnalyser: null,
    sourceAnalyserSink: null,
    sourceTimeBuf: null,
    makeupNode: null,
    compressorNode: null,
    workletNode: null,
    tickTimer: null,
    gate: null,
    ring: { data: new Float32Array(WINDOW_SAMPLES), write: 0, count: 0 },
  };
}

async function startCapture(streamId, tabId, rawSettings) {
  const id = Number(tabId);
  if (!Number.isFinite(id)) return { ok: false, error: t('errorMissingTabId', '缺少标签页 ID。') };
  if (startingTabs.has(id)) return { ok: false, error: t('errorStarting', '正在启动，请稍候。') };

  const existing = sessions.get(id);
  if (existing) cleanupSession(existing, 'restarted');

  startingTabs.add(id);
  const session = createSession(id, rawSettings);
  // Preload YAMNet + calibration concurrently with tab capture and graph setup.
  loadDetector().catch(() => {
    // Model state is read by each session's tick; nothing to throw here.
  });
  try {
    session.state.settings = normalizeSettings(rawSettings);
    session.stream = await navigator.mediaDevices.getUserMedia({
      audio: { mandatory: { chromeMediaSource: 'tab', chromeMediaSourceId: streamId } },
      video: false,
    });
    session.ctx = new AudioContext();
    await session.ctx.audioWorklet.addModule(chrome.runtime.getURL('src/worklet.js'));

    session.sourceNode = session.ctx.createMediaStreamSource(session.stream);
    // Passive pre-balance tap so the popup's “原声音量” reflects the captured tab audio itself.
    session.sourceAnalyser = session.ctx.createAnalyser();
    session.sourceAnalyser.fftSize = 2048;
    session.sourceAnalyser.smoothingTimeConstant = 0;
    session.sourceAnalyserSink = session.ctx.createGain();
    session.sourceAnalyserSink.gain.value = 0;
    session.sourceNode.connect(session.sourceAnalyser);
    session.sourceAnalyser.connect(session.sourceAnalyserSink);
    session.sourceAnalyserSink.connect(session.ctx.destination);
    session.sourceTimeBuf = new Float32Array(session.sourceAnalyser.fftSize);

    session.makeupNode = session.ctx.createGain();
    session.compressorNode = session.ctx.createDynamicsCompressor();
    session.workletNode = new AudioWorkletNode(session.ctx, 'ducker', {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      outputChannelCount: [2],
    });

    session.sourceNode.connect(session.makeupNode);
    session.makeupNode.connect(session.compressorNode);
    session.compressorNode.connect(session.workletNode);
    session.workletNode.connect(session.ctx.destination);

    session.workletNode.port.onmessage = (event) => {
      if (session.cleaned) return;
      const msg = event.data || {};
      if (msg.type === 'pcm') {
        session.state.pcmBlocks += 1;
        pushRing(session, msg.samples);
      } else if (msg.type === 'meter') {
        session.state.rms = msg.inputRms;
        session.state.outputRms = msg.outputRms;
      }
    };

    const track = session.stream.getAudioTracks?.()[0];
    if (track) {
      track.onended = () => {
        if (!session.cleaned && session.state.running) cleanupSession(session, 'track-ended');
      };
    }

    applySettingsToNodes(session);
    if (session.ctx.state === 'suspended') await session.ctx.resume();

    session.state.running = true;
    sessions.set(id, session);
    resetRing(session);
    session.tickTimer = setInterval(() => tick(session), TICK_MS);
    tick(session);

    loadDetector().catch(() => {
      // Model state is read by each session's tick; nothing to throw here.
    });

    chrome.runtime.sendMessage({ type: 'capture-state', running: true, tabId: id }).catch(() => {});
    return { ok: true, tabId: id };
  } catch (error) {
    const message = String(error?.message ?? error);
    session.state.error = message;
    cleanupSession(session, 'error');
    return { ok: false, error: message };
  } finally {
    startingTabs.delete(id);
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const type = message?.type;
  if (type === 'offscreen-start') {
    startCapture(message.streamId, message.tabId, message.settings).then(sendResponse);
    return true;
  }
  if (type === 'offscreen-stop') {
    if (message.tabId != null) {
      const session = sessions.get(Number(message.tabId));
      if (session) cleanupSession(session, 'stopped');
    } else {
      for (const session of [...sessions.values()]) cleanupSession(session, 'stopped');
    }
    sendResponse({ ok: true });
    return false;
  }
  if (type === 'offscreen-set-mute') {
    const session = sessions.get(Number(message.tabId));
    if (session) {
      session.state.settings.manualMute = Boolean(message.muted);
      applySettingsToNodes(session);
    }
    sendResponse({ ok: true });
    return false;
  }
  if (type === 'offscreen-update-settings') {
    const incoming = normalizeSettings(message.settings);
    for (const session of sessions.values()) {
      const keepMute = session.state.settings.manualMute;
      session.state.settings = { ...incoming, manualMute: keepMute };
      applySettingsToNodes(session);
    }
    sendResponse({ ok: true });
    return false;
  }
  if (type === 'offscreen-get-state') {
    const activeTabs = [...sessions.keys()];
    const session = message.tabId != null ? sessions.get(Number(message.tabId)) : null;
    sendResponse({
      ok: true,
      state: session ? { ...session.state } : null,
      activeTabs,
    });
    return false;
  }
  return false;
});