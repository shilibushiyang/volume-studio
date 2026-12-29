// Pure settings schema. No chrome.* APIs here so a desktop shell can reuse it.

export const DEFAULT_SETTINGS = Object.freeze({
  enabled: true,
  laughterEnabled: true,
  attenuationDb: -70,
  balanceEnabled: true,
  ceilingDb: -16,
  boostDb: 6,
  manualMute: false,
});

function clamp(value, min, max, fallback) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, n));
}

function snapToStep(value, min, max, step, fallback) {
  const n = clamp(value, min, max, fallback);
  return Math.min(max, Math.max(min, Math.round((n - min) / step) * step + min));
}

export function normalizeSettings(input = {}) {
  const src = input && typeof input === 'object' ? input : {};
  return {
    // 弹窗里的“启用音频处理”总开关已移除：处理始终启用，保留字段兼容旧存储与底层模块。
    enabled: true,
    laughterEnabled: src.laughterEnabled !== false,
    // 刻度：压制强度每 10 dB 一档（-30…-90）；压缩点每 2 dB 一档（-24…0）；小声提升每 1 dB 一档（0…+12）。
    attenuationDb: snapToStep(src.attenuationDb, -90, 0, 10, DEFAULT_SETTINGS.attenuationDb),
    balanceEnabled: src.balanceEnabled !== false,
    ceilingDb: snapToStep(src.ceilingDb, -24, 0, 2, DEFAULT_SETTINGS.ceilingDb),
    boostDb: snapToStep(src.boostDb, 0, 12, 1, DEFAULT_SETTINGS.boostDb),
    manualMute: src.manualMute === true,
  };
}

export function dbToLinear(db) {
  return Math.pow(10, Number(db) / 20);
}