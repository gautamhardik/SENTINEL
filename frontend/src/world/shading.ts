import { Color, IUniform, ShaderMaterial, ShaderMaterialParameters } from 'three';
import { MOODS, Mood, cloneMood } from './moods';

export const liveMood: Mood = cloneMood(MOODS.day);

// The same uniform objects are handed to every material, so one update reaches all of them.
export const shared: Record<string, IUniform> = {
  uTop: { value: liveMood.top },
  uMid: { value: liveMood.mid },
  uLow: { value: liveMood.low },
  uSun: { value: liveMood.sun },
  uLit: { value: liveMood.lit },
  uShade: { value: liveMood.shade },
  uSunDir: { value: liveMood.sunDir },
  uNight: { value: 0 },
  uTime: { value: 0 },
};

// Hashes avoid sin(), which gives different patterns on different graphics cards.
export const COMMON = /* glsl */ `
uniform vec3 uTop, uMid, uLow, uSun, uLit, uShade, uSunDir;
uniform float uNight, uTime;

float hash(vec3 p) { p = fract(p * .1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
vec3 hash3(vec3 p) {
  p = fract(p * vec3(.1031, .1030, .0973)); p += dot(p, p.yxz + 33.33);
  return fract((p.xxy + p.yxx) * p.zyx);
}
float noise(vec3 p) {
  vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(
    mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
    mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y),
    f.z);
}
float fbm(vec3 p) { return noise(p) * .55 + noise(p * 2.03) * .29 + noise(p * 4.1) * .16; }

vec3 skyColor(vec3 d) {
  vec3 c = mix(uMid, uTop, smoothstep(.0, .5, d.y));
  c = mix(uLow, c, smoothstep(-.1, .16, d.y));
  float s = max(dot(d, uSunDir), 0.);
  return c + uSun * (pow(s, 5.) * .16 + pow(s, 60.) * .3);
}
// Distance fades into the colour of the sky behind the surface.
vec3 air(vec3 c, vec3 world) {
  vec3 v = world - cameraPosition;
  float far = 1. - exp(-pow(length(v) * .0034, 1.8));
  vec3 d = normalize(v); d.y = max(d.y + .05, .03);
  return mix(c, skyColor(normalize(d)), far);
}
// Smooth toy plastic: tinted shadows instead of grey ones, one clear highlight, sky-coloured rim.
vec3 candy(vec3 base, vec3 n, vec3 v, float gloss) {
  float w = dot(n, uSunDir) * .5 + .5;
  vec3 c = base * mix(uShade, uLit * .96, smoothstep(.2, .9, w));
  c *= .9 + .1 * n.y;
  vec3 r = reflect(-v, n);
  c += uSun * smoothstep(.94, .985, dot(r, uSunDir)) * gloss * (1. - uNight * .6);
  float rim = pow(1. - max(dot(n, v), 0.), 3.);
  return mix(c, skyColor(normalize(vec3(r.x, abs(r.y), r.z))), rim * .32 * (.4 + gloss));
}
`;

const SURFACE_VERTEX = /* glsl */ `
varying vec3 vWorld, vNormal, vTint; varying vec2 vUv;
void main() {
  vec4 p = vec4(position, 1.); vec3 n = normal; vTint = vec3(1.);
  #ifdef USE_INSTANCING
    p = instanceMatrix * p; n = mat3(instanceMatrix) * n;
  #endif
  #ifdef USE_INSTANCING_COLOR
    vTint = instanceColor.rgb;
  #endif
  vec4 w = modelMatrix * p;
  vWorld = w.xyz; vNormal = normalize(mat3(modelMatrix) * n); vUv = uv;
  gl_Position = projectionMatrix * viewMatrix * w;
}`;

interface Surface extends ShaderMaterialParameters {
  /** GLSL that may change `vec3 base`, `float gloss` and `vec3 glow` before shading. */
  paint?: string;
  declare?: string;
}

/** A material in the common toy look. */
export function toy(color: string, { paint = '', declare = '', uniforms = {}, ...rest }: Surface = {}): ShaderMaterial {
  return new ShaderMaterial({
    uniforms: { ...shared, uBase: { value: new Color(color) }, ...uniforms },
    vertexShader: SURFACE_VERTEX,
    fragmentShader: /* glsl */ `
      ${COMMON}
      uniform vec3 uBase; varying vec3 vWorld, vNormal, vTint; varying vec2 vUv;
      ${declare}
      void main() {
        vec3 base = uBase * vTint, glow = vec3(0.); float gloss = .55;
        vec3 n = normalize(vNormal) * (gl_FrontFacing ? 1. : -1.), v = normalize(cameraPosition - vWorld);
        ${paint}
        vec3 c = candy(base, n, v, gloss);
        gl_FragColor = vec4(air(c, vWorld) + glow, 1.);
      }`,
    ...rest,
  });
}
