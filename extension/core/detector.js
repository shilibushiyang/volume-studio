// Pure laughter-gate core: takes YAMNet category scores and returns a boolean
// active state with hold time. No chrome.* or DOM dependency.

export function scoreFromCategories(categories, calibration) {
  const scores = new Map();
  let topScore = 0;
  let topClass = '';
  for (const cat of categories ?? []) {
    const name = cat?.name ?? '';
    if (!name) continue;
    const v = Number(cat.score ?? 0);
    if (v > (scores.get(name) ?? 0)) scores.set(name, v);
    if (v > topScore) {
      topScore = v;
      topClass = name;
    }
  }

  let best = 0;
  let bestClass = '';
  for (const group of calibration?.groups ?? []) {
    for (const name of group.names ?? []) {
      const v = scores.get(name) ?? 0;
      if (v > best) {
        best = v;
        bestClass = name;
      }
    }
  }
  return { score: best, label: bestClass, scores, topScore, topClass };
}

export class LaughterGate {
  constructor(calibration) {
    this.calibration = calibration ?? {};
    this.threshold = Number(this.calibration.threshold ?? 0.10);
    this.holdMs = Number(this.calibration.holdMs ?? 1200);

    // 普通说话 / 背景音乐保护：当 Speech 或 Music 是最有把握的类别、且目标
    // 分数很低时，不把这点弱响应当成笑声触发，避免正常说话被误压。
    const guard = this.calibration.speechGuard ?? {};
    this.speechGuard = {
      enabled: guard.enabled === true,
      classes: new Set(guard.classes ?? ['Speech', 'Music']),
      dominantMin: Number(guard.dominantMin ?? 0.60),
      targetMax: Number(guard.targetMax ?? 0.10),
    };

    // 触发确认：不再凭单帧 0.04 就压，改为短窗口内累计命中或连续强响应。
    const conf = this.calibration.confirmation ?? {};
    this.confirmation = {
      windowMs: Number(conf.windowMs ?? 800),
      minHits: Math.max(1, Number(conf.minHits ?? 2)),
      strongThreshold: Number(conf.strongThreshold ?? 0.19),
      strongHits: Math.max(1, Number(conf.strongHits ?? 2)),
      strongGapMs: Number(conf.strongGapMs ?? 250),
    };

    const ext = this.calibration.musicExtension ?? {};
    this.musicExtension = {
      enabled: ext.enabled === true,
      musicClass: String(ext.musicClass ?? 'Music'),
      speechClass: String(ext.speechClass ?? 'Speech'),
      musicMin: Number(ext.musicMin ?? 0.8),
      speechMax: Number(ext.speechMax ?? 0.05),
      maxMs: Number(ext.maxMs ?? 15000),
      graceMs: Number(ext.graceMs ?? 250),
      minEventPeak: Number(ext.minEventPeak ?? 0.30),
    };

    this.holdUntil = 0;
    this.lastTriggerAt = -Infinity;
    this.active = false;
    this.hitTimes = [];
    this.strongRun = 0;
    this.lastStrongHitAt = -Infinity;
    this.eventPeak = 0;
  }

  isGuarded(score, aux) {
    const g = this.speechGuard;
    if (!g.enabled || !aux) return false;
    const topClass = String(aux.topClass ?? '');
    const topScore = Number(aux.topScore ?? 0);
    return g.classes.has(topClass) && topScore >= g.dominantMin && score < g.targetMax;
  }

  // aux: { scores: Map, topScore, topClass } from scoreFromCategories.
  // - 单帧弱分不再直接触发；需确认窗口内至少 minHits 次有效命中，或连续强命中。
  // - 一旦进入保持期，后续有效命中仍可刷新保持时间。
  // - 纯音乐延续（musicExtension）只对本次事件峰值足够强的典型笑声生效：
  //   高 Music、近零 Speech 的纯音乐段可把保持延长到最多 maxMs。
  update(score, nowMs, aux = null) {
    const s = Math.max(0, Number(score) || 0);
    const now = Number(nowMs) || 0;
    const guarded = this.isGuarded(s, aux);
    const hit = !guarded && s >= this.threshold;

    // 清理确认窗口之外的旧命中。
    while (this.hitTimes.length && now - this.hitTimes[0] > this.confirmation.windowMs) {
      this.hitTimes.shift();
    }
    if (hit) this.hitTimes.push(now);

    const strong = hit && s >= this.confirmation.strongThreshold;
    if (strong) {
      if (now - this.lastStrongHitAt <= this.confirmation.strongGapMs) this.strongRun += 1;
      else this.strongRun = 1;
      this.lastStrongHitAt = now;
    } else {
      this.strongRun = 0;
    }

    const confirmed =
      this.hitTimes.length >= this.confirmation.minHits ||
      this.strongRun >= this.confirmation.strongHits;
    const wasActive = now < this.holdUntil;
    let extended = false;

    if (confirmed) {
      this.holdUntil = Math.max(this.holdUntil, now + this.holdMs);
      this.lastTriggerAt = now;
      this.eventPeak = Math.max(this.eventPeak, s);
    } else if (hit && wasActive) {
      this.holdUntil = Math.max(this.holdUntil, now + this.holdMs);
      this.lastTriggerAt = now;
      this.eventPeak = Math.max(this.eventPeak, s);
    } else if (aux && this.musicExtension.enabled && now < this.holdUntil + this.musicExtension.graceMs) {
      const m = this.musicExtension;
      if (this.eventPeak >= m.minEventPeak) {
        const scores = aux.scores;
        const music = Number(scores?.get?.(m.musicClass) ?? 0);
        const speech = Number(scores?.get?.(m.speechClass) ?? 0);
        const withinCap = now - this.lastTriggerAt <= m.maxMs;
        if (withinCap && music >= m.musicMin && speech <= m.speechMax) {
          this.holdUntil = Math.max(this.holdUntil, now + this.holdMs);
          extended = true;
        }
      }
    }

    if (!extended && now >= this.holdUntil + this.musicExtension.graceMs) {
      this.eventPeak = 0;
      this.strongRun = 0;
    }
    this.active = now < this.holdUntil;
    return {
      active: this.active,
      score: s,
      guarded,
      extended,
      holdRemainingMs: Math.max(0, this.holdUntil - now),
    };
  }

  reset() {
    this.holdUntil = 0;
    this.lastTriggerAt = -Infinity;
    this.active = false;
    this.hitTimes = [];
    this.strongRun = 0;
    this.lastStrongHitAt = -Infinity;
    this.eventPeak = 0;
  }
}