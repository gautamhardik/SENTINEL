import type { Ending } from './scenery';

// All sounds are synthesised in the browser: there are no audio files to load.
const SCALE = [523.25, 587.33, 698.46, 783.99, 880]; // C5 D5 F5 G5 A5

export class Sound {
  private readonly context = new AudioContext();
  private readonly out = this.context.createGain();
  private readonly room = this.context.createGain();
  private readonly rolling: { gain: GainNode; filter: BiquadFilterNode };
  private readonly hiss: AudioBuffer;

  constructor() {
    const { context } = this;
    const limiter = context.createDynamicsCompressor();
    this.out.gain.value = 0.55;
    this.out.connect(limiter).connect(context.destination);

    this.hiss = context.createBuffer(1, context.sampleRate * 2, context.sampleRate);
    const samples = this.hiss.getChannelData(0);
    for (let i = 0; i < samples.length; i++) samples[i] = Math.random() * 2 - 1;

    // A short echo makes the synthetic tones sound like they are in a place.
    const delay = context.createDelay(1);
    const back = context.createGain();
    const soft = context.createBiquadFilter();
    delay.delayTime.value = 0.21;
    back.gain.value = 0.36;
    soft.type = 'lowpass';
    soft.frequency.value = 2600;
    this.room.gain.value = 0.35;
    this.room.connect(delay).connect(soft).connect(this.out);
    soft.connect(back).connect(delay);

    const source = context.createBufferSource();
    source.buffer = this.hiss;
    source.loop = true;
    const filter = context.createBiquadFilter();
    filter.type = 'bandpass';
    filter.frequency.value = 300;
    filter.Q.value = 1.1;
    const gain = context.createGain();
    gain.gain.value = 0;
    source.connect(filter).connect(gain).connect(this.out);
    source.start();
    this.rolling = { gain, filter };
  }

  resume(): void {
    void this.context.resume();
  }

  pause(): void {
    void this.context.suspend();
  }

  close(): void {
    void this.context.close();
  }

  private tone(
    frequency: number, seconds: number, { type = 'sine', volume = 0.3, to = frequency, delay = 0 }: {
      type?: OscillatorType; volume?: number; to?: number; delay?: number;
    } = {},
  ): void {
    const at = this.context.currentTime + delay;
    const oscillator = this.context.createOscillator();
    const gain = this.context.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, at);
    oscillator.frequency.exponentialRampToValueAtTime(Math.max(20, to), at + seconds);
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(volume, at + 0.008);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + seconds);
    oscillator.connect(gain);
    gain.connect(this.out);
    gain.connect(this.room);
    oscillator.start(at);
    oscillator.stop(at + seconds + 0.02);
  }

  private wind(seconds: number, from: number, to: number, volume: number, delay = 0): void {
    const at = this.context.currentTime + delay;
    const source = this.context.createBufferSource();
    source.buffer = this.hiss;
    source.loop = true;
    const filter = this.context.createBiquadFilter();
    filter.type = 'bandpass';
    filter.Q.value = 0.9;
    filter.frequency.setValueAtTime(from, at);
    filter.frequency.exponentialRampToValueAtTime(to, at + seconds);
    const gain = this.context.createGain();
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(volume, at + seconds * 0.4);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + seconds);
    source.connect(filter).connect(gain).connect(this.out);
    source.start(at);
    source.stop(at + seconds + 0.05);
  }

  /** A glass tick, for buttons. */
  tick(step = 0): void {
    this.tone(1250 * 2 ** (step / 12), 0.09, { volume: 0.12 });
    this.tone(2900 * 2 ** (step / 12), 0.05, { volume: 0.05 });
  }

  /** Changing the size: bigger is deeper. `weight` is 0 to 1. */
  inflate(weight: number): void {
    this.tone(620 - weight * 420, 0.07, { type: 'triangle', volume: 0.09 });
  }

  swap(): void {
    this.wind(0.35, 500, 2400, 0.12);
    this.tone(392, 0.25, { to: 784, volume: 0.12 });
  }

  launch(): void {
    this.tone(180, 0.22, { to: 70, volume: 0.5 });
    this.wind(1.4, 220, 1200, 0.16, 0.4);
  }

  /** `speed` is 0 to 1. */
  roll(speed: number): void {
    const now = this.context.currentTime;
    this.rolling.gain.gain.setTargetAtTime(speed * 0.24, now, 0.06);
    this.rolling.filter.frequency.setTargetAtTime(180 + speed * 900, now, 0.08);
  }

  hoop(index: number, raises: boolean): void {
    const note = SCALE[raises ? index : SCALE.length - 1 - index] * (raises ? 0.944 : 1);
    this.tone(note, 0.9, { volume: 0.26 });
    this.tone(note * 2.01, 0.5, { volume: 0.1 });
    this.tone(note * 1.5, 0.7, { volume: 0.1, delay: 0.05 });
    this.wind(0.5, 2600, 500, 0.14);
  }

  fly(): void {
    this.wind(1.7, 400, 2200, 0.2);
  }

  land(ending: Ending): void {
    this.tone(150, 0.3, { to: 48, volume: 0.7 });
    if (ending === 'approved') {
      [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => this.tone(f, 0.9, { volume: 0.2, delay: 0.12 + i * 0.09 }));
    } else if (ending === 'monitored') {
      [440, 554.37, 493.88].forEach((f, i) => this.tone(f, 0.7, { volume: 0.2, delay: 0.15 + i * 0.16, type: 'triangle' }));
    } else {
      this.tone(98, 1.6, { type: 'sawtooth', volume: 0.16, to: 73, delay: 0.1 });
      for (let i = 0; i < 3; i++) this.tone(1870 + i * 430, 0.5, { volume: 0.12, delay: 0.75 + i * 0.03 });
      this.tone(82, 0.4, { volume: 0.6, to: 40, delay: 0.75 });
      if (ending === 'critical') this.wind(0.5, 5200, 1800, 0.35, 1.5);
    }
  }
}
