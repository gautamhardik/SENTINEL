import { IcosahedronGeometry, Mesh, ShaderMaterial } from 'three';
import { COMMON, shared } from './shading';

/** Payment methods in the order of the shader's `kind` numbers. */
export const KINDS = ['ACH', 'Cheque', 'Credit Card', 'Wire', 'Cash', 'Bitcoin', 'Reinvestment'] as const;
export type Kind = (typeof KINDS)[number];

const VERTEX = /* glsl */ `
varying vec3 vP, vEye, vWorld;
void main() {
  vP = position;
  vEye = (inverse(modelMatrix) * vec4(cameraPosition, 1.)).xyz;
  vec4 w = modelMatrix * vec4(position, 1.);
  vWorld = w.xyz;
  gl_Position = projectionMatrix * viewMatrix * w;
}`;

// A glass ball. The view ray bends at the surface and is then traced through a small sculpture inside:
// a chain (ACH), a sheet of paper, a card, a copper coil (wire), a roll of notes, a coin, or a seedling.
const FRAGMENT = /* glsl */ `
${COMMON}
uniform float uKind, uNext, uWipe, uCrack, uPulse;
uniform mat4 modelMatrix;
varying vec3 vP, vEye, vWorld;

mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float box(vec3 p, vec3 b, float r) { vec3 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, max(q.y, q.z)), 0.) - r; }
float box2(vec2 p, vec2 b, float r) { vec2 q = abs(p) - b + r; return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - r; }
float disc(vec3 p, float r, float h) { vec2 d = vec2(length(p.xy) - r, abs(p.z) - h); return min(max(d.x, d.y), 0.) + length(max(d, 0.)) - .015; }
float torus(vec3 p, float r, float t) { return length(vec2(length(p.xy) - r, p.z)) - t; }
float bean(vec3 p, vec3 r) { float k = length(p / r); return k * (k - 1.) / length(p / (r * r)); }

float coinSign(vec2 p) {
  p.x += p.y * .12;
  float bowls = min(abs(box2(p - vec2(.02, .1), vec2(.13, .1), .09)), abs(box2(p - vec2(.035, -.1), vec2(.15, .1), .09)));
  float ticks = min(box2(vec2(abs(p.x + .01) - .05, abs(p.y) - .245), vec2(.018, .045), .01), abs(p.x + .1) + step(.2, abs(p.y)));
  return min(bowls, ticks) - .026;
}

// Distance to the sculpture; y of the result numbers the material.
vec2 map(vec3 p, float kind) {
  if (kind < .5) { // chain
    vec3 a = p + vec3(.2, .02, 0.), b = p - vec3(.2, .02, 0.);
    a.x *= .82; b.x *= .82; b.yz *= rot(1.35);
    float d1 = torus(a, .27, .085), d2 = torus(b, .27, .085);
    return d1 < d2 ? vec2(d1 * .82, 1.) : vec2(d2 * .82, 2.);
  }
  if (kind < 1.5) { // cheque
    p.z += .07 * sin(p.x * 5.5 + .6) + .03 * sin(p.y * 6.);
    return vec2(box(p, vec3(.62, .36, .024), .02) * .5, 1.);
  }
  if (kind < 2.5) return vec2(box(p, vec3(.6, .38, .035), .03), 1.); // card
  if (kind < 3.5) { // coil
    float a = atan(p.z, p.x) / 6.28318, pitch = .2, r = .36 - .1 * p.y * p.y;
    float y = p.y - a * pitch; y = mod(y + pitch * .5, pitch) - pitch * .5;
    float d = length(vec2(length(p.xz) - r, y)) - .058;
    d = max(d, abs(p.y) - .52);
    return vec2(min(d, max(length(p.xz) - .035, abs(p.y) - .6)) * .62, 1.);
  }
  if (kind < 4.5) { // roll of notes
    p.xy *= rot(.45);
    vec2 d = vec2(length(p.xz) - .3 - .008 * sin(atan(p.z, p.x) * 3.), abs(p.y) - .47);
    float roll = min(max(d.x, d.y), 0.) + length(max(d, 0.)) - .012;
    vec2 e = vec2(length(p.xz) - .325, abs(p.y) - .085);
    float band = min(max(e.x, e.y), 0.) + length(max(e, 0.)) - .01;
    return band < roll ? vec2(band * .85, 2.) : vec2(roll * .85, 1.);
  }
  if (kind < 5.5) { // coin
    float d = disc(p, .5, .06);
    float rim = max(abs(length(p.xy) - .46) - .035, abs(p.z) - .1);
    float glyph = max(coinSign(p.xy * vec2(sign(p.z + 1e-4), 1.)), abs(p.z) - .095);
    float raised = min(rim, glyph);
    return raised < d ? vec2(raised * .8, 2.) : vec2(d * .8, 1.);
  }
  // seedling on a coin
  float stem = length(vec2(length(p.xz - vec2(.05 * sin(p.y * 4.), 0.)), max(abs(p.y + .12) - .36, 0.))) - .035;
  vec3 l = p - vec3(.22, .24, 0.), m = p - vec3(-.2, .1, 0.);
  l.xy *= rot(-.7); m.xy *= rot(.6);
  float leaves = min(bean(l, vec3(.27, .115, .16)), bean(m, vec3(.23, .1, .14)));
  float ground = disc(p.xzy - vec3(0., 0., -.5), .36, .05);
  float d = min(stem, leaves);
  return d < ground ? vec2(d * .7, 1.) : vec2(ground * .7, 2.);
}

vec3 paint(vec3 p, float m, float kind, out float metal) {
  metal = .3;
  if (kind < .5) return m < 1.5 ? vec3(1., .98, .92) : vec3(.02, .2, .95);
  if (kind < 1.5) {
    vec3 c = vec3(1., .93, .76);
    float line = smoothstep(.018, .006, abs(p.y - .02)) * step(abs(p.x), .42) + smoothstep(.018, .006, abs(p.y + .13)) * step(p.x, -.05) * step(-.5, p.x);
    float sign_ = smoothstep(.03, .01, abs(p.y + .14 - .05 * sin(p.x * 34.))) * step(.12, p.x) * step(p.x, .45);
    float head = step(.2, p.y);
    return mix(mix(c, vec3(.05, .55, .6), head), vec3(.02, .06, .3), clamp(line + sign_, 0., 1.));
  }
  if (kind < 2.5) {
    vec3 c = mix(vec3(1., .16, .1), vec3(1., .42, .05), smoothstep(-.6, .6, p.x + p.y));
    float back = step(p.z, 0.);
    c = mix(c, vec3(.03, .03, .1), back * step(abs(p.y - .18), .075));
    float chip = step(box2(p.xy - vec2(-.33, .05), vec2(.095, .075), .02), 0.) * (1. - back);
    float digits = step(abs(p.y + .13), .022) * step(.25, fract(p.x * 9.)) * step(abs(p.x), .47) * (1. - back);
    metal = mix(.35, 1., chip);
    return mix(mix(c, vec3(1., .78, .3), chip), vec3(1., .95, .85), digits);
  }
  if (kind < 3.5) { metal = 1.; return vec3(.98, .4, .14); }
  if (kind < 4.5) {
    if (m > 1.5) return vec3(1., .86, .3);
    float end = step(.46, abs((p.xy * rot(.45)).y));
    float spiral = smoothstep(.3, .5, abs(fract(length(p.xz) * 13. + atan(p.z, p.x) / 6.283) - .5));
    float ink = .5 + .5 * sin(atan(p.z, p.x) * 16.) * sin(p.y * 40.);
    return mix(mix(vec3(.1, .62, .3), vec3(.42, .86, .5), ink), mix(vec3(.05, .35, .18), vec3(.75, .95, .7), spiral), end);
  }
  if (kind < 5.5) { metal = 1.; return m < 1.5 ? vec3(.98, .56, .04) : vec3(1., .8, .22); }
  if (m > 1.5) { metal = .9; return vec3(1., .74, .16); }
  return mix(vec3(.1, .62, .16), vec3(.6, .95, .2), smoothstep(-.3, .45, p.y));
}

vec3 glassTint(float kind) {
  if (kind < .5) return vec3(.62, .86, 1.);
  if (kind < 1.5) return vec3(.78, .97, .95);
  if (kind < 2.5) return vec3(1., .83, .84);
  if (kind < 3.5) return vec3(1., .9, .78);
  if (kind < 4.5) return vec3(.82, 1., .82);
  if (kind < 5.5) return vec3(1., .94, .7);
  return vec3(.9, 1., .72);
}
vec3 ribbonColor(float kind) {
  if (kind < .5) return vec3(.05, .35, 1.);
  if (kind < 1.5) return vec3(.05, .62, .66);
  if (kind < 2.5) return vec3(1., .12, .32);
  if (kind < 3.5) return vec3(1., .42, .1);
  if (kind < 4.5) return vec3(.08, .7, .32);
  if (kind < 5.5) return vec3(1., .66, .05);
  return vec3(.55, .85, .1);
}

// The surroundings as the glass sees them, with a pale floor and a window-shaped studio light.
vec3 around(vec3 d) {
  vec3 c = skyColor(normalize(vec3(d.x, abs(d.y) * .8 + .02, d.z)));
  c = mix(c, uLow * .92, smoothstep(.05, -.55, d.y));
  vec3 t = normalize(cross(uSunDir, vec3(0., 1., 0.))), b = cross(t, uSunDir);
  vec2 w = vec2(dot(d, t), dot(d, b)) / max(dot(d, uSunDir), .001);
  float pane = step(0., dot(d, uSunDir)) * smoothstep(.36, .32, abs(w.x)) * smoothstep(.36, .32, abs(w.y));
  pane *= smoothstep(.015, .03, abs(w.x)) * smoothstep(.015, .03, abs(w.y));
  return c + vec3(1.) * pane * mix(1.5, .8, uNight);
}

float cracks(vec3 p, float grow) {
  vec3 q = p * 2.6; vec3 c = floor(q), f = fract(q); float a = 9., b = 9.;
  for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) for (int z = -1; z <= 1; z++) {
    vec3 g = vec3(x, y, z), o = hash3(c + g) - f + g; float d = dot(o, o);
    if (d < a) { b = a; a = d; } else if (d < b) b = d;
  }
  float reach = smoothstep(grow * 2.6, grow * 2.6 - .5, length(p - vec3(.3, .75, .55)));
  return smoothstep(.07, .0, sqrt(b) - sqrt(a)) * reach * step(.001, grow);
}

void main() {
  vec3 n = normalize(vP), rd = normalize(vP - vEye);
  float edge = vP.y * .8 + fbm(vP * 3.) * .7 - .35;
  float front = mix(-1.5, 1.5, uWipe);
  float kind = edge < front ? uNext : uKind;
  float seam = smoothstep(.09, 0., abs(edge - front)) * step(.001, uWipe) * step(uWipe, .999);

  vec3 inside = refract(rd, n, 1. / 1.3);
  float exit = -2. * dot(n, inside);
  mat3 toWorld = mat3(modelMatrix);
  vec3 light = normalize(transpose(toWorld) * uSunDir);

  // Colour ribbons that hang in the glass around the sculpture.
  vec4 veil = vec4(0.);
  vec3 ribbon = ribbonColor(kind);
  float t = .04;
  float hit = -1.; vec2 h = vec2(0.);
  for (int i = 0; i < 52; i++) {
    vec3 p = n + inside * t;
    h = map(p * 1.12, kind);
    if (h.x < .003) { hit = t; break; }
    float r = length(p);
    float twist = sin(atan(p.z, p.x) * 2. + p.y * 5. + r * 3. + noise(p * 3.) * 1.6);
    float sheet = smoothstep(.93, 1., twist) * smoothstep(.62, .72, r) * smoothstep(.98, .86, r);
    float go = clamp(h.x * .8, .02, .09);
    veil += (1. - veil.a) * vec4(mix(ribbon, vec3(1.), .25 * twist), 1.) * sheet * go * 7.;
    t += go;
    if (t > exit) break;
  }

  // What is behind the ball, turned upside down by the glass.
  vec3 p2 = n + inside * exit;
  vec3 out_ = refract(inside, -normalize(p2), 1.3);
  if (dot(out_, out_) < .01) out_ = reflect(inside, -normalize(p2));
  vec3 color = around(normalize(toWorld * out_)) * glassTint(kind) * mix(1., .7, exit * .5);

  if (hit > 0.) {
    vec3 p = (n + inside * hit) * 1.12;
    vec2 e = vec2(.004, 0.);
    vec3 g = normalize(vec3(
      map(p + e.xyy, kind).x - map(p - e.xyy, kind).x,
      map(p + e.yxy, kind).x - map(p - e.yxy, kind).x,
      map(p + e.yyx, kind).x - map(p - e.yyx, kind).x));
    float metal; vec3 base = paint(p, h.y, kind, metal);
    float w = dot(g, light) * .5 + .5;
    vec3 solid = base * mix(uShade * .55 + .1, uLit * 1.12, smoothstep(.2, .8, w));
    vec3 bounce = around(normalize(toWorld * reflect(inside, g)));
    solid = mix(solid, bounce * mix(vec3(1.), base * 1.25, metal), metal * .42);
    solid += uSun * pow(max(dot(reflect(inside, g), light), 0.), 26.) * .8;
    color = mix(solid, solid * glassTint(kind), .25);
  }
  color = mix(color, veil.rgb / max(veil.a, .001) * mix(uShade * .6 + .4, uLit, .7), clamp(veil.a, 0., .82) * (hit > 0. ? .55 : 1.));

  // Surface: reflections grow towards the rim.
  float fresnel = .045 + .955 * pow(1. - max(dot(-rd, n), 0.), 4.2);
  vec3 mirror = around(normalize(toWorld * reflect(rd, n)));
  color = mix(color, mirror, clamp(fresnel, 0., .92));
  color += mirror * smoothstep(1.1, 1.8, dot(mirror, vec3(.333))) * .55;

  color += ribbon * seam * 2.4 + ribbon * uPulse * (.25 + pow(1. - max(dot(-rd, n), 0.), 2.) * 1.6);
  float crack = cracks(vP, uCrack);
  color = mix(color, vec3(.05, 0., .02), crack * .5) + vec3(1., .12, .1) * crack * 1.7;
  gl_FragColor = vec4(air(color, vWorld), 1.);
}`;

const ball = new IcosahedronGeometry(1, 24);

export class Marble extends Mesh<IcosahedronGeometry, ShaderMaterial> {
  private wiping = false;
  private queued: number | null = null;

  constructor(kind: number) {
    super(ball, new ShaderMaterial({
      uniforms: {
        ...shared, uKind: { value: kind }, uNext: { value: kind }, uWipe: { value: 0 }, uCrack: { value: 0 },
        uPulse: { value: 0 },
      },
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
    }));
  }

  get kind(): number {
    return this.queued ?? this.material.uniforms.uNext.value;
  }

  /** Changes the content; the new one washes over the ball from below. */
  become(kind: number, instantly = false): void {
    if (instantly) {
      this.material.uniforms.uKind.value = this.material.uniforms.uNext.value = kind;
      this.material.uniforms.uWipe.value = 0;
      this.wiping = false;
      this.queued = null;
    } else if (this.wiping) {
      this.queued = kind;
    } else if (kind !== this.material.uniforms.uNext.value) {
      this.material.uniforms.uNext.value = kind;
      this.wiping = true;
    }
  }

  set crack(value: number) {
    this.material.uniforms.uCrack.value = value;
  }

  pulse(strength = 1): void {
    this.material.uniforms.uPulse.value = strength;
  }

  animate(dt: number): void {
    const u = this.material.uniforms;
    u.uPulse.value *= Math.exp(-dt * 4);
    if (!this.wiping) return;
    u.uWipe.value = Math.min(1, u.uWipe.value + dt * 1.9);
    if (u.uWipe.value < 1) return;
    u.uKind.value = u.uNext.value;
    u.uWipe.value = 0;
    this.wiping = false;
    const next = this.queued;
    this.queued = null;
    if (next !== null) this.become(next);
  }
}
