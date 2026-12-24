import {
  AdditiveBlending, BackSide, BoxGeometry, BufferAttribute, BufferGeometry, Color, ConeGeometry, CylinderGeometry,
  DoubleSide, DynamicDrawUsage, Group, IcosahedronGeometry, InstancedBufferAttribute, InstancedMesh, LatheGeometry, Matrix4, Mesh,
  PlaneGeometry, Quaternion, ShaderMaterial, SphereGeometry, TorusGeometry, Vector2, Vector3,
} from 'three';
import { COMMON, shared, toy } from './shading';
import { CHANNEL, Frame, HOOPS, Track, channelProfile, newFrame, railProfile } from './track';

export const CREAM = '#fff1d6';
export const TANGERINE = '#ff5a1f';
export const LEMON = '#ffc62b';
export const AQUA = '#19c9b0';

// Repeatable randomness, so the world looks the same on every visit.
export function dice(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const easeOutBack = (t: number) => 1 + 2.7 * (t - 1) ** 3 + 1.7 * (t - 1) ** 2;
const clamp01 = (t: number) => Math.min(1, Math.max(0, t));

export function bounceOut(t: number): number {
  if (t < 1 / 2.75) return 7.5625 * t * t;
  if (t < 2 / 2.75) return 7.5625 * (t - 1.5 / 2.75) ** 2 + 0.75;
  if (t < 2.5 / 2.75) return 7.5625 * (t - 2.25 / 2.75) ** 2 + 0.9375;
  return 7.5625 * (t - 2.625 / 2.75) ** 2 + 0.984375;
}

export function makeSky(): Mesh {
  const material = new ShaderMaterial({
    uniforms: shared,
    side: BackSide,
    depthWrite: false,
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() { vDir = position; gl_Position = projectionMatrix * mat4(mat3(viewMatrix)) * vec4(position, 1.); gl_Position.z = gl_Position.w * .99999; }`,
    fragmentShader: /* glsl */ `
      ${COMMON}
      varying vec3 vDir;
      void main() {
        vec3 d = normalize(vDir), c = skyColor(d);
        // High, thin brush-stroke clouds
        vec3 q = vec3(d.xz / (abs(d.y) + .25) * vec2(1.2, 3.2), uTime * .012);
        float veil = smoothstep(.52, .8, fbm(q + fbm(q * 1.7) * 1.4)) * smoothstep(.02, .35, d.y);
        c = mix(c, mix(uLow, vec3(1.), .3) * mix(1., .35, uNight), veil * mix(.34, .2, uNight));
        // Sun by day, moon by night
        float s = dot(d, uSunDir);
        float body = smoothstep(.9966, .9971, s);
        float crater = noise(d * 42.) * .5 + noise(d * 90.) * .25;
        c = mix(c, mix(uSun * 1.35 + .25, vec3(.93, .96, 1.) - crater * .22, uNight), body);
        // Stars that twinkle
        if (uNight > .02) {
          for (float k = 0.; k < 2.; k++) {
            vec3 g = d * (90. + k * 85.), id = floor(g), f = fract(g) - .5;
            float h = hash(id + k * 17.);
            float star = smoothstep(.16, 0., length(f + (hash3(id) - .5) * .6)) * step(.965, h);
            c += star * uNight * (.55 + .45 * cos(uTime * (1. + h * 3.) + h * 90.)) * vec3(.85, .93, 1.) * 1.5 * smoothstep(-.02, .25, d.y) * (1. - body);
          }
        }
        gl_FragColor = vec4(c, 1.);
      }`,
  });
  const sky = new Mesh(new SphereGeometry(10, 48, 32), material);
  sky.frustumCulled = false;
  sky.renderOrder = -10;
  return sky;
}

/** An endless rolling sea of clouds. The mesh follows the camera; the pattern stays in the world. */
export class CloudSea extends Mesh<BufferGeometry, ShaderMaterial> {
  constructor(height: number) {
    const geometry = new PlaneGeometry(1, 1, 170, 170);
    geometry.rotateX(-Math.PI / 2);
    // More detail near the camera than at the horizon
    const p = geometry.getAttribute('position');
    for (let i = 0; i < p.count; i++) {
      const [x, z] = [p.getX(i) * 2, p.getZ(i) * 2];
      p.setX(i, Math.sign(x) * Math.abs(x) ** 1.9 * 620);
      p.setZ(i, Math.sign(z) * Math.abs(z) ** 1.9 * 620);
    }
    super(geometry, new ShaderMaterial({
      uniforms: { ...shared, uAt: { value: new Vector2() }, uHeight: { value: height } },
      vertexShader: /* glsl */ `
        ${COMMON}
        uniform vec2 uAt; uniform float uHeight; varying vec3 vWorld, vNormal; varying float vHeight;
        float swell(vec2 p) {
          vec3 q = vec3(p * .021, uTime * .02);
          float big = noise(q), folds = 1. - abs(noise(q * 2.3 + 7.) * 2. - 1.);
          return big * 15. + folds * folds * 7.5 + (1. - abs(noise(q * 5.6) * 2. - 1.)) * 2.6;
        }
        void main() {
          vec2 xz = position.xz + uAt;
          float h = swell(xz), e = 1.6 + length(position.xz) * .02;
          vNormal = normalize(vec3(h - swell(xz + vec2(e, 0.)), e, h - swell(xz + vec2(0., e))));
          vWorld = vec3(xz.x, uHeight + h, xz.y); vHeight = h / 25.;
          gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.);
        }`,
      fragmentShader: /* glsl */ `
        ${COMMON}
        varying vec3 vWorld, vNormal; varying float vHeight;
        void main() {
          vec3 n = normalize(vNormal), v = normalize(cameraPosition - vWorld);
          vec3 c = mix(mix(uMid, uTop, .35), mix(uLow, uLit, .6), smoothstep(.12, .78, vHeight * .7 + .45 * dot(n, uSunDir)));
          c += uSun * pow(max(dot(-v, uSunDir), 0.), 6.) * .3 * (1. - uNight * .5);
          gl_FragColor = vec4(air(c, vWorld), 1.);
        }`,
    }));
    this.frustumCulled = false;
  }

  follow(camera: Vector3): void {
    (this.material.uniforms.uAt.value as Vector2).set(Math.round(camera.x / 4) * 4, Math.round(camera.z / 4) * 4);
  }
}

// Keeps the first view free: a wedge from the middle of the track towards its camera.
function inFrontOfCamera(at: Vector3, middle: Vector3): boolean {
  const [dx, dz] = [at.x - middle.x, at.z - middle.z];
  const angle = Math.atan2(dx, dz);
  return angle > -0.25 && angle < 1.5 && Math.hypot(dx, dz) > 12 && Math.hypot(dx, dz) < 100 && at.y > 14;
}

/** Fluffy clouds made of overlapping balls. */
export function makePuffs(track: Track): InstancedMesh {
  const random = dice(11);
  const centre = new Vector3(38, 0, -62);
  const clear = track.frames.filter((_, i) => i % 24 === 0);
  const matrices: Matrix4[] = [];
  // The jump is filmed from the side of the island; no cloud may drift into that picture.
  const jump = track.end.clone().lerp(track.at(track.zone('air').from, newFrame()).position, 0.4);
  for (let tries = 0; tries < 400 && matrices.length < 400; tries++) {
    const angle = random() * Math.PI * 2;
    const distance = 18 + random() ** 0.7 * 175;
    const at = new Vector3(centre.x + Math.cos(angle) * distance, 16 + random() * 46, centre.z + Math.sin(angle) * distance);
    const size = 2.6 + random() * 4.6;
    if (inFrontOfCamera(at, centre) || at.distanceTo(jump) < 46) continue;
    if (clear.some((f) => f.position.distanceTo(at) < size * 2.6 + 7)) continue;
    const heading = random() * Math.PI;
    const balls = 5 + Math.floor(random() * 4);
    for (let i = 0; i < balls; i++) {
      const along = (i / (balls - 1) - 0.5) * 2;
      const radius = size * (1 - along * along * 0.62) * (0.62 + random() * 0.4);
      const side = (random() - 0.5) * size * 0.8;
      const x = along * size * 2;
      matrices.push(new Matrix4().compose(
        new Vector3(
          at.x + Math.cos(heading) * x - Math.sin(heading) * side,
          at.y + radius * 0.45,
          at.z + Math.sin(heading) * x + Math.cos(heading) * side,
        ),
        new Quaternion(), new Vector3(radius, radius * 0.82, radius),
      ));
    }
  }
  const material = new ShaderMaterial({
    uniforms: shared,
    vertexShader: /* glsl */ `
      ${COMMON}
      varying vec3 vWorld, vNormal; varying float vLow;
      void main() {
        vec3 c = (instanceMatrix * vec4(0., 0., 0., 1.)).xyz;
        float bump = noise(position * 2.6 + c) * .3;
        vec4 w = instanceMatrix * vec4(position * (.88 + bump), 1.);
        w.x += sin(uTime * .05 + c.y) * 3.;
        vWorld = w.xyz; vNormal = normalize(position + vec3(0., bump, 0.)); vLow = position.y;
        gl_Position = projectionMatrix * viewMatrix * w;
      }`,
    fragmentShader: /* glsl */ `
      ${COMMON}
      varying vec3 vWorld, vNormal; varying float vLow;
      void main() {
        vec3 n = normalize(vNormal), v = normalize(cameraPosition - vWorld);
        float w = smoothstep(-.55, .75, dot(n, uSunDir) * .7 + vLow * .5);
        vec3 c = mix(mix(uMid, uTop, .25), mix(uLow, uLit, .7), w);
        c += uSun * pow(1. - max(dot(n, v), 0.), 3.) * .3 * max(dot(-v, uSunDir) + .3, 0.) * (1. - uNight * .6);
        gl_FragColor = vec4(air(c, vWorld), 1.);
      }`,
  });
  const puffs = new InstancedMesh(new IcosahedronGeometry(1, 5), material, matrices.length);
  matrices.forEach((m, i) => puffs.setMatrixAt(i, m));
  puffs.frustumCulled = false;
  return puffs;
}

export function makeTrack(track: Track): Group {
  const group = new Group();
  const channel = new Mesh(track.extrude(channelProfile()), toy(CREAM, {
    side: DoubleSide,
    paint: /* glsl */ `
      float band = step(.5, fract(vUv.y / 6.));
      base = mix(base, vec3(1., .74, .52), band * .55);
      float dash = step(abs(vUv.x - .245), .012) * step(.45, fract(vUv.y * .8));
      base = mix(base, uBase * .82, dash);
      gloss = .35;`,
  }));
  group.add(channel);
  const rail = toy(TANGERINE, {
    paint: /* glsl */ `
      gloss = 1.;
      float pulse = pow(.5 + .5 * sin(vUv.y * .22 - uTime * 3.), 6.);
      glow = mix(uBase, vec3(1., .75, .3), pulse) * uNight * (.5 + pulse * .9);`,
  });
  for (const side of [1, -1] as const) group.add(new Mesh(track.extrude(railProfile(side)), rail));
  group.add(makeSupports(track));
  return group;
}

function makeSupports(track: Track): InstancedMesh {
  const frame = newFrame();
  const spots: Vector3[] = [];
  const last = track.zone('ramp').to;
  for (let s = 5; s < last; s += 9) {
    track.at(s, frame);
    if (frame.up.y < 0.55) continue;
    const top = frame.position.clone().addScaledVector(frame.up, -CHANNEL - 0.1);
    // A pillar must not go through a lower part of the run.
    const blocked = track.frames.some((f, i) =>
      i % 3 === 0 && Math.abs(i * 0.25 - s) > 6 && f.position.y < top.y
      && Math.hypot(f.position.x - top.x, f.position.z - top.z) < 2.4);
    if (!blocked) spots.push(top);
  }
  const pillars = new InstancedMesh(new CylinderGeometry(0.2, 0.34, 1, 14), toy('#ffb08a', {
    paint: 'base = mix(base, uBase * vec3(1., .82, .8), step(.5, fract(vWorld.y * .25))); gloss = .3;',
  }), spots.length);
  spots.forEach((top, i) => {
    const height = top.y + 6;
    pillars.setMatrixAt(i, new Matrix4().compose(
      new Vector3(top.x, top.y - height / 2, top.z), new Quaternion(), new Vector3(1, height, 1),
    ));
  });
  pillars.frustumCulled = false;
  return pillars;
}

export class Balloons extends Group {
  private readonly homes: Vector3[] = [];

  constructor() {
    super();
    const outline = Array.from({ length: 25 }, (_, i) => {
      const t = i / 24;
      const radius = 3.1 * Math.sin(Math.PI * t ** 0.72) ** 0.82;
      return new Vector2(Math.max(radius, t < 0.5 ? 0.55 : 0.001), t * 7.4);
    });
    const skin = new LatheGeometry(outline, 40);
    const basket = new CylinderGeometry(0.62, 0.48, 0.8, 16);
    const rope = new CylinderGeometry(0.025, 0.025, 1.5, 5);
    const spots: [number, number, number, number, string, string][] = [
      [-16, 47, -34, 1, TANGERINE, CREAM], [66, 52, -30, 1.25, AQUA, '#fff7e8'], [20, 61, -104, 1.5, LEMON, TANGERINE],
      [92, 44, -98, 1.1, '#ff7fa8', CREAM], [-34, 38, -88, 1.35, '#2a5bff', LEMON], [44, 40, -16, 0.8, '#ffffff', TANGERINE],
    ];
    for (const [x, y, z, scale, one, two] of spots) {
      const balloon = new Group();
      const cloth = toy(one, {
        side: DoubleSide,
        uniforms: { uOther: { value: new Color(two) } },
        declare: 'uniform vec3 uOther;',
        paint: `base = mix(base, uOther, step(.5, fract(vUv.x * 8.)));
          base = mix(base, uOther, step(.44, vUv.y) * step(vUv.y, .56) * .0);
          glow = base * uNight * smoothstep(.75, .0, vUv.y) * vec3(1., .62, .3) * .9; gloss = .4;`,
      });
      const envelope = new Mesh(skin, cloth);
      envelope.position.y = 1.6;
      balloon.add(envelope);
      const box = new Mesh(basket, toy('#b5642d', { paint: 'gloss = .1;' }));
      balloon.add(box);
      for (let i = 0; i < 4; i++) {
        const line = new Mesh(rope, toy('#7a3d1c'));
        const a = (i / 4) * Math.PI * 2 + 0.4;
        line.position.set(Math.cos(a) * 0.52, 0.95, Math.sin(a) * 0.52);
        balloon.add(line);
      }
      balloon.scale.setScalar(scale);
      this.homes.push(new Vector3(x, y, z));
      this.add(balloon);
    }
  }

  animate(time: number): void {
    this.children.forEach((balloon, i) => {
      const home = this.homes[i];
      balloon.position.set(
        home.x + Math.sin(time * 0.07 + i * 2) * 4, home.y + Math.sin(time * 0.35 + i * 1.7) * 1.1,
        home.z + Math.cos(time * 0.06 + i) * 4,
      );
      balloon.rotation.set(Math.sin(time * 0.4 + i) * 0.04, time * 0.05 + i, Math.cos(time * 0.33 + i) * 0.05);
    });
  }
}

/** The five reasons. Each hoop points up if the reason raised the risk and down if it lowered it. */
export class Hoops extends Group {
  private readonly rings: { root: Group; ring: ShaderMaterial; arrow: Group; burst: Mesh<TorusGeometry, ShaderMaterial>; hit: number }[] = [];

  constructor(track: Track) {
    super();
    const frame = newFrame();
    const turn = new Matrix4();
    for (let i = 0; i < HOOPS; i++) {
      track.at(track.hoopDistance(i), frame);
      const root = new Group();
      turn.makeBasis(frame.right, frame.up, frame.forward.clone().negate());
      root.quaternion.setFromRotationMatrix(turn);
      root.position.copy(frame.position).addScaledVector(frame.up, 1.2);
      const ring = toy(LEMON, {
        uniforms: { uHit: { value: 0 } },
        declare: 'uniform float uHit;',
        paint: 'gloss = 1.; glow = uBase * (uNight * .55 + uHit * 2.);',
      });
      root.add(new Mesh(new TorusGeometry(3.7, 0.2, 18, 90), ring));
      const arrow = new Group();
      for (const y of [0, 0.85]) {
        const cone = new Mesh(new ConeGeometry(0.62, 0.72, 4), ring);
        cone.position.y = y;
        cone.rotation.y = Math.PI / 4;
        arrow.add(cone);
      }
      arrow.position.y = 5;
      root.add(arrow);
      const burst = new Mesh(new TorusGeometry(3.7, 0.07, 8, 90), new ShaderMaterial({
        uniforms: { uBase: ring.uniforms.uBase, uFade: { value: 0 } },
        transparent: true, depthWrite: false, blending: AdditiveBlending,
        vertexShader: 'void main() { gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
        fragmentShader: 'uniform vec3 uBase; uniform float uFade; void main() { gl_FragColor = vec4(uBase * 2., uFade); }',
      }));
      root.add(burst);
      this.add(root);
      this.rings.push({ root, ring, arrow, burst, hit: -1 });
    }
  }

  /** `impacts`: one number per reason; missing reasons hide their hoop. Null shows neutral hoops. */
  set(impacts: number[] | null): void {
    this.rings.forEach((hoop, i) => {
      const impact = impacts?.[i];
      hoop.root.visible = impacts === null || impact !== undefined;
      (hoop.ring.uniforms.uBase.value as Color).set(impact === undefined ? LEMON : impact > 0 ? '#ff4a2b' : AQUA);
      hoop.arrow.visible = impact !== undefined;
      hoop.arrow.rotation.z = impact !== undefined && impact < 0 ? Math.PI : 0;
      hoop.arrow.position.y = impact !== undefined && impact < 0 ? 5.85 : 5;
      hoop.hit = -1;
    });
  }

  hit(index: number): void {
    this.rings[index].hit = 0;
  }

  animate(dt: number, time: number): void {
    this.rings.forEach((hoop, i) => {
      if (hoop.hit >= 0) hoop.hit += dt;
      const h = hoop.hit < 0 ? 0 : Math.exp(-hoop.hit * 2.4);
      hoop.ring.uniforms.uHit.value = h;
      hoop.root.scale.setScalar(1 + h * 0.12 + Math.sin(time * 2 + i) * 0.008);
      const spread = hoop.hit < 0 ? 0 : hoop.hit;
      hoop.burst.visible = hoop.hit >= 0 && spread < 1.2;
      hoop.burst.scale.setScalar(1 + spread * 1.5);
      hoop.burst.material.uniforms.uFade.value = clamp01(1 - spread / 1.2) * 0.9;
    });
  }
}

export type Ending = 'approved' | 'monitored' | 'flagged' | 'critical';

/** The landing island. Its props tell the decision: a flag, a watching drone, or a cage. */
export class Finish extends Group {
  readonly seat = new Vector3(0, 0.12, 0);
  private readonly cage = new Group();
  private readonly metal = toy(LEMON, { paint: 'gloss = 1.2;' });
  private readonly flag = new Group();
  private readonly drone = new Group();
  private readonly beam: Mesh<CylinderGeometry, ShaderMaterial>;
  private ending: Ending | null = null;
  private age = 0;

  constructor(at: Vector3) {
    super();
    this.position.copy(at);
    const slab = new Mesh(new LatheGeometry([
      [0, 0.1], [1.05, 0.1], [1.25, 0.34], [1.5, 0.34], [1.6, 0.12], [5.1, 0.12], [5.5, -0.1], [5.6, -0.5], [5.2, -0.95],
      [3.4, -1.7], [1.2, -4.4], [0, -5.4],
    ].map(([x, y]) => new Vector2(x, y)), 72), toy(CREAM, {
      side: DoubleSide,
      paint: /* glsl */ `
        float r = length(vWorld.xz - vec2(${at.x.toFixed(3)}, ${at.z.toFixed(3)}));
        float ring = step(.5, fract(r * .62 + .2));
        if (n.y > .5) base = mix(base, vec3(1., .72, .5), ring * .6 * step(1.7, r));
        if (r < 1.62 && n.y > -.2) base = vec3(1., .35, .12);
        if (n.y < .2 && r > 1.7) base = mix(vec3(1., .5, .25), vec3(.75, .3, .35), smoothstep(5.6, 1., r));
        gloss = .35;`,
    }));
    this.add(slab);
    this.add(this.buildCage(), this.buildFlag(), this.buildDrone());
    this.beam = new Mesh(new CylinderGeometry(1.5, 1.5, 60, 40, 1, true), new ShaderMaterial({
      uniforms: { uColor: { value: new Color() }, uFade: { value: 0 }, uTime: shared.uTime },
      transparent: true, depthWrite: false, side: DoubleSide, blending: AdditiveBlending,
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
      fragmentShader: 'uniform vec3 uColor; uniform float uFade, uTime; varying vec2 vUv; void main() { float s = .55 + .45 * sin(vUv.x * 38. + uTime * 1.5); gl_FragColor = vec4(uColor * s, uFade * pow(1. - vUv.y, 7.) * .3); }',
    }));
    this.beam.position.y = 30;
    this.add(this.beam);
    this.reset();
  }

  private buildCage(): Group {
    const metal = this.metal;
    const bar = new CylinderGeometry(0.06, 0.06, 3.1, 10);
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * Math.PI * 2;
      const mesh = new Mesh(bar, metal);
      mesh.position.set(Math.cos(a) * 1.55, 1.55, Math.sin(a) * 1.55);
      this.cage.add(mesh);
      const rib = new Mesh(new TorusGeometry(1.55, 0.06, 8, 20, Math.PI / 2), metal);
      rib.position.y = 3.1;
      rib.rotation.y = a;
      this.cage.add(rib);
    }
    for (const y of [0.08, 1.6, 3.1]) {
      const ring = new Mesh(new TorusGeometry(1.55, 0.12, 12, 60), metal);
      ring.rotation.x = Math.PI / 2;
      ring.position.y = y;
      this.cage.add(ring);
    }
    const knob = new Mesh(new SphereGeometry(0.28, 24, 16), metal);
    knob.position.y = 4.75;
    this.cage.add(knob);
    return this.cage;
  }

  private buildFlag(): Group {
    const pole = new Mesh(new CylinderGeometry(0.07, 0.07, 5.4, 12), toy('#ffffff', { paint: 'gloss = 1.;' }));
    pole.position.y = 2.7;
    const cloth = toy(AQUA, {
      side: DoubleSide,
      paint: `vec2 q = vUv * vec2(6., 4.); base = mix(base, vec3(1.), step(.5, fract((floor(q.x) + floor(q.y)) * .5))); gloss = .2;`,
    });
    cloth.vertexShader = /* glsl */ `
      uniform float uTime; varying vec3 vWorld, vNormal, vTint; varying vec2 vUv;
      void main() {
        vec3 p = position; float k = uv.x;
        p.z += sin(uv.x * 7. - uTime * 6.) * .22 * k; p.y += sin(uv.x * 4. - uTime * 4.) * .08 * k;
        vec4 w = modelMatrix * vec4(p, 1.); vWorld = w.xyz; vUv = uv; vTint = vec3(1.);
        vNormal = normalize(mat3(modelMatrix) * vec3(-cos(uv.x * 7. - uTime * 6.) * .8 * k, 0., 1.));
        gl_Position = projectionMatrix * viewMatrix * w;
      }`;
    const banner = new Mesh(new PlaneGeometry(2.3, 1.4, 24, 4), cloth);
    banner.position.set(1.2, 4.55, 0);
    this.flag.add(pole, banner);
    this.flag.position.set(-2.9, 0.1, -1.6);
    return this.flag;
  }

  private buildDrone(): Group {
    const shell = toy(LEMON, { paint: 'gloss = 1.1; glow = uBase * uNight * .3;' });
    const body = new Mesh(new SphereGeometry(0.62, 40, 28), shell);
    const white = new Mesh(new SphereGeometry(0.4, 32, 20), toy('#ffffff', { paint: 'gloss = 1.2;' }));
    white.position.z = 0.36;
    const pupil = new Mesh(new SphereGeometry(0.2, 24, 16), toy('#0a1a4a', { paint: 'gloss = 2.;' }));
    pupil.position.z = 0.64;
    const wing = toy(TANGERINE, { side: DoubleSide });
    for (const side of [-1, 1]) {
      const arm = new Mesh(new CylinderGeometry(0.05, 0.05, 0.7, 8), wing);
      arm.position.set(side * 0.72, 0.4, 0);
      arm.rotation.z = side * -0.9;
      const rotor = new Mesh(new BoxGeometry(1.15, 0.03, 0.14), wing);
      rotor.name = 'rotor';
      rotor.position.set(side * 1.02, 0.66, 0);
      this.drone.add(arm, rotor);
    }
    this.drone.add(body, white, pupil);
    return this.drone;
  }

  reset(): void {
    this.ending = null;
    this.cage.visible = this.flag.visible = this.drone.visible = this.beam.visible = false;
  }

  show(ending: Ending): void {
    this.reset();
    this.ending = ending;
    this.age = 0;
    this.cage.visible = ending === 'flagged' || ending === 'critical';
    this.flag.visible = ending === 'approved';
    this.drone.visible = ending === 'monitored';
    (this.metal.uniforms.uBase.value as Color).set(ending === 'critical' ? '#1c0714' : LEMON);
    this.beam.visible = true;
    (this.beam.material.uniforms.uColor.value as Color).set(
      { approved: '#fff3a0', monitored: '#ffd76a', flagged: '#ff5a3c', critical: '#ff1f45' }[ending],
    );
  }

  animate(dt: number, time: number): void {
    if (!this.ending) return;
    this.age += dt;
    this.beam.material.uniforms.uFade.value = clamp01(this.age * 1.5) * (0.25 + 0.75 * Math.exp(-this.age * 1.4));
    if (this.cage.visible) this.cage.position.y = 0.12 + (1 - bounceOut(clamp01((this.age - 0.35) / 0.95))) * 16;
    if (this.flag.visible) this.flag.scale.setScalar(Math.max(0.001, easeOutBack(clamp01((this.age - 0.2) / 0.7))));
    if (this.drone.visible) {
      const a = time * 0.8;
      const arrive = 1 - (1 - clamp01((this.age - 0.2) / 1.3)) ** 3;
      this.drone.position.set(Math.cos(a) * 2.9, 2 + Math.sin(time * 2.1) * 0.25 + (1 - arrive) * 14, Math.sin(a) * 2.9);
      this.drone.lookAt(this.position.x, this.position.y + 0.7, this.position.z);
      this.drone.children.forEach((c) => {
        if (c.name === 'rotor') c.rotation.y = time * 38;
      });
    }
  }
}

/** Paper confetti, moved entirely on the graphics card. */
export class Confetti extends InstancedMesh<PlaneGeometry, ShaderMaterial> {
  private age = 99;

  constructor(at: Vector3) {
    const count = 520;
    const random = dice(5);
    const geometry = new PlaneGeometry(0.17, 0.27);
    const seed = new Float32Array(count * 4);
    for (let i = 0; i < seed.length; i++) seed[i] = random();
    super(geometry, new ShaderMaterial({
      uniforms: { ...shared, uAge: { value: 99 }, uAt: { value: at } },
      side: DoubleSide,
      vertexShader: /* glsl */ `
        attribute vec4 seed; uniform float uAge; uniform vec3 uAt; varying vec3 vColor; varying float vFacing;
        mat3 turn(vec3 a, float t) { float c = cos(t), s = sin(t); a = normalize(a); return mat3(
          c + a.x*a.x*(1.-c), a.y*a.x*(1.-c) + a.z*s, a.z*a.x*(1.-c) - a.y*s,
          a.x*a.y*(1.-c) - a.z*s, c + a.y*a.y*(1.-c), a.z*a.y*(1.-c) + a.x*s,
          a.x*a.z*(1.-c) + a.y*s, a.y*a.z*(1.-c) - a.x*s, c + a.z*a.z*(1.-c)); }
        void main() {
          float t = max(uAge - seed.w * .25, 0.), a = seed.x * 6.2832, up = 7. + seed.y * 11., out_ = 1.5 + seed.z * 6.5;
          float drag = (1. - exp(-t * 1.6)) / 1.6;
          vec3 p = uAt + vec3(cos(a) * out_ * drag, .4 + up * drag - 1.25 * t * t * (1. / (1. + t * .35)), sin(a) * out_ * drag);
          p.x += sin(t * 3. + seed.y * 20.) * .3; p.z += cos(t * 2.6 + seed.x * 20.) * .3;
          mat3 r = turn(seed.xyz - .5, t * (4. + seed.w * 7.) + seed.x * 9.);
          vFacing = abs((r * vec3(0., 0., 1.)).y);
          float size = step(.001, t) * smoothstep(6.5, 4.5, t);
          vec3 c = seed.w < .25 ? vec3(1., .27, .06) : seed.w < .5 ? vec3(1., .6, .03) : seed.w < .75 ? vec3(.02, .6, .45) : vec3(1., .95, .85);
          vColor = c;
          gl_Position = projectionMatrix * viewMatrix * vec4(p + r * position * size, 1.);
        }`,
      fragmentShader: 'varying vec3 vColor; varying float vFacing; void main() { gl_FragColor = vec4(vColor * (.65 + vFacing * .5), 1.); }',
    }), count);
    this.geometry.setAttribute('seed', new InstancedBufferAttribute(seed, 4));
    this.frustumCulled = false;
    this.visible = false;
  }

  throw(): void {
    this.age = 0;
    this.visible = true;
  }

  animate(dt: number): void {
    if (!this.visible) return;
    this.age += dt;
    this.material.uniforms.uAge.value = this.age;
    if (this.age > 7) this.visible = false;
  }
}

/** The glowing ribbon behind the marble. */
export class Trail extends Mesh<BufferGeometry, ShaderMaterial> {
  private static readonly PARTS = 48;
  private readonly frame: Frame = newFrame();

  constructor(private readonly track: Track) {
    const parts = Trail.PARTS;
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(parts * 6), 3).setUsage(DynamicDrawUsage));
    const along = new Float32Array(parts * 4);
    const index: number[] = [];
    for (let i = 0; i < parts; i++) {
      along.set([i / (parts - 1), 0, i / (parts - 1), 1], i * 4);
      if (i > 0) index.push(i * 2 - 2, i * 2 - 1, i * 2, i * 2, i * 2 - 1, i * 2 + 1);
    }
    geometry.setAttribute('uv', new BufferAttribute(along, 2));
    geometry.setIndex(index);
    super(geometry, new ShaderMaterial({
      uniforms: { uColor: { value: new Color(LEMON) }, uFade: { value: 0 }, uNight: shared.uNight },
      transparent: true, depthWrite: false, side: DoubleSide, blending: AdditiveBlending,
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * viewMatrix * vec4(position, 1.); }',
      fragmentShader: 'uniform vec3 uColor; uniform float uFade, uNight; varying vec2 vUv; void main() { float e = 1. - abs(vUv.y * 2. - 1.); gl_FragColor = vec4(uColor * (1. + uNight * 1.4), pow(1. - vUv.x, 1.8) * e * uFade); }',
    }));
    this.frustumCulled = false;
  }

  update(s: number, radius: number, length: number, fade: number): void {
    this.visible = fade > 0.01;
    this.material.uniforms.uFade.value = fade;
    if (!this.visible) return;
    const positions = this.geometry.getAttribute('position') as BufferAttribute;
    const p = new Vector3();
    for (let i = 0; i < Trail.PARTS; i++) {
      const t = i / (Trail.PARTS - 1);
      this.track.at(s - t * length, this.frame);
      const width = radius * 0.8 * (1 - t);
      for (const side of [-1, 1]) {
        p.copy(this.frame.position).addScaledVector(this.frame.up, radius - CHANNEL).addScaledVector(this.frame.right, side * width);
        positions.setXYZ(i * 2 + (side + 1) / 2, p.x, p.y, p.z);
      }
    }
    positions.needsUpdate = true;
  }
}
