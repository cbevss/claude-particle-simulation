// Fixed-step CPU particle core for the browser or Node. No dependencies beyond curl_noise.mjs.
// State lives in flat typed arrays so it can be copied straight into GPU attributes.

import { createCurlField } from './curl_noise.mjs';

// Small seeded generator; Math.random() cannot be seeded and would break frame seeking.
export function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const range = (rand, [lo, hi]) => lo + (hi - lo) * rand();

export function createParticleSystem({
  capacity = 2000, seed = 1, fps = 30, substeps = 3, gravity = -9.81, floor = 0,
  restitution = 0.05, friction = 0.8, curl = null, bursts = [],
} = {}) {
  const dt = 1 / (fps * substeps);
  const state = {
    count: 0,
    pos: new Float32Array(capacity * 3), prev: new Float32Array(capacity * 3),
    vel: new Float64Array(capacity * 3), quat: new Float32Array(capacity * 4),
    spin: new Float32Array(capacity * 3), size: new Float32Array(capacity),
    vt: new Float32Array(capacity), launch: new Float32Array(capacity),
    launchTime: new Float32Array(capacity), age: new Float64Array(capacity),
    colour: new Uint8Array(capacity),
  };
  let step = 0;
  let rand = mulberry32(seed);
  const field = curl ? createCurlField({ ...curl, seed }) : null;
  const air = [0, 0, 0];

  function spawn(b) {
    for (let n = 0; n < b.count && state.count < capacity; n++) {
      const i = state.count++;
      const axis = b.direction;
      const len = Math.hypot(...axis);
      const d = axis.map((v) => v / len);
      const helper = Math.abs(d[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
      let u = [d[1] * helper[2] - d[2] * helper[1], d[2] * helper[0] - d[0] * helper[2],
        d[0] * helper[1] - d[1] * helper[0]];
      const ul = Math.hypot(...u);
      u = u.map((v) => v / ul);
      const w = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]];
      const cos = 1 - rand() * (1 - Math.cos((b.spreadDeg * Math.PI) / 180));
      const sin = Math.sqrt(Math.max(0, 1 - cos * cos));
      const phi = rand() * 2 * Math.PI;
      const speed = range(rand, b.speed);
      for (let a = 0; a < 3; a++) {
        state.pos[i * 3 + a] = state.prev[i * 3 + a] = b.position[a] + (rand() - 0.5) * 0.12;
        state.vel[i * 3 + a] = speed * (cos * d[a] + sin * (Math.cos(phi) * u[a] + Math.sin(phi) * w[a]));
        state.spin[i * 3 + a] = (rand() - 0.5) * 2 * b.spin;
      }
      const q = [rand() - 0.5, rand() - 0.5, rand() - 0.5, rand() - 0.5];
      const ql = Math.hypot(...q) || 1;
      state.quat.set(q.map((v) => v / ql), i * 4);
      state.size[i] = range(rand, b.size);
      state.vt[i] = range(rand, b.terminalSpeed);
      state.launch[i] = b.launchTerminalSpeed ? range(rand, b.launchTerminalSpeed) : 0;
      state.launchTime[i] = b.launchTime || 0;
      state.age[i] = 0;
      state.colour[i] = Math.floor(rand() * 4);
    }
  }

  function substep() {
    const t = step * dt;
    state.prev.set(state.pos.subarray(0, state.count * 3));
    for (let i = 0; i < state.count; i++) {
      const p = i * 3;
      air[0] = air[1] = air[2] = 0;
      if (field) field.velocity(state.pos[p], state.pos[p + 1], state.pos[p + 2], t, air);
      let vt = state.vt[i];
      if (state.launch[i] > 0 && state.launchTime[i] > 0) {
        const u = Math.min(1, state.age[i] / state.launchTime[i]);
        vt = state.launch[i] * (vt / state.launch[i]) ** u;
      }
      const rx = state.vel[p] - air[0];
      const ry = state.vel[p + 1] + gravity * dt - air[1];
      const rz = state.vel[p + 2] - air[2];
      // Quadratic drag, implicit in the drag factor: never overshoots. Using the speed from the
      // start of the step makes the resting speed exact at any step size.
      const speed = Math.hypot(rx, state.vel[p + 1] - air[1], rz);
      const k = 1 / (1 + (Math.abs(gravity) / (vt * vt)) * speed * dt);
      state.vel[p] = air[0] + rx * k;
      state.vel[p + 1] = air[1] + ry * k;
      state.vel[p + 2] = air[2] + rz * k;
      for (let a = 0; a < 3; a++) state.pos[p + a] += state.vel[p + a] * dt;
      const depth = floor + state.size[i] * 0.5 - state.pos[p + 1];
      if (depth > 0) {
        state.pos[p + 1] += depth;
        const vy = state.vel[p + 1];
        state.vel[p + 1] = -vy * restitution > 0.15 ? -vy * restitution : 0;
        // Contact losses are rates per second, so changing substeps does not change the slide.
        const slide = Math.exp(-18 * friction * dt), settle = Math.exp(-20 * dt);
        state.vel[p] *= slide;
        state.vel[p + 2] *= slide;
        for (let a = 0; a < 3; a++) state.spin[p + a] *= settle;
      }
      // q' = q + dt/2 * (spin as a quaternion) * q, then renormalise.
      const q = i * 4;
      const [x, y, z, w] = [state.quat[q], state.quat[q + 1], state.quat[q + 2], state.quat[q + 3]];
      const sx = state.spin[p] * dt * 0.5, sy = state.spin[p + 1] * dt * 0.5, sz = state.spin[p + 2] * dt * 0.5;
      const nx = x + sx * w + sy * z - sz * y;
      const ny = y - sx * z + sy * w + sz * x;
      const nz = z + sx * y - sy * x + sz * w;
      const nw = w - sx * x - sy * y - sz * z;
      const nl = Math.hypot(nx, ny, nz, nw);
      state.quat[q] = nx / nl; state.quat[q + 1] = ny / nl; state.quat[q + 2] = nz / nl; state.quat[q + 3] = nw / nl;
      state.age[i] += dt;
    }
    // Bursts fire on the step that contains their time; new particles move from the next step.
    for (const b of bursts) if (Math.floor(b.time / dt + 1e-9) === step) spawn(b);
    step++;
  }

  return {
    state,
    dt,
    substeps,
    get step() { return step; },
    substep,
    reset() { step = 0; state.count = 0; rand = mulberry32(seed); },
    // Offline rendering: frame n is reached by whole steps, from a reset if going backwards.
    seek(frame) {
      const goal = frame * substeps;
      if (goal < step) this.reset();
      while (step < goal) substep();
      return state;
    },
  };
}
