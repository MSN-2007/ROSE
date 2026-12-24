// AudioWorklet: resamples microphone input to 16 kHz mono int16 and posts ~128 ms blocks.
class Mic extends AudioWorkletProcessor {
  constructor() { super(); this.out = new Int16Array(2048); this.n = 0; this.pos = 0; }
  process(inputs) {
    const input = inputs[0][0];
    if (!input) return true;
    const step = sampleRate / 16000;
    for (; this.pos < input.length; this.pos += step) {
      const from = Math.floor(this.pos), to = Math.min(input.length, Math.max(from + 1, Math.floor(this.pos + step)));
      let sum = 0;
      for (let i = from; i < to; i++) sum += input[i];
      this.out[this.n++] = Math.max(-1, Math.min(1, sum / (to - from))) * 32767;
      if (this.n === this.out.length) { this.port.postMessage(this.out.slice().buffer); this.n = 0; }
    }
    this.pos -= input.length;
    return true;
  }
}
registerProcessor("mic", Mic);
