import { BufferAttribute, BufferGeometry, Vector3 } from 'three';

// The run is drawn with a "turtle": it walks forward while pitch and heading change smoothly. This gives exact
// up-vectors everywhere, including upside down in the loop, where curve libraries tend to twist.

export const CHANNEL = 1; // inner radius of the half pipe
export const HOOPS = 5;
const STEP = 0.25;
const REACH = 1.32; // the half pipe covers this angle to each side of its bottom

interface Piece {
  name: string;
  length: number;
  pitch?: number; // pitch at the end of the piece
  yaw?: number; // total change of heading, left is positive
  bank?: number; // strongest sideways lean
  loop?: boolean;
  shift?: number; // sideways offset gained, so that a loop does not hit itself
}

const PIECES: Piece[] = [
  { name: 'deck', length: 10 },
  { name: 'dip', length: 9, pitch: -0.55 },
  { name: 'dip', length: 9, pitch: 0.6 },
  { name: 'lift', length: 17 },
  { name: 'crest', length: 9, pitch: 0 },
  { name: 'drop', length: 13, pitch: -1.05 },
  { name: 'drop', length: 9 },
  { name: 'drop', length: 15, pitch: 0 },
  { name: 'loop', length: 38, loop: true, shift: 3.4 },
  { name: 'turn', length: 5 },
  { name: 'turn', length: 30, yaw: -1.95, bank: 0.75, pitch: -0.06 },
  ...Array.from({ length: HOOPS * 2 }, (_, i) => ({ name: 'hoops', length: 6.5, pitch: i % 2 ? -0.26 : 0.2 })),
  { name: 'helix', length: 62, yaw: Math.PI * 2.5, bank: 0.7, pitch: -0.17 },
  { name: 'ramp', length: 12, pitch: 0.5 },
  { name: 'air', length: 34, pitch: -1.2 }, // no track here: the marble flies
];

export interface Frame {
  position: Vector3;
  forward: Vector3;
  up: Vector3;
  right: Vector3;
}

export interface Zone {
  name: string;
  from: number;
  to: number;
}

export const newFrame = (): Frame => ({
  position: new Vector3(), forward: new Vector3(), up: new Vector3(), right: new Vector3(),
});

const smooth = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
const wave = (t: number) => Math.sin(2 * Math.PI * t) / (2 * Math.PI);

export class Track {
  readonly frames: Frame[] = [];
  readonly zones: Zone[] = [];
  readonly length: number;
  readonly end: Vector3;

  constructor(start = new Vector3(0, 46, 0)) {
    const position = start.clone();
    let pitch = 0;
    let heading = 0;
    for (const piece of PIECES) {
      const from = this.frames.length * STEP;
      const steps = Math.round(piece.length / STEP);
      const pitch0 = pitch;
      const heading0 = heading;
      const yaw = piece.yaw ?? 0;
      const rise = piece.loop ? Math.PI * 2 : (piece.pitch ?? pitch0) - pitch0;
      const sideways = new Vector3(Math.cos(heading0), 0, -Math.sin(heading0));
      for (let i = 0; i < steps; i++) {
        const t = i / steps;
        pitch = pitch0 + rise * (piece.loop ? t - wave(t) * 0.45 : smooth(t));
        heading = heading0 + yaw * (t - wave(t) * 0.6);
        const lean = (piece.bank ?? 0) * Math.sign(yaw) * Math.min(1, Math.sin(Math.PI * t) * 1.6);
        const frame = makeFrame(position, pitch, heading, lean);
        this.frames.push(frame);
        position.addScaledVector(frame.forward, STEP);
        if (piece.shift) {
          position.addScaledVector(sideways, (piece.shift * (1 - Math.cos(2 * Math.PI * t))) / steps);
        }
      }
      pitch = piece.loop ? pitch0 : pitch0 + rise;
      heading = heading0 + yaw;
      const last = this.zones[this.zones.length - 1];
      const to = this.frames.length * STEP;
      if (last?.name === piece.name) last.to = to;
      else this.zones.push({ name: piece.name, from, to });
    }
    this.frames.push(makeFrame(position, pitch, heading, 0));
    this.length = (this.frames.length - 1) * STEP;
    this.end = position.clone();
  }

  zone(name: string): Zone {
    const zone = this.zones.find((z) => z.name === name);
    if (!zone) throw new Error(`Unknown part of the track: ${name}`);
    return zone;
  }

  zoneAt(s: number): string {
    return (this.zones.find((z) => s < z.to) ?? this.zones[this.zones.length - 1]).name;
  }

  hoopDistance(index: number): number {
    const { from, to } = this.zone('hoops');
    return from + ((index + 0.62) * (to - from)) / HOOPS;
  }

  /** Writes the frame at distance `s` into `out`. */
  at(s: number, out: Frame): Frame {
    const x = Math.min(Math.max(s / STEP, 0), this.frames.length - 1.001);
    const a = this.frames[Math.floor(x)];
    const b = this.frames[Math.floor(x) + 1];
    const t = x - Math.floor(x);
    out.position.lerpVectors(a.position, b.position, t);
    out.forward.lerpVectors(a.forward, b.forward, t).normalize();
    out.up.lerpVectors(a.up, b.up, t).normalize();
    out.right.crossVectors(out.forward, out.up).normalize();
    return out;
  }

  /** Extrudes a closed profile (x sideways, y up) along the part of the track that exists. */
  extrude(profile: [number, number][], every = 2): BufferGeometry {
    const solid = Math.floor(this.zone('air').from / STEP);
    const rows: number[] = [];
    for (let i = 0; i < solid - 1; i += every) rows.push(i);
    rows.push(solid - 1);
    const n = profile.length;
    const positions = new Float32Array(rows.length * n * 3);
    const uvs = new Float32Array(rows.length * n * 2);
    const index: number[] = [];
    const p = new Vector3();
    rows.forEach((step, r) => {
      const frame = this.frames[step];
      profile.forEach(([x, y], k) => {
        p.copy(frame.position).addScaledVector(frame.right, x).addScaledVector(frame.up, y);
        p.toArray(positions, (r * n + k) * 3);
        uvs[(r * n + k) * 2] = k / n;
        uvs[(r * n + k) * 2 + 1] = step * STEP;
        if (r > 0) {
          const next = (k + 1) % n;
          const [a, b, c, d] = [(r - 1) * n + k, (r - 1) * n + next, r * n + k, r * n + next];
          index.push(a, c, b, b, c, d);
        }
      });
    });
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(positions, 3));
    geometry.setAttribute('uv', new BufferAttribute(uvs, 2));
    geometry.setIndex(index);
    geometry.computeVertexNormals();
    return geometry;
  }
}

function makeFrame(position: Vector3, pitch: number, heading: number, lean: number): Frame {
  const forward = new Vector3(
    -Math.sin(heading) * Math.cos(pitch), Math.sin(pitch), -Math.cos(heading) * Math.cos(pitch),
  );
  const flat = new Vector3(Math.cos(heading), 0, -Math.sin(heading));
  const up = new Vector3().crossVectors(flat, forward).multiplyScalar(Math.cos(lean));
  up.addScaledVector(flat, -Math.sin(lean)).normalize();
  return { position: position.clone(), forward, up, right: new Vector3().crossVectors(forward, up).normalize() };
}

/** Half pipe with a wall thickness, open at the top. */
export function channelProfile(): [number, number][] {
  const n = 14;
  const arc = (radius: number, i: number): [number, number] => {
    const a = -REACH + (2 * REACH * i) / n;
    return [Math.sin(a) * radius, -Math.cos(a) * radius];
  };
  return [
    ...Array.from({ length: n + 1 }, (_, i) => arc(CHANNEL, i)),
    ...Array.from({ length: n + 1 }, (_, i) => arc(CHANNEL + 0.14, n - i)),
  ];
}

export function railProfile(side: 1 | -1, radius = 0.13): [number, number][] {
  const cx = Math.sin(REACH) * (CHANNEL + 0.07) * side;
  const cy = -Math.cos(REACH) * (CHANNEL + 0.07);
  return Array.from({ length: 8 }, (_, i): [number, number] => {
    const t = (i / 8) * Math.PI * 2;
    return [cx + Math.cos(t) * radius, cy + Math.sin(t) * radius];
  });
}
