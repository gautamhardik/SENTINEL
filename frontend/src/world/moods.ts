import { Color, Vector3 } from 'three';

// One mood describes the whole atmosphere. Every shader reads the same live values, so sky, clouds, track and glass
// always change together.
export interface Mood {
  top: Color;
  mid: Color;
  low: Color;
  sun: Color;
  lit: Color; // multiplies surfaces facing the sun
  shade: Color; // multiplies surfaces facing away
  sunDir: Vector3;
  night: number; // 0 day, 1 stars and glowing rails
}

const mood = (
  top: string, mid: string, low: string, sun: string, lit: string, shade: string,
  sunDir: [number, number, number], night = 0,
): Mood => ({
  top: new Color(top), mid: new Color(mid), low: new Color(low), sun: new Color(sun), lit: new Color(lit),
  shade: new Color(shade), sunDir: new Vector3(...sunDir).normalize(), night,
});

export const MOODS = {
  day: mood('#0f62e6', '#4fb0ff', '#fff0cf', '#ffe9a8', '#ffffff', '#86a8ee', [0.55, 0.5, -0.45]),
  workshop: mood('#0d57dc', '#3fa6ff', '#ffc48a', '#ffcf7a', '#ffe9d0', '#6a83de', [0.72, 0.42, -0.35]),
  golden: mood('#3b57c9', '#ff9a76', '#ffd873', '#ffb84a', '#ffe7c4', '#a071b4', [0.35, 0.16, -0.85]),
  night: mood('#030a2c', '#0d3a8f', '#1fa3bd', '#7fe3ff', '#7f9be8', '#1d2c74', [-0.4, 0.45, -0.6], 1),
  approved: mood('#0784b8', '#3fd6b4', '#fff19a', '#ffe98a', '#fff8e4', '#4fa3b0', [0.75, 0.5, 0.35]),
  monitored: mood('#c2480f', '#ff9a24', '#ffe08a', '#ffd76a', '#ffeccb', '#b9683f', [0.75, 0.42, 0.3]),
  flagged: mood('#2b0718', '#b5152f', '#ff6f3c', '#ff7a4a', '#ffc3ae', '#6a1636', [0.6, 0.3, 0.5], 0.25),
  critical: mood('#0a0207', '#4d0216', '#df1238', '#ff2a4a', '#ff9d9d', '#3c0a20', [0.5, 0.25, 0.6], 0.55),
} as const;

export type MoodName = keyof typeof MOODS;

export const cloneMood = (m: Mood): Mood => ({
  top: m.top.clone(), mid: m.mid.clone(), low: m.low.clone(), sun: m.sun.clone(), lit: m.lit.clone(),
  shade: m.shade.clone(), sunDir: m.sunDir.clone(), night: m.night,
});

/** Moves `live` towards `target`; `amount` is 0 to 1. */
export function blendMood(live: Mood, target: Mood, amount: number): void {
  for (const key of ['top', 'mid', 'low', 'sun', 'lit', 'shade'] as const) live[key].lerp(target[key], amount);
  live.sunDir.lerp(target.sunDir, amount).normalize();
  live.night += (target.night - live.night) * amount;
}
