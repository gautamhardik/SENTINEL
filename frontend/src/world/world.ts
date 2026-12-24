import {
  HalfFloatType, MathUtils, PerspectiveCamera, Quaternion, Scene, Vector2, Vector3, WebGLRenderTarget, WebGLRenderer,
} from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { KINDS, Marble } from './marble';
import { MOODS, Mood, MoodName, blendMood } from './moods';
import {
  Balloons, CloudSea, Confetti, Ending, Finish, Hoops, Trail, bounceOut, dice, makePuffs, makeSky, makeTrack,
} from './scenery';
import { liveMood, shared } from './shading';
import type { Sound } from './sound';
import { CHANNEL, HOOPS, Track, newFrame } from './track';

export type Stage = 'home' | 'workshop' | 'run' | 'finish';
export type { Ending } from './scenery';

export interface RunResult {
  /** One number per reason, strongest first. Positive raised the risk. */
  impacts: number[];
  ending: Ending;
}

export interface WorldEvents {
  /** The marble went through hoop `index`. */
  hoop?: (index: number) => void;
  /** All hoops are behind the marble. */
  passed?: () => void;
  landed?: () => void;
  /** After a failed request the marble has rolled back to the start. */
  returned?: () => void;
}

interface View {
  position: Vector3;
  target: Vector3;
  up: Vector3;
  fov: number;
  shift: Vector2; // where the subject sits on screen, as a fraction of its size
}

const view = (): View => ({
  position: new Vector3(), target: new Vector3(), up: new Vector3(0, 1, 0), fov: 45, shift: new Vector2(),
});

const LENS = {
  uniforms: {
    tDiffuse: { value: null }, uSpeed: { value: 0 }, uFlash: { value: 0 }, uTime: { value: 0 },
    uAspect: { value: 1 },
  },
  vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }',
  // Speed smears the edges of the picture outwards and splits the colours a little.
  fragmentShader: /* glsl */ `
    uniform sampler2D tDiffuse; uniform float uSpeed, uFlash, uTime, uAspect; varying vec2 vUv;
    float grain(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
    void main() {
      vec2 d = vUv - .5; float r = length(d * vec2(uAspect, 1.)) / max(uAspect, 1.);
      float pull = uSpeed * smoothstep(.12, .62, r) * .085;
      vec3 c = vec3(0.);
      if (pull > .001) {
        float j = grain(gl_FragCoord.xy + uTime * 60.);
        for (int i = 0; i < 7; i++) {
          float k = (float(i) + j) / 7.;
          vec2 at = vUv - d * pull * k;
          c += vec3(texture2D(tDiffuse, at - d * pull * .16).r, texture2D(tDiffuse, at).g, texture2D(tDiffuse, at + d * pull * .16).b);
        }
        c /= 7.;
      } else c = texture2D(tDiffuse, vUv).rgb;
      c *= 1. - smoothstep(.42, .95, r) * .22;
      c += (grain(gl_FragCoord.xy + fract(uTime) * 91.) - .5) * .018;
      gl_FragColor = vec4(mix(c, vec3(1., .98, .92), uFlash), 1.);
    }`,
};

const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
const damp = MathUtils.damp;
const START = 4.2; // where the marble waits on the deck

export class World {
  readonly events: WorldEvents = {};
  sound: Sound | null = null;
  stage: Stage = 'home';

  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(45, 1, 0.1, 2000);
  private readonly composer: EffectComposer;
  private readonly bloom: UnrealBloomPass;
  private readonly lens: ShaderPass;
  private readonly track = new Track();
  private readonly sky = makeSky();
  private readonly sea: CloudSea;
  private readonly balloons = new Balloons();
  private readonly hoops: Hoops;
  private readonly finish: Finish;
  private readonly confetti: Confetti;
  private readonly trail: Trail;
  private readonly marble = new Marble(1);
  private readonly others: { marble: Marble; s: number; size: number }[] = [];
  private readonly middle = new Vector3();

  // Every stage only describes the view it wants; one place blends them and moves the camera.
  private readonly wanted = view();
  private readonly from = view();
  private readonly shown = view();
  private blend = 1;
  private blendTime = 1;

  private readonly frame = newFrame();
  private readonly ahead = newFrame();
  private readonly behind = newFrame();
  private readonly pointer = new Vector2();
  private readonly lean = new Vector2();
  private readonly spin = new Vector2(0.35, 0);
  private readonly turn = new Quaternion();
  private mood: MoodName = 'day';
  private time = 0;
  private size = 0.4;
  private shownSize = 0.4;
  private squash = 0;
  private s = START;
  private speed = 0;
  private slow = 1; // time scale of the run
  private slowLeft = 0;
  private sinceStart = 0;
  private sinceLanding = 0;
  private nextHoop = 0;
  private hidden = 1; // scale of the other marbles
  private flash = 0;
  private result: RunResult | null = null;
  private failed = false;
  private hurried = false; // skip was pressed before the answer arrived
  private raf = 0;
  private last = 0;
  private slowFrames = 0;
  private quality: number;
  private width = 1;
  private height = 1;

  constructor(canvas: HTMLCanvasElement, private readonly calm: boolean) {
    this.renderer = new WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' });
    this.renderer.info.autoReset = false;
    this.quality = Math.min(window.devicePixelRatio || 1, 1.5);

    this.track.frames.forEach((f) => this.middle.add(f.position));
    this.middle.divideScalar(this.track.frames.length);
    const seat = this.track.end.clone();
    this.finish = new Finish(seat);
    this.confetti = new Confetti(seat);
    this.trail = new Trail(this.track);
    this.hoops = new Hoops(this.track);
    this.hoops.set(null);
    this.sea = new CloudSea(-14);

    const random = dice(23);
    for (let i = 0; i < 6; i++) {
      const marble = new Marble((i * 3 + 2) % KINDS.length);
      this.others.push({ marble, s: (i / 6) * this.track.zone('ramp').to, size: 0.42 + random() * 0.2 });
      this.scene.add(marble);
    }
    this.scene.add(
      this.sky, this.sea, makePuffs(this.track), makeTrack(this.track), this.balloons, this.hoops, this.finish,
      this.confetti, this.trail, this.marble,
    );

    const target = new WebGLRenderTarget(1, 1, { type: HalfFloatType, samples: 4 });
    this.composer = new EffectComposer(this.renderer, target);
    this.bloom = new UnrealBloomPass(new Vector2(1, 1), 0.42, 0.7, 1.0);
    this.lens = new ShaderPass(LENS);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.composer.addPass(this.bloom);
    this.composer.addPass(new OutputPass());
    this.composer.addPass(this.lens);

    this.setMood('day', 1);
    if (process.env.NODE_ENV === 'development') Object.assign(window, { world: this });
    this.describe(0);
    this.copyView(this.wanted, this.shown);
  }

  /** Compiles every shader before the first picture, so nothing stutters later. */
  async prepare(): Promise<void> {
    this.finish.show('critical');
    this.finish.traverse((o) => { o.visible = true; });
    this.confetti.visible = true;
    await this.renderer.compileAsync(this.scene, this.camera);
    this.confetti.visible = false;
    this.finish.traverse((o) => { o.visible = true; });
    this.finish.reset();
  }

  /** Small pictures of all seven marbles, for the buttons. */
  portraits(size = 176): string[] {
    const target = new WebGLRenderTarget(size, size, { samples: 4 });
    const scene = new Scene();
    const camera = new PerspectiveCamera(30, 1, 0.1, 50);
    camera.position.set(0, 0.5, 4.1);
    camera.lookAt(0, 0, 0);
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const context = canvas.getContext('2d');
    if (!context) return [];
    const pixels = new Uint8Array(size * size * 4);
    this.renderer.setClearColor(0x000000, 0);
    const pictures = KINDS.map((_, kind) => {
      const marble = new Marble(kind);
      marble.rotation.set(0.1, -0.45, 0);
      scene.add(marble);
      this.renderer.setRenderTarget(target);
      this.renderer.clear();
      this.renderer.render(scene, camera);
      this.renderer.readRenderTargetPixels(target, 0, 0, size, size, pixels);
      scene.remove(marble);
      marble.material.dispose();
      const image = context.createImageData(size, size);
      for (let y = 0; y < size; y++) {
        for (let x = 0; x < size; x++) {
          const a = ((size - 1 - y) * size + x) * 4;
          const b = (y * size + x) * 4;
          const alpha = pixels[a + 3] / 255;
          for (let c = 0; c < 3; c++) {
            image.data[b + c] = Math.min(1, pixels[a + c] / 255 / Math.max(alpha, 0.01)) ** (1 / 2.2) * 255;
          }
          image.data[b + 3] = pixels[a + 3];
        }
      }
      context.putImageData(image, 0, 0);
      return canvas.toDataURL('image/png');
    });
    this.renderer.setRenderTarget(null);
    target.dispose();
    return pictures;
  }

  start(): void {
    this.last = performance.now();
    const loop = (now: number) => {
      this.raf = requestAnimationFrame(loop);
      const real = (now - this.last) / 1000;
      this.last = now;
      this.govern(real);
      this.tick(Math.min(real, 1 / 20));
    };
    this.raf = requestAnimationFrame(loop);
  }

  stop(): void {
    cancelAnimationFrame(this.raf);
  }

  dispose(): void {
    this.stop();
    this.composer.dispose();
    this.renderer.dispose();
  }

  resize(width: number, height: number): void {
    this.width = Math.max(1, width);
    this.height = Math.max(1, height);
    this.camera.aspect = this.width / this.height;
    this.renderer.setPixelRatio(this.quality);
    this.renderer.setSize(this.width, this.height, false);
    this.composer.setPixelRatio(this.quality);
    this.composer.setSize(this.width, this.height);
    this.lens.uniforms.uAspect.value = this.camera.aspect;
  }

  /** Pointer position from -1 to 1. */
  point(x: number, y: number): void {
    this.pointer.set(x, y);
  }

  /** Spins the marble in the workshop. */
  flick(dx: number, dy: number): void {
    this.spin.x += dx * 0.012;
    this.spin.y += dy * 0.012;
  }

  setMarble(kind: number, weight: number, instantly = false): void {
    if (kind !== this.marble.kind) {
      this.marble.become(kind, instantly);
      this.squash = 1;
      this.spin.x += 9;
    }
    this.size = 0.3 + 0.32 * MathUtils.clamp(weight, 0, 1);
  }

  bump(): void {
    this.squash = 1;
    this.marble.pulse(0.7);
  }

  go(stage: 'home' | 'workshop'): void {
    this.sound?.roll(0);
    this.finish.reset();
    this.hoops.set(null);
    this.marble.crack = 0;
    this.s = START;
    this.speed = 0;
    this.result = null;
    this.setMood(stage === 'home' ? 'day' : 'workshop');
    this.enter(stage, stage === 'home' ? 2.6 : 2.3);
  }

  launch(): void {
    this.result = null;
    this.failed = false;
    this.hurried = false;
    this.s = START;
    this.speed = 0;
    this.slow = 1;
    this.slowLeft = 0;
    this.nextHoop = 0;
    this.sinceStart = 0;
    this.hoops.set(null);
    this.finish.reset();
    this.marble.crack = 0;
    if (this.calm) return;
    this.setMood('golden');
    this.enter('run', 1.5);
    this.sound?.launch();
  }

  /** Delivers the answer of the model. Until then the marble waits at the top of the hill. */
  resolve(result: RunResult): void {
    this.result = result;
    this.hoops.set(result.impacts);
    if (this.calm) this.land();
    else if (this.hurried) this.skip();
  }

  fail(): void {
    this.failed = true;
    if (!this.calm) return;
    this.go('workshop');
    this.events.returned?.();
  }

  skip(): void {
    if (this.stage !== 'run' || this.failed) return;
    if (!this.result) {
      this.hurried = true;
      return;
    }
    this.flash = 1;
    this.land();
  }

  /** Shows an earlier result again, without the ride. */
  revisit(result: RunResult): void {
    this.result = result;
    this.marble.crack = 0;
    this.flash = this.calm ? 0 : 0.8;
    this.land();
  }

  // ------------------------------------------------------------------ one frame

  tick(dt: number): void {
    this.time += dt;
    shared.uTime.value = this.time;
    const moodSpeed = this.stage === 'finish' ? 2.2 : 0.9;
    blendMood(liveMood, MOODS[this.mood] as Mood, 1 - Math.exp(-dt * moodSpeed));
    shared.uNight.value = liveMood.night;

    if (this.stage === 'run') this.run(dt);
    else if (this.stage === 'finish') this.rest(dt);
    else this.hover(dt);
    this.moveOthers(dt);

    this.marble.animate(dt);
    this.balloons.animate(this.time);
    this.hoops.animate(dt, this.time);
    this.finish.animate(dt, this.time);
    this.confetti.animate(dt);

    this.describe(dt);
    this.moveCamera(dt);
    this.sky.position.copy(this.camera.position);
    this.sea.follow(this.camera.position);

    const fast = this.stage === 'run' ? MathUtils.clamp((this.speed * this.slow - 11) / 15, 0, 1) : 0;
    const u = this.lens.uniforms;
    u.uSpeed.value = damp(u.uSpeed.value, this.calm ? 0 : fast, 5, dt);
    this.flash = Math.max(0, this.flash - dt * 1.6);
    u.uFlash.value = this.flash * this.flash;
    u.uTime.value = this.time;
    this.bloom.strength = 0.3 + liveMood.night * 0.45;
    this.renderer.info.reset();
    this.composer.render(dt);
  }

  private hover(dt: number): void {
    this.track.at(START, this.frame);
    this.shownSize = damp(this.shownSize, this.size, 9, dt);
    this.squash *= Math.exp(-dt * 5);
    const wobble = Math.sin(this.time * 26) * this.squash * 0.16;
    const inShop = this.stage === 'workshop' ? 1 : 0;
    const lift = 0.75 + Math.sin(this.time * 1.3) * 0.06;
    this.marble.position.copy(this.frame.position).addScaledVector(this.frame.up, this.shownSize - CHANNEL + lift);
    this.marble.scale.set(
      this.shownSize * (1 - wobble * 0.7), this.shownSize * (1 + wobble), this.shownSize * (1 - wobble * 0.7),
    );
    this.spin.x = damp(this.spin.x, 0.35 * (this.calm ? 0 : 1), 1.6, dt);
    this.spin.y = damp(this.spin.y, 0, 1.6, dt);
    this.rotate(new Vector3(0, 1, 0), this.spin.x * dt * (1 + inShop * 0.2));
    this.rotate(new Vector3(1, 0, 0), this.spin.y * dt);
    this.trail.update(0, 0.4, 1, 0);
  }

  private rotate(axis: Vector3, angle: number): void {
    this.marble.quaternion.premultiply(this.turn.setFromAxisAngle(axis, angle));
  }

  private run(dt: number): void {
    this.sinceStart += dt;
    const crest = this.track.zone('crest');
    const lift = this.track.zone('lift');
    const zone = this.track.zoneAt(this.s);

    // First the marble drops from its hovering place into the channel.
    const drop = bounceOut(MathUtils.clamp(this.sinceStart / 0.75, 0, 1));
    const height = (1 - drop) * 0.75;

    this.slowLeft -= dt;
    const flying = zone === 'air';
    this.slow = damp(this.slow, this.slowLeft > 0 ? 0.26 : flying ? 0.62 : 1, this.slowLeft > 0 ? 14 : 3.2, dt);

    if (this.failed && this.s < crest.to) {
      this.speed = damp(this.speed, -16, 1.6, dt);
      if (this.s <= START) {
        this.failed = false;
        this.go('workshop');
        this.events.returned?.();
        return;
      }
    } else {
      this.track.at(this.s, this.frame);
      const top = this.track.frames[Math.floor(crest.from * 4)].position.y;
      let aim = MathUtils.clamp(Math.sqrt(90 + 34 * Math.max(0, top - this.frame.position.y)), 10, 31);
      if (this.sinceStart < 0.55) aim = 0;
      else if (this.s < lift.from) aim = 16;
      else if (this.s < crest.to) aim = 16;
      if (zone === 'hoops') aim = 20;
      if (flying) aim = 22;
      // Without an answer the marble creeps towards the top and stops just short of it.
      if (!this.result && this.s > lift.from) aim = Math.min(aim, Math.max(0.12, (crest.from + 2 - this.s) * 0.9));
      if (!this.result && this.s > crest.from + 1.8) aim = 0;
      this.speed = damp(this.speed, aim, aim < this.speed ? 2.6 : 1.9, dt);
    }
    const step = this.speed * this.slow * dt;
    this.s = Math.max(START, this.s + step);

    if (zone === 'loop' || zone === 'turn') this.setMood('night');
    while (this.nextHoop < HOOPS && this.s >= this.track.hoopDistance(this.nextHoop)) {
      const index = this.nextHoop++;
      if (this.result && index < this.result.impacts.length) {
        this.hoops.hit(index);
        this.marble.pulse(1.2);
        this.slowLeft = 0.55;
        this.sound?.hoop(index, this.result.impacts[index] > 0);
        this.events.hoop?.(index);
      }
    }
    const helix = this.track.zone('helix').from + 9;
    if (this.s >= helix && this.s - step < helix) this.events.passed?.();
    if (!flying && this.track.zoneAt(this.s) === 'air') {
      this.sound?.fly();
    }
    if (this.s >= this.track.length - 0.05) {
      this.land();
      return;
    }

    this.track.at(this.s, this.frame);
    const air = this.track.zone('air');
    const k = MathUtils.clamp((this.s - air.from) / (air.to - air.from), 0, 1);
    this.shownSize = damp(this.shownSize, this.size, 9, dt);
    const r = this.shownSize;
    this.marble.position.copy(this.frame.position).addScaledVector(this.frame.up, (r - CHANNEL + height) * (1 - k));
    this.marble.position.y += k * (r + 0.12);
    const stretch = MathUtils.clamp(this.speed * this.slow * 0.0035, 0, 0.08) * (flying ? 1 : 0.4);
    this.marble.scale.setScalar(r * (1 + stretch));
    this.rotate(this.frame.right.clone().negate(), (step / r) * 0.5);
    this.trail.update(this.s, r, 5 + this.speed * 0.42, MathUtils.clamp((this.speed - 8) / 14, 0, 1) * (1 - k * 0.5));
    this.sound?.roll(flying ? 0 : MathUtils.clamp((this.speed * this.slow) / 27, 0, 1));
  }

  private land(): void {
    const ending = this.result?.ending ?? 'approved';
    this.sinceLanding = 0;
    this.s = this.track.length;
    this.speed = 0;
    this.shownSize = this.size;
    this.setMood(ending, this.calm ? 1 : 0);
    this.finish.show(ending);
    if (ending === 'approved' && !this.calm) this.confetti.throw();
    this.marble.pulse(1.4);
    this.trail.update(0, 0.4, 1, 0);
    this.enter('finish', 1.9);
    this.sound?.roll(0);
    this.sound?.land(ending);
    this.events.landed?.();
  }

  private rest(dt: number): void {
    this.sinceLanding += dt;
    const t = this.sinceLanding;
    const r = this.shownSize;
    const hop = this.calm ? 0 : Math.abs(Math.sin(t * 5.6)) * Math.exp(-t * 2.4) * 1.5;
    const press = this.calm ? 0 : Math.max(0, Math.cos(t * 11.2)) * Math.exp(-t * 5) * 0.22;
    this.marble.position.copy(this.track.end).add(this.finish.seat);
    this.marble.position.y += r * (1 - press) + hop;
    this.marble.scale.set(r * (1 + press * 0.5), r * (1 - press), r * (1 + press * 0.5));
    if (this.result?.ending === 'critical') this.marble.crack = MathUtils.clamp((t - 1.15) / 0.9, 0, 1);
    this.rotate(new Vector3(0, 1, 0), dt * (this.calm ? 0 : 0.25 + Math.exp(-t * 1.5) * 5));
  }

  private moveOthers(dt: number): void {
    const show = this.stage === 'home' || this.stage === 'workshop' ? 1 : 0;
    this.hidden = damp(this.hidden, show, 5, dt);
    const last = this.track.zone('air');
    const top = this.track.frames[Math.floor(this.track.zone('crest').from * 4)].position.y;
    for (const other of this.others) {
      const { marble } = other;
      marble.visible = this.hidden > 0.02;
      if (!marble.visible) continue;
      this.track.at(other.s, this.frame);
      const fall = Math.sqrt(40 + 16 * Math.max(0, top - this.frame.position.y));
      const step = Math.min(fall, 17) * dt * (this.calm ? 0.25 : 0.8);
      other.s += step;
      if (other.s > last.to - 1) other.s = this.track.zone('dip').from;
      const k = MathUtils.clamp((other.s - last.from) / (last.to - last.from), 0, 1);
      const early = MathUtils.clamp((other.s - this.track.zone('dip').from) / 5, 0, 1);
      const r = Math.max(0.001, other.size * this.hidden * early * (1 - MathUtils.smoothstep(k, 0.55, 0.95)));
      marble.position.copy(this.frame.position).addScaledVector(this.frame.up, (r - CHANNEL) * (1 - k));
      marble.scale.setScalar(r);
      marble.quaternion.premultiply(this.turn.setFromAxisAngle(this.frame.right.clone().negate(), (step / other.size) * 0.6));
    }
  }

  // ------------------------------------------------------------------ camera

  private describe(dt: number): void {
    const wide = this.width / this.height > 1.05;
    const w = this.wanted;
    w.up.set(0, 1, 0);
    if (this.stage === 'home') {
      const a = 0.62 + (this.calm ? 0 : Math.sin(this.time * 0.09) * 0.38);
      const far = wide ? 58 : 96;
      w.target.copy(this.middle).add(new Vector3(0, 9, 0));
      w.position.set(this.middle.x + Math.sin(a) * far, this.middle.y - 9 + Math.sin(this.time * 0.13) * 3, this.middle.z + Math.cos(a) * far);
      w.fov = 42;
      w.shift.set(wide ? 0.17 : 0, wide ? 0.02 : 0.17);
    } else if (this.stage === 'workshop') {
      this.track.at(START, this.frame);
      const { position, forward, right, up } = this.frame;
      w.target.copy(position).addScaledVector(up, 0.42);
      w.position.copy(position).addScaledVector(forward, wide ? -3.5 : -4.6).addScaledVector(right, 0.95).addScaledVector(up, 0.3);
      w.fov = 42;
      w.shift.set(0, wide ? 0.13 : 0.2);
    } else if (this.stage === 'run') {
      this.chase(dt, wide);
    } else {
      const a = 0.9 + this.sinceLanding * (this.calm ? 0 : 0.09);
      const far = wide ? 10.5 : 14;
      w.target.copy(this.track.end).add(new Vector3(0, 1.5, 0));
      w.position.set(this.track.end.x + Math.sin(a) * far, this.track.end.y + 3.4, this.track.end.z + Math.cos(a) * far);
      w.fov = 40;
      w.shift.set(wide ? 0.21 : 0, wide ? 0 : 0.29);
    }
  }

  private chase(dt: number, wide: boolean): void {
    const w = this.wanted;
    const air = this.track.zone('air');
    const zone = this.track.zoneAt(this.s);
    w.shift.set(wide ? 0.13 : 0, wide ? 0 : 0.1);
    if (zone === 'air') {
      // Watch the jump from the side of the landing island.
      const k = (this.s - air.from) / (air.to - air.from);
      const side = this.ahead.right.copy(this.track.frames[Math.floor(air.from * 4)].right);
      w.position.copy(this.track.end).addScaledVector(side, 13).add(new Vector3(0, 5.5 - k * 1.5, 0));
      w.target.copy(this.marble.position).lerp(this.track.end, 0.25 + k * 0.4);
      w.fov = 46;
      if (this.blend >= 1 && k < 0.05) this.startBlend(1.1);
      return;
    }
    const gap = (wide ? 5.4 : 7.4) + this.speed * 0.06;
    this.track.at(this.s - gap, this.behind);
    this.track.at(this.s + 5.5, this.ahead);
    if (this.s < gap) this.behind.position.addScaledVector(this.behind.forward, this.s - gap);
    w.position.copy(this.behind.position).addScaledVector(this.behind.up, 1.75);
    w.target.copy(this.ahead.position).lerp(this.marble.position, 0.55).addScaledVector(this.ahead.up, 0.25);
    w.up.copy(this.behind.up).lerp(this.ahead.up, 0.35).normalize();
    w.fov = 56 + MathUtils.clamp(this.speed * this.slow, 0, 27) * 0.95 - (this.slowLeft > 0 ? 5 : 0);
    void dt;
  }

  private enter(stage: Stage, seconds: number): void {
    this.stage = stage;
    this.startBlend(this.calm ? 0.001 : seconds);
  }

  private startBlend(seconds: number): void {
    this.copyView(this.shown, this.from);
    this.blend = 0;
    this.blendTime = seconds;
  }

  private copyView(a: View, b: View): void {
    b.position.copy(a.position);
    b.target.copy(a.target);
    b.up.copy(a.up);
    b.fov = a.fov;
    b.shift.copy(a.shift);
  }

  private moveCamera(dt: number): void {
    const { shown, wanted, from } = this;
    this.blend = Math.min(1, this.blend + dt / this.blendTime);
    if (this.blend < 1) {
      const k = ease(this.blend);
      shown.position.lerpVectors(from.position, wanted.position, k);
      // Long flights rise in a gentle arc instead of cutting straight through the scenery.
      shown.position.y += Math.sin(Math.PI * k) * Math.min(from.position.distanceTo(wanted.position) * 0.06, 6);
      shown.target.lerpVectors(from.target, wanted.target, k);
      shown.up.lerpVectors(from.up, wanted.up, k).normalize();
      shown.fov = MathUtils.lerp(from.fov, wanted.fov, k);
      shown.shift.lerpVectors(from.shift, wanted.shift, k);
    } else if (this.stage === 'run') {
      const firm = this.track.zoneAt(this.s) === 'loop' ? 13 : 9;
      const a = 1 - Math.exp(-dt * firm);
      shown.position.lerp(wanted.position, a);
      shown.target.lerp(wanted.target, 1 - Math.exp(-dt * 16));
      shown.up.lerp(wanted.up, a).normalize();
      shown.fov = damp(shown.fov, wanted.fov, 4, dt);
      shown.shift.lerp(wanted.shift, a);
    } else this.copyView(wanted, shown);

    const reach = this.stage === 'home' ? 3.2 : this.stage === 'workshop' ? 0.22 : this.stage === 'finish' ? 0.7 : 0;
    this.lean.x = damp(this.lean.x, this.calm ? 0 : this.pointer.x * reach, 3, dt);
    this.lean.y = damp(this.lean.y, this.calm ? 0 : this.pointer.y * reach * 0.6, 3, dt);
    const { camera } = this;
    camera.up.copy(shown.up);
    camera.position.copy(shown.position);
    camera.lookAt(shown.target);
    camera.translateX(this.lean.x);
    camera.translateY(this.lean.y);
    camera.lookAt(shown.target);
    camera.fov = shown.fov;
    camera.setViewOffset(this.width, this.height, -shown.shift.x * this.width, shown.shift.y * this.height, this.width, this.height);
    camera.updateMatrixWorld();
  }

  private setMood(name: MoodName, amount = 0): void {
    this.mood = name;
    if (amount > 0) blendMood(liveMood, MOODS[name] as Mood, amount);
  }

  /** Lowers the resolution if the device cannot keep up. */
  private govern(real: number): void {
    if (real > 1 || document.hidden) return; // the tab was in the background
    // A very slow frame counts for more, so that weak devices do not have to wait long.
    this.slowFrames = real > 1 / 40 ? this.slowFrames + Math.min(8, real * 40) : Math.max(0, this.slowFrames - 0.5);
    if (this.slowFrames > 50 && this.quality > 0.7) {
      this.quality = Math.max(0.7, this.quality * 0.8);
      this.slowFrames = 0;
      this.resize(this.width, this.height);
    }
  }
}
