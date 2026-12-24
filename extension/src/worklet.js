// AudioWorklet: applies ducking gain envelope, emits 16 kHz mono PCM for local
// YAMNet detection and periodic level meters. Self-contained (no imports).

const TARGET_SR = 16000;
const PCM_CHUNK = 1600; // 0.1 s @ 16k

class DuckerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.enabled = true;
    this.manualMute = false;
    this.detectionActive = false;
    this.laughterEnabled = true;
    this.attenuationGain = Math.pow(10, -70 / 20);
    this.gain = 1;
    this.attackCoef = Math.exp(-1 / (0.008 * sampleRate));
    this.releaseCoef = Math.exp(-1 / (0.18 * sampleRate));

    this.ratio = sampleRate / TARGET_SR;
    this.decAcc = 0;
    this.decCnt = 0;
    this.pcmOut = new Float32Array(PCM_CHUNK);
    this.pcmPos = 0;

    this.meterLen = Math.max(1, Math.round(sampleRate * 0.1));
    this.meterCnt = 0;
    this.inAcc = 0;
    this.outAcc = 0;

    this.port.onmessage = (event) => {
      const msg = event.data || {};
      if (msg.type === 'config') {
        if (typeof msg.enabled === 'boolean') this.enabled = msg.enabled;
        if (typeof msg.manualMute === 'boolean') this.manualMute = msg.manualMute;
        if (typeof msg.laughterEnabled === 'boolean') this.laughterEnabled = msg.laughterEnabled;
        if (msg.attenuationDb !== undefined) {
          this.attenuationGain = Math.pow(10, Math.max(-90, Math.min(0, Number(msg.attenuationDb))) / 20);
        }
        if (typeof msg.detectionActive === 'boolean') this.detectionActive = msg.detectionActive;
      } else if (msg.type === 'detection') {
        this.detectionActive = Boolean(msg.active);
      } else if (msg.type === 'reset') {
        this.gain = 1;
        this.decAcc = 0;
        this.decCnt = 0;
        this.pcmPos = 0;
      }
    };
  }

  currentTarget() {
    if (!this.enabled) return 1;
    if (this.manualMute) return 0;
    if (this.laughterEnabled && this.detectionActive) return this.attenuationGain;
    return 1;
  }

  emitPcm(sample) {
    this.decAcc += sample;
    this.decCnt += 1;
    if (this.decCnt >= this.ratio) {
      this.pcmOut[this.pcmPos] = this.decAcc / this.decCnt;
      this.pcmPos += 1;
      this.decAcc = 0;
      this.decCnt = 0;
      if (this.pcmPos >= PCM_CHUNK) {
        const out = this.pcmOut;
        this.port.postMessage({ type: 'pcm', samples: out }, [out.buffer]);
        this.pcmOut = new Float32Array(PCM_CHUNK);
        this.pcmPos = 0;
      }
    }
  }

  process(inputs, outputs) {
    const input = inputs[0];
    const output = outputs[0];
    if (!input || input.length === 0 || !output || output.length === 0) return true;

    const inCount = input.length;
    const outCount = output.length;
    const frames = output[0].length;
    const target = this.currentTarget();
    const attack = target < this.gain;
    const coef = attack ? this.attackCoef : this.releaseCoef;

    for (let i = 0; i < frames; i += 1) {
      this.gain = target + (this.gain - target) * coef;
      let mono = 0;
      for (let ch = 0; ch < inCount; ch += 1) mono += input[ch][i];
      mono /= inCount;

      for (let ch = 0; ch < outCount; ch += 1) {
        const srcCh = ch < inCount ? ch : (inCount === 1 ? 0 : ch % inCount);
        output[ch][i] = input[srcCh][i] * this.gain;
      }

      this.emitPcm(mono);
      this.inAcc += mono * mono;
      this.outAcc += mono * this.gain * (mono * this.gain);
      this.meterCnt += 1;
      if (this.meterCnt >= this.meterLen) {
        this.port.postMessage({
          type: 'meter',
          inputRms: Math.sqrt(this.inAcc / this.meterCnt),
          outputRms: Math.sqrt(this.outAcc / this.meterCnt),
        });
        this.meterCnt = 0;
        this.inAcc = 0;
        this.outAcc = 0;
      }
    }
    return true;
  }
}

registerProcessor('ducker', DuckerProcessor);