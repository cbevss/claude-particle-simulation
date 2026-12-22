// Stateless GPU particle layers for three.js: position is a function of (seed attributes, time),
// evaluated in the vertex shader. Any frame can be drawn directly and nothing is uploaded per frame.
// Pass the three namespace in: createMotes(THREE, {...}).

import { mulberry32 } from './particle_core.mjs';

const COMMON = /* glsl */`
  uniform float uTime, uPixelHeight, uFocus, uAperture, uMaxPoint;
  varying float vAlpha;
  varying float vSoft;
  // Point diameter in pixels with thin-lens blur, never under 1.5 px; alpha keeps the energy.
  void sizePoint(vec3 local, float worldSize, float alpha) {
    vec4 mv = modelViewMatrix * vec4(local, 1.0);
    gl_Position = projectionMatrix * mv;
    float depth = -mv.z;
    float focal = 0.5 * uPixelHeight * projectionMatrix[1][1];
    float sharp = worldSize * focal / depth;
    float blur = uAperture * focal * abs(1.0 / uFocus - 1.0 / depth);
    float px = clamp(max(sharp, blur), 1.5, uMaxPoint);
    gl_PointSize = px;
    vAlpha = alpha * min(1.0, (sharp * sharp) / (px * px));
    vSoft = clamp(blur / px, 0.15, 1.0);
  }`;

const FRAGMENT = /* glsl */`
  uniform vec3 uColour;
  varying float vAlpha;
  varying float vSoft;
  void main() {
    float r = length(gl_PointCoord - 0.5) * 2.0;
    float disc = 1.0 - smoothstep(1.0 - vSoft, 1.0, r);
    if (disc * vAlpha < 0.002) discard;
    gl_FragColor = vec4(uColour * disc * vAlpha, 1.0);
    #include <colorspace_fragment>
  }`;

function layer(THREE, count, attributes, vertexShader, uniforms, colour) {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(count * 3), 3));
  for (const [name, [array, size]] of Object.entries(attributes)) {
    geometry.setAttribute(name, new THREE.BufferAttribute(array, size));
  }
  const material = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 }, uPixelHeight: { value: 360 }, uFocus: { value: 4 }, uAperture: { value: 0 },
      uMaxPoint: { value: 64 }, uColour: { value: new THREE.Color(colour) }, ...uniforms,
    },
    vertexShader, fragmentShader: FRAGMENT,
    blending: THREE.AdditiveBlending, depthWrite: false, transparent: true,
  });
  const points = new THREE.Points(geometry, material);
  points.frustumCulled = false; // positions exist only in the shader, so bounds would be wrong
  return points;
}

// Slow motes that wrap inside a box: drift plus two sine wobbles, all closed form.
export function createMotes(THREE, {
  count = 1500, seed = 2, box = [5, 3, 3], centre = [0, 1.3, 0], drift = [0.03, 0.01, 0],
  wobble = 0.05, size = [0.004, 0.014], colour = 0xffe3b0, intensity = 0.8,
} = {}) {
  const rand = mulberry32(seed);
  const start = new Float32Array(count * 3);
  const info = new Float32Array(count * 4);
  for (let i = 0; i < count; i++) {
    for (let a = 0; a < 3; a++) start[i * 3 + a] = rand();
    info.set([rand() * 6.2832, 0.15 + rand() * 0.5, size[0] + (size[1] - size[0]) * rand() ** 2, rand()], i * 4);
  }
  const vertex = /* glsl */`${COMMON}
    attribute vec3 aStart; attribute vec4 aInfo;
    uniform vec3 uBox, uCentre, uDrift; uniform float uWobble, uIntensity;
    void main() {
      vec3 u = fract(aStart + uDrift * uTime / uBox);
      vec3 p = uCentre + (u - 0.5) * uBox;
      float a = aInfo.x + uTime * aInfo.y * 6.2832 * 0.3;
      p += uWobble * vec3(sin(a), sin(a * 0.73 + 1.7), cos(a * 1.31));
      // fade near the wrap faces so a mote never pops from one side to the other
      vec3 edge = smoothstep(0.0, 0.08, u) * smoothstep(0.0, 0.08, 1.0 - u);
      vec3 q = p;
      sizePoint(q, aInfo.z, uIntensity * (0.4 + 0.6 * aInfo.w) * edge.x * edge.y * edge.z);
    }`;
  return layer(THREE, count, { aStart: [start, 3], aInfo: [info, 4] }, vertex, {
    uBox: { value: new THREE.Vector3(...box) }, uCentre: { value: new THREE.Vector3(...centre) },
    uDrift: { value: new THREE.Vector3(...drift) }, uWobble: { value: wobble },
    uIntensity: { value: intensity },
  }, colour);
}

// Glitter burst with the exact solution of linear drag plus gravity:
//   x(t) = x0 + vt t + (v0 - vt) tau (1 - exp(-t / tau)),   vt = g tau
export function createBurst(THREE, {
  count = 700, seed = 9, time = 0.2, position = [0, 1.5, 0], speed = [1, 4], tau = [0.12, 0.3],
  life = [0.8, 2.0], size = [0.008, 0.018], colour = 0xffc46b, intensity = 1.0,
} = {}) {
  const rand = mulberry32(seed);
  const velocity = new Float32Array(count * 3);
  const info = new Float32Array(count * 4);
  const mix = ([lo, hi]) => lo + (hi - lo) * rand();
  for (let i = 0; i < count; i++) {
    const z = rand() * 2 - 1, a = rand() * 6.2832, r = Math.sqrt(1 - z * z), s = mix(speed);
    velocity.set([r * Math.cos(a) * s, r * Math.sin(a) * s, z * s], i * 3);
    info.set([mix(tau), mix(life), mix(size), rand() * 6.2832], i * 4);
  }
  const vertex = /* glsl */`${COMMON}
    attribute vec3 aVelocity; attribute vec4 aInfo;
    uniform vec3 uOrigin; uniform float uStart, uIntensity;
    void main() {
      float t = uTime - uStart;
      float tau = aInfo.x, life = aInfo.y;
      vec3 terminal = vec3(0.0, -9.81, 0.0) * tau;
      vec3 p = uOrigin + terminal * t + (aVelocity - terminal) * tau * (1.0 - exp(-t / tau));
      float alive = step(0.0, t) * step(t, life);
      float fade = 1.0 - smoothstep(0.6 * life, life, t);
      float twinkle = 0.65 + 0.35 * sin(aInfo.w + t * 17.0);
      vec3 q = p;
      sizePoint(q, aInfo.z, uIntensity * alive * fade * twinkle);
    }`;
  return layer(THREE, count, { aVelocity: [velocity, 3], aInfo: [info, 4] }, vertex, {
    uOrigin: { value: new THREE.Vector3(...position) }, uStart: { value: time },
    uIntensity: { value: intensity },
  }, colour);
}
