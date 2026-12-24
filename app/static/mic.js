class Samples extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(1280);
    this.index = this.phase = this.total = this.count = 0;
  }
  process(inputs) {
    for (const f of inputs[0][0] || []) {
      this.phase += 16000;
      this.total += f;
      this.count++;
      if (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        this.frame[this.index++] = Math.max(-32768, Math.min(32767, this.total * 32767 / this.count));
        this.total = this.count = 0;
        if (this.index === 1280) {
          this.port.postMessage(this.frame);
          this.index = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("b1-pcm", Samples);
