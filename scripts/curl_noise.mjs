// Seeded curl noise for the browser or Node. Mirrors curl_noise.py number for number.
// Usage: const field = createCurlField({ strength: 0.3, scale: 1, seed: 7 });
//        field.velocity(x, y, z, t, out)   // writes [vx, vy, vz] in m/s into out

const GRADIENTS = [
  [1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0], [1, 0, 1], [-1, 0, 1],
  [1, 0, -1], [-1, 0, -1], [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1]];
const OFFSETS = [[0, 0, 0], [31.416, -47.853, 12.793], [-33.145, 113.408, -85.31]];
const EVOLVE_OFFSET = [71.37, 19.19, -53.71];
export const UNIT_RMS = 1.73;

export function permutation(seed) {
  let state = (seed ^ 0x9e3779b9) >>> 0 || 1;
  const table = Array.from({ length: 256 }, (_, i) => i);
  for (let i = 255; i > 0; i--) {
    state = (state ^ (state << 13)) >>> 0;
    state = (state ^ (state >>> 17)) >>> 0;
    state = (state ^ (state << 5)) >>> 0;
    const j = state % (i + 1);
    [table[i], table[j]] = [table[j], table[i]];
  }
  return Int32Array.from([...table, ...table]);
}

// Writes [value, d/dx, d/dy, d/dz] into out.
export function noise(p, x, y, z, out) {
  const cx = Math.floor(x), cy = Math.floor(y), cz = Math.floor(z);
  const f = [x - cx, y - cy, z - cz];
  const u = f.map((v) => v * v * v * (v * (v * 6 - 15) + 10));
  const du = f.map((v) => 30 * v * v * (v * (v - 2) + 1));
  out[0] = out[1] = out[2] = out[3] = 0;
  for (let corner = 0; corner < 8; corner++) {
    const c = [corner & 1, (corner >> 1) & 1, (corner >> 2) & 1];
    const h = p[p[p[(cx & 255) + c[0]] + (cy & 255) + c[1]] + (cz & 255) + c[2]] % 12;
    const g = GRADIENTS[h];
    const dot = g[0] * (f[0] - c[0]) + g[1] * (f[1] - c[1]) + g[2] * (f[2] - c[2]);
    const w = [0, 1, 2].map((a) => (c[a] ? u[a] : 1 - u[a]));
    const dw = [0, 1, 2].map((a) => (c[a] ? du[a] : -du[a]));
    const weight = w[0] * w[1] * w[2];
    out[0] += weight * dot;
    out[1] += weight * g[0] + dw[0] * w[1] * w[2] * dot;
    out[2] += weight * g[1] + w[0] * dw[1] * w[2] * dot;
    out[3] += weight * g[2] + w[0] * w[1] * dw[2] * dot;
  }
  return out;
}

export function createCurlField({
  strength = 0.3, scale = 1, octaves = 1, gain = 0.79, drift = [0, 0, 0],
  evolveHz = 0, floor = null, seed = 0,
} = {}) {
  const tables = Array.from({ length: octaves }, (_, o) => permutation(seed + o));
  const n = [0, 0, 0, 0];
  const psi = [0, 0, 0];
  const jac = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  return {
    velocity(x, y, z, t = 0, out = [0, 0, 0]) {
      const angle = 2 * Math.PI * evolveHz * t;
      const fields = [[[0, 0, 0], Math.cos(angle)]];
      if (evolveHz) fields.push([EVOLVE_OFFSET, Math.sin(angle)]);
      for (let a = 0; a < 3; a++) { psi[a] = 0; jac[a][0] = jac[a][1] = jac[a][2] = 0; }
      let freq = 1 / scale, amp = strength / UNIT_RMS;
      for (let o = 0; o < octaves; o++) {
        for (let a = 0; a < 3; a++) {
          for (const [extra, weight] of fields) {
            noise(tables[o],
              (x - drift[0] * t) * freq + OFFSETS[a][0] + extra[0],
              (y - drift[1] * t) * freq + OFFSETS[a][1] + extra[1],
              (z - drift[2] * t) * freq + OFFSETS[a][2] + extra[2], n);
            psi[a] += weight * amp / freq * n[0];
            for (let b = 0; b < 3; b++) jac[a][b] += weight * amp * n[b + 1];
          }
        }
        freq *= 2;
        amp *= gain;
      }
      let alpha = 1, slope = 0;
      if (floor !== null) {
        const r = Math.max(-1, Math.min(1, (y - floor) / scale));
        const signed = r * (15 - 10 * r * r + 3 * r ** 4) / 8;
        alpha = Math.abs(signed);
        slope = Math.sign(signed) * 15 / 8 * (1 - r * r) ** 2 / scale;
      }
      out[0] = alpha * jac[2][1] + slope * psi[2] - jac[1][2];
      out[1] = alpha * (jac[0][2] - jac[2][0]);
      out[2] = jac[1][0] - alpha * jac[0][1] - slope * psi[0];
      return out;
    },
  };
}
