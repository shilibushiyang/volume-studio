// Pure gain policy: decides the ducker target gain from settings + detection.

import { dbToLinear } from './settings.js';

export function duckTargetGain(settings, detectionActive) {
  if (!settings.enabled) return { gain: 1, mode: 'off' };
  if (settings.manualMute) return { gain: 0, mode: 'mute' };
  if (settings.laughterEnabled && detectionActive) {
    return { gain: dbToLinear(settings.attenuationDb), mode: 'duck' };
  }
  return { gain: 1, mode: 'normal' };
}

// Pure helper for manual current-video intervals (elapsed capture seconds).
export function findActiveInterval(intervals, elapsedSec) {
  for (const item of intervals ?? []) {
    if (elapsedSec >= item.startSec && elapsedSec < item.endSec) return item;
  }
  return null;
}