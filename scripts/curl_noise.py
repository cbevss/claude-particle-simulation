#!/usr/bin/env python3
"""Seeded gradient noise with analytic derivatives, and divergence-free curl noise from it.

The velocity is the curl of a vector potential (Bridson et al., SIGGRAPH 2007), so it has no
sources or sinks and particles do not collect in "gutters". curl_noise.mjs mirrors this file
number for number. Importable module; run it to check divergence and speed for your settings.

    python curl_noise.py --seed 7 --octaves 3 --points 2000
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

GRADIENTS = np.array([
    (1, 1, 0), (-1, 1, 0), (1, -1, 0), (-1, -1, 0), (1, 0, 1), (-1, 0, 1),
    (1, 0, -1), (-1, 0, -1), (0, 1, 1), (0, -1, 1), (0, 1, -1), (0, -1, -1)], dtype=np.float64)

# Large, non-lattice offsets that decorrelate the three potential components.
OFFSETS = ((0.0, 0.0, 0.0), (31.416, -47.853, 12.793), (-33.145, 113.408, -85.31))
# Extra offset for the second field used by the evolve term.
EVOLVE_OFFSET = (71.37, 19.19, -53.71)

# RMS length of curl(N) for one octave of this noise, measured over 200 000 random points
# for several seeds. Dividing by it makes `strength` an RMS speed.
UNIT_RMS = 1.73


@lru_cache(maxsize=64)
def permutation(seed: int) -> np.ndarray:
    """Fisher-Yates shuffle driven by a 32-bit xorshift, identical in the JavaScript mirror."""
    state = (seed ^ 0x9E3779B9) & 0xFFFFFFFF or 1
    table = list(range(256))
    for i in range(255, 0, -1):
        state ^= (state << 13) & 0xFFFFFFFF
        state ^= state >> 17
        state ^= (state << 5) & 0xFFFFFFFF
        j = state % (i + 1)
        table[i], table[j] = table[j], table[i]
    out = np.array(table * 2, dtype=np.int64)
    out.setflags(write=False)
    return out


def noise(points: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Gradient noise at (n, 3) points. Returns value (n,) and analytic gradient (n, 3)."""
    p = permutation(seed)
    cell = np.floor(points)
    f = points - cell
    i = cell.astype(np.int64) & 255
    u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0)          # quintic fade, C2 continuous
    du = 30.0 * f * f * (f * (f - 2.0) + 1.0)
    value = np.zeros(len(points))
    grad = np.zeros((len(points), 3))
    for corner in range(8):
        c = ((corner & 1), (corner >> 1) & 1, (corner >> 2) & 1)
        h = p[p[p[i[:, 0] + c[0]] + i[:, 1] + c[1]] + i[:, 2] + c[2]] % 12
        g = GRADIENTS[h]
        dot = g[:, 0] * (f[:, 0] - c[0]) + g[:, 1] * (f[:, 1] - c[1]) + g[:, 2] * (f[:, 2] - c[2])
        w = [u[:, a] if c[a] else 1.0 - u[:, a] for a in range(3)]
        dw = [du[:, a] if c[a] else -du[:, a] for a in range(3)]
        weight = w[0] * w[1] * w[2]
        value += weight * dot
        grad += weight[:, None] * g
        grad[:, 0] += dw[0] * w[1] * w[2] * dot
        grad[:, 1] += w[0] * dw[1] * w[2] * dot
        grad[:, 2] += w[0] * w[1] * dw[2] * dot
    return value, grad


@dataclass(frozen=True)
class CurlField:
    """Animated curl noise. Lengths in metres, speeds in m/s, time in seconds.

    strength   RMS speed of the first octave
    scale      size of the largest eddies (noise lattice spacing)
    octaves    number of layers, each half the size of the last
    gain       speed ratio between layers; 0.79 = 2^(-1/3) follows Kolmogorov scaling
    drift      velocity at which the whole pattern is carried
    evolve_hz  how fast the eddies change shape in place (0 = frozen)
    floor      height of a ground plane the flow must not cross, or None
    """
    strength: float = 0.3
    scale: float = 1.0
    octaves: int = 1
    gain: float = 0.79
    drift: tuple[float, float, float] = (0.0, 0.0, 0.0)
    evolve_hz: float = 0.0
    floor: float | None = None
    seed: int = 0

    def velocity(self, x: np.ndarray, t: float = 0.0) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        n = len(x)
        psi = np.zeros((n, 3))
        jac = np.zeros((n, 3, 3))                          # jac[:, a, b] = d psi_a / d x_b
        moved = x - np.asarray(self.drift, dtype=np.float64) * t
        angle = 2.0 * math.pi * self.evolve_hz * t
        fields = [((0.0, 0.0, 0.0), math.cos(angle))]
        if self.evolve_hz:
            fields.append((EVOLVE_OFFSET, math.sin(angle)))
        freq, amp = 1.0 / self.scale, self.strength / UNIT_RMS
        for octave in range(self.octaves):
            for a in range(3):
                for extra, weight in fields:
                    q = moved * freq + np.add(OFFSETS[a], extra)
                    value, grad = noise(q, self.seed + octave)
                    # potential = amp / freq * N, so that velocity has magnitude of order amp
                    psi[:, a] += weight * amp / freq * value
                    jac[:, a, :] += weight * amp * grad
            freq *= 2.0
            amp *= self.gain
        v = np.stack((jac[:, 2, 1] - jac[:, 1, 2],
                      jac[:, 0, 2] - jac[:, 2, 0],
                      jac[:, 1, 0] - jac[:, 0, 1]), axis=1)
        if self.floor is not None:
            # Ramp the tangential potential (x, z) to zero at the plane; keep the normal one (y).
            r = np.clip((x[:, 1] - self.floor) / self.scale, -1.0, 1.0)
            signed = r * (15.0 - 10.0 * r * r + 3.0 * r ** 4) / 8.0
            alpha = np.abs(signed)
            slope = np.sign(signed) * 15.0 / 8.0 * (1.0 - r * r) ** 2 / self.scale
            v = np.stack((alpha * jac[:, 2, 1] + slope * psi[:, 2] - jac[:, 1, 2],
                          alpha * (jac[:, 0, 2] - jac[:, 2, 0]),
                          jac[:, 1, 0] - alpha * jac[:, 0, 1] - slope * psi[:, 0]), axis=1)
        return v


def divergence_report(field: CurlField, points: np.ndarray, t: float = 0.0, h: float = 1e-4) -> dict:
    """Central-difference divergence, relative to the size of the velocity gradient."""
    div = np.zeros(len(points))
    total = np.zeros(len(points))
    for a in range(3):
        step = np.zeros(3)
        step[a] = h * field.scale
        d = (field.velocity(points + step, t) - field.velocity(points - step, t)) / (2.0 * step[a])
        div += d[:, a]
        total += (d * d).sum(axis=1)
    gradient_rms = float(np.sqrt(total.mean())) or 1.0
    speed = np.linalg.norm(field.velocity(points, t), axis=1)
    return {"max_abs_divergence": float(np.abs(div).max()),
            "relative_divergence": float(np.abs(div).max() / gradient_rms),
            "rms_speed": float(np.sqrt((speed ** 2).mean())),
            "max_speed": float(speed.max())}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Check a curl noise field: divergence, RMS and peak speed.")
    p.add_argument("--strength", type=float, default=0.3, help="RMS speed of octave 0, m/s")
    p.add_argument("--scale", type=float, default=1.0, help="largest eddy size, m")
    p.add_argument("--octaves", type=int, default=1)
    p.add_argument("--gain", type=float, default=0.79)
    p.add_argument("--evolve-hz", type=float, default=0.0)
    p.add_argument("--floor", type=float, help="height of a ground plane")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--points", type=int, default=2000)
    p.add_argument("--tolerance", type=float, default=1e-4, help="largest acceptable relative divergence")
    a = p.parse_args(argv)
    field = CurlField(a.strength, a.scale, a.octaves, a.gain, (0, 0, 0), a.evolve_hz, a.floor, a.seed)
    rng = np.random.Generator(np.random.PCG64(a.seed))
    points = rng.random((a.points, 3)) * 20.0 - 10.0
    if a.floor is not None:
        points[:, 1] = a.floor + rng.random(a.points) * 2.0 * a.scale
    report = divergence_report(field, points, t=1.3)
    report["pass"] = report["relative_divergence"] <= a.tolerance
    print(json.dumps(report, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
