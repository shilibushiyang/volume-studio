// Offscreen document: browser adapter around the pure core modules.
// Owns tab audio capture, Web Audio graph and the bundled YAMNet classifier.

import { AudioClassifier, FilesetResolver } from '../vendor/mediapipe/audio_bundle.mjs';
import { normalizeSettings, dbToLinear } from '../core/settings.js';
import { scoreFromCategories, LaughterGate } from '../core/detector.js';

const WINDOW_SAMPLES = 15600; // YAMNet input: 0.975 s @ 16 kHz
const TICK_MS = 100;
const MIN_RMS = 0.0015;

const state = {
  running: false,
  starting: false,
  error: null,
  tabId: null,
  rms: 0,
  sourceRms: 0,
  outputRms: 0,
  gain: 1,
  mode: 'off',
  detectionScore: 0,
  detectionLabel: '',
  detectionActive: false,
  detectionTop: '',
  modelState: 'idle',
  modelError: null,
  inferenceMs: 0,
  pcmBlocks: 0,
  audioContextState: null,
  sampleRate: null,
  trackState: null,
  balanceReduction: 0,
  settings: normalizeSettings(),
  stoppedReason: null,
};

let ctx = null;
let stream = null;
let sourceNode = null;
let sourceAnalyser = null;
let sourceAnalyserSink = null;
let sourceTimeBuf = null;
let makeupNode = null;
let compressorNode = null;
let workletNode = null;
let tickTimer = null;
let classifying = false;
let classifier = null;
let calibration = null;
let gate = null;

const ring = { data: new Float32Array(WINDOW_SAMPLES), write: 0, count: 0 };

function resetRing() {
  ring.write = 0;
  ring.count = 0;
}

function pushRing(samples) {
  const data = ring.data;
  for (let i = 0; i < samples.length; i += 1) {
    data[ring.write] = samples[i];
    ring.write = (ring.write + 1) % WINDOW_SAMPLES;
    if (ring.count < WINDOW_SAMPLES) ring.count += 1;
  }
}

function readWindow() {
  const out = new Float32Array(WINDOW_SAMPLES);
  const n = ring.count;
  const start = (ring.write - n + WINDOW_SAMPLES) % WINDOW_SAMPLES;
  for (let i = 0; i < n; i += 1) out[WINDOW_SAMPLES - n + i] = ring.data[(start + i) % WINDOW_SAMPLES];
  return out;
}

async function loadDetector() {
  if (classifier && calibration) return;
  const calRes = await fetch(chrome.runtime.getURL('models/laughter-calibration.json'));
  calibration = await calRes.json();
  gate = new LaughterGate(calibration);

  state.modelState = 'loading';
  const fileset = await FilesetResolver.forAudioTasks(chrome.runtime.getURL('vendor/mediapipe/wasm'), false);
  const modelRes = await fetch(chrome.runtime.getURL('models/yamnet.tflite'));
  if (!modelRes.ok) throw new Error(`模型加载失败 ${modelRes.status}`);
  const modelBuffer = new Uint8Array(await modelRes.arrayBuffer());
  classifier = await AudioClassifier.createFromOptions(fileset, {
    baseOptions: { modelAssetBuffer: modelBuffer },
    maxResults: 600,
    scoreThreshold: 0,
  });
  state.modelState = 'ready';
}

async function classifyOnce() {
  if (classifying || !classifier || !calibration) return;
  if (ring.count < WINDOW_SAMPLES * 0.5) return;
  if (state.rms * 1000 < MIN_RMS * 1000) return; // near-silence, skip

  classifying = true;
  const started = performance.now();
  try {
    const wave = readWindow();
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
    const { score, label, scores, topScore, topClass } = scoreFromCategories(categories, calibration);
    const res = gate.update(score, performance.now(), { scores, topScore, topClass });
    state.inferenceMs = Math.round(performance.now() - started);
    state.detectionScore = score;
    state.detectionLabel = label;
    state.detectionActive = Boolean(res.active);
    // Push to the worklet immediately instead of waiting for the next tick.
    workletNode?.port.postMessage({ type: 'detection', active: state.detectionActive });
    state.detectionTop = categories
      .sort((a, b) => b.score - a.score)
      .slice(0, 5)
      .map((c) => `${c.name}:${c.score.toFixed(2)}`)
      .join(' · ');
  } catch (error) {
    state.modelState = 'error';
    state.modelError = String(error?.message ?? error);
    state.detectionActive = false;
    workletNode?.port.postMessage({ type: 'detection', active: false });
  } finally {
    classifying = false;
  }
}

function applySettingsToNodes() {
  const s = state.settings;
  if (!ctx) return;
  const now = ctx.currentTime;
  if (makeupNode) {
    const active = s.enabled && s.balanceEnabled;
    makeupNode.gain.setTargetAtTime(active ? dbToLinear(s.boostDb) : 1, now, 0.03);
  }
  if (compressorNode) {
    const active = s.enabled && s.balanceEnabled;
    compressorNode.threshold.setTargetAtTime(s.ceilingDb, now, 0.03);
    compressorNode.knee.setTargetAtTime(active ? 4 : 6, now, 0.03);
    compressorNode.ratio.setTargetAtTime(active ? 8 : 1, now, 0.03);
    compressorNode.attack.setTargetAtTime(0.005, now, 0.03);
    compressorNode.release.setTargetAtTime(0.18, now, 0.03);
  }
  if (workletNode) {
    workletNode.port.postMessage({
      type: 'config',
      enabled: s.enabled,
      manualMute: s.manualMute,
      laughterEnabled: s.laughterEnabled,
      attenuationDb: s.attenuationDb,
    });
  }
}

function computeMode() {
  const s = state.settings;
  if (!s.enabled) return { gain: 1, mode: 'off' };
  if (s.manualMute) return { gain: 0, mode: 'mute' };
  if (s.laughterEnabled && state.detectionActive) {
    return { gain: dbToLinear(s.attenuationDb), mode: 'duck' };
  }
  if (s.balanceEnabled) return { gain: 1, mode: 'balance' };
  return { gain: 1, mode: 'normal' };
}

function tick() {
  if (!state.running) return;
  if (workletNode) workletNode.port.postMessage({ type: 'detection', active: state.detectionActive });
  const m = computeMode();
  state.gain = m.gain;
  state.mode = m.mode;
  state.balanceReduction = (state.settings.enabled && state.settings.balanceEnabled && compressorNode) ? compressorNode.reduction : 0;
  state.audioContextState = ctx?.state ?? null;
  state.sampleRate = ctx?.sampleRate ?? null;
  if (sourceAnalyser) {
    if (!sourceTimeBuf || sourceTimeBuf.length !== sourceAnalyser.fftSize) {
      sourceTimeBuf = new Float32Array(sourceAnalyser.fftSize);
    }
    sourceAnalyser.getFloatTimeDomainData(sourceTimeBuf);
    let sum = 0;
    for (let i = 0; i < sourceTimeBuf.length; i += 1) sum += sourceTimeBuf[i] * sourceTimeBuf[i];
    state.sourceRms = Math.sqrt(sum / sourceTimeBuf.length);
  } else {
    state.sourceRms = 0;
  }
  const track = stream?.getAudioTracks?.()[0];
  state.trackState = track ? track.readyState : null;
  classifyOnce();
}

function cleanup(reason = 'stopped') {
  state.running = false;
  state.starting = false;
  state.error = null;
  state.stoppedReason = reason;
  state.rms = 0;
  state.sourceRms = 0;
  state.outputRms = 0;
  state.gain = 1;
  state.balanceReduction = 0;
  state.mode = 'off';
  state.detectionScore = 0;
  state.detectionActive = false;
  state.detectionTop = '';
  state.pcmBlocks = 0;
  if (tickTimer) clearInterval(tickTimer);
  tickTimer = null;
  gate?.reset();
  resetRing();

  try { workletNode?.disconnect(); } catch {}
  try { compressorNode?.disconnect(); } catch {}
  try { makeupNode?.disconnect(); } catch {}
  try { sourceAnalyserSink?.disconnect(); } catch {}
  try { sourceAnalyser?.disconnect(); } catch {}
  try { sourceNode?.disconnect(); } catch {}
  workletNode = null;
  compressorNode = null;
  makeupNode = null;
  sourceAnalyserSink = null;
  sourceAnalyser = null;
  sourceTimeBuf = null;
  sourceNode = null;
  if (stream) {
    for (const t of stream.getTracks()) {
      try { t.stop(); } catch {}
    }
    stream = null;
  }
  if (ctx) {
    ctx.close().catch(() => {});
    ctx = null;
  }
  chrome.runtime.sendMessage({ type: 'capture-state', running: false, tabId: state.tabId }).catch(() => {});
}

async function startCapture(streamId, tabId, rawSettings) {
  if (state.starting) throw new Error('正在启动，请稍候。');
  if (state.running) cleanup('restarted');
  state.starting = true;
  state.error = null;
  state.tabId = tabId ?? null;
  try {
    state.settings = normalizeSettings(rawSettings);
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { mandatory: { chromeMediaSource: 'tab', chromeMediaSourceId: streamId } },
      video: false,
    });
    ctx = new AudioContext();
    await ctx.audioWorklet.addModule(chrome.runtime.getURL('src/worklet.js'));

    sourceNode = ctx.createMediaStreamSource(stream);
    // Passive pre-balance tap so the popup's “原声音量” reflects the captured tab audio itself.
    sourceAnalyser = ctx.createAnalyser();
    sourceAnalyser.fftSize = 2048;
    sourceAnalyser.smoothingTimeConstant = 0;
    sourceAnalyserSink = ctx.createGain();
    sourceAnalyserSink.gain.value = 0;
    sourceNode.connect(sourceAnalyser);
    sourceAnalyser.connect(sourceAnalyserSink);
    sourceAnalyserSink.connect(ctx.destination);
    sourceTimeBuf = new Float32Array(sourceAnalyser.fftSize);

    makeupNode = ctx.createGain();
    compressorNode = ctx.createDynamicsCompressor();
    workletNode = new AudioWorkletNode(ctx, 'ducker', {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      outputChannelCount: [2],
    });

    sourceNode.connect(makeupNode);
    makeupNode.connect(compressorNode);
    compressorNode.connect(workletNode);
    workletNode.connect(ctx.destination);

    workletNode.port.onmessage = (event) => {
      const msg = event.data || {};
      if (msg.type === 'pcm') {
        state.pcmBlocks += 1;
        pushRing(msg.samples);
      } else if (msg.type === 'meter') {
        state.rms = msg.inputRms;
        state.outputRms = msg.outputRms;
      }
    };

    const track = stream.getAudioTracks?.()[0];
    if (track) {
      track.onended = () => {
        if (state.running) cleanup('track-ended');
      };
    }

    applySettingsToNodes();
    if (ctx.state === 'suspended') await ctx.resume();

    state.running = true;
    state.starting = false;
    resetRing();
    tickTimer = setInterval(tick, TICK_MS);
    tick();

    loadDetector().catch((error) => {
      state.modelState = 'error';
      state.modelError = String(error?.message ?? error);
    });

    chrome.runtime.sendMessage({ type: 'capture-state', running: true, tabId: state.tabId }).catch(() => {});
    return { ok: true };
  } catch (error) {
    state.starting = false;
    state.error = String(error?.message ?? error);
    cleanup('error');
    state.error = String(error?.message ?? error);
    return { ok: false, error: state.error };
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const type = message?.type;
  if (type === 'offscreen-start') {
    startCapture(message.streamId, message.tabId, message.settings).then(sendResponse);
    return true;
  }
  if (type === 'offscreen-stop') {
    cleanup('stopped');
    sendResponse({ ok: true });
    return false;
  }
  if (type === 'offscreen-update-settings') {
    state.settings = normalizeSettings(message.settings);
    applySettingsToNodes();
    sendResponse({ ok: true });
    return false;
  }
  if (type === 'offscreen-get-state') {
    sendResponse({ ok: true, state: { ...state } });
    return false;
  }
  return false;
});