#!/usr/bin/env python3
"""Deterministic fixed-step particle simulator. Units: metres, seconds, Y up.

A preset (JSON, see templates/preset.schema.json) lists emitters, forces and colliders. The same
preset and seed give identical arrays on the same machine and NumPy build.

    python particle_sim.py templates/sparks_burst.json --frames 72 --report
    python particle_sim.py templates/dust_motes.json --frames 96 --cache out/dust.npz

Integration order per substep: emit, drag and gravity (velocity), position from the new velocity
(semi-implicit Euler), collide, age, remove. Drag is solved implicitly, so light particles stay
stable at any timestep.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover
    sys.exit("particle_sim needs NumPy: python -m pip install numpy")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from curl_noise import CurlField  # noqa: E402

FIELDS = {"pos": 3, "vel": 3, "age": 1, "life": 1, "size": 1, "phase": 3, "spin": 3,
          "vt": 1, "vt0": 1, "blend": 1, "tau": 1, "gscale": 1, "cscale": 1, "rand": 1, "emitter": 1, "id": 1}

DEFAULTS = {
    "name": "untitled", "seed": 1, "fps": 24, "substeps": 2, "prewarm": 0.0,
    "gravity": [0.0, -9.81, 0.0], "wind": [0.0, 0.0, 0.0], "curl": None,
    "colliders": [], "emitters": [], "camera": None, "render": {},
}
EMITTER_DEFAULTS = {
    "name": "emitter", "shape": {"type": "point", "position": [0, 0, 0]}, "rate": 0.0, "bursts": [],
    "start": 0.0, "end": None, "speed": [0.0, 0.0], "direction": [0, 1, 0], "spread_deg": 0.0,
    "life": [1.0, 1.0], "size": [0.01, 0.01], "drag": {"model": "none"},
    "gravity_scale": 1.0, "curl_scale": 1.0, "spin": [0.0, 0.0], "path": None, "max_alive": 100000,
    "style": {"kind": "dot", "colour": [1.0, 1.0, 1.0], "intensity": 1.0},
}
SHAPES = ("point", "box", "sphere", "disc", "line")
DRAG_MODELS = ("none", "linear", "quadratic")
# Allowed keys of nested objects. A misspelt key ("color") must fail, not be ignored.
SHAPE_NEEDS = {"point": (), "box": ("size",), "sphere": ("radius",), "disc": ("radius",), "line": ("from", "to")}
COLLIDER_NEEDS = {"plane": (), "sphere": ("center", "radius")}
NESTED = {
    "curl": {"strength", "scale", "octaves", "gain", "drift", "evolve_hz", "floor"},
    "collider": {"type", "height", "center", "radius", "restitution", "friction", "rest_speed", "die"},
    "camera": {"position", "target", "vfov", "focus", "aperture"},
    "render": {"background", "exposure", "bloom", "shutter_angle", "light"},
    "shape": {"type", "position", "size", "radius", "from", "to"},
    "burst": {"time", "count"},
    "drag": {"model", "terminal_speed", "response_time", "launch_terminal_speed", "launch_time"},
    "style": {"kind", "colour", "palette", "intensity", "fade_in", "fade_out", "aspect", "glint", "beam"},
    "beam": {"point", "direction", "radius"},
}
STYLE_KINDS = ("dot", "spark", "flake")


def _pair(value, name):
    pair = [value, value] if isinstance(value, (int, float)) else list(value)
    if len(pair) != 2 or pair[0] > pair[1]:
        raise ValueError(f"{name} must be a number or [min, max], got {value!r}")
    return [float(pair[0]), float(pair[1])]


def _check(name, value, needs=()):
    """Reject unknown and missing keys of one nested object."""
    unknown = set(value) - NESTED[name]
    if unknown:
        raise ValueError(f"unknown {name} keys: {sorted(unknown)}")
    missing = [k for k in needs if k not in value]
    if missing:
        raise ValueError(f"{name} needs {missing}")


def load_preset(source) -> dict:
    """Read a preset path or dict, fill defaults and reject values that would fail later."""
    data = json.loads(Path(source).read_text(encoding="utf-8")) if not isinstance(source, dict) else source
    unknown = set(data) - set(DEFAULTS) - {"$schema", "comment"}
    if unknown:
        raise ValueError(f"unknown preset keys: {sorted(unknown)}")
    cfg = {**DEFAULTS, **data}
    if cfg["fps"] <= 0 or int(cfg["substeps"]) < 1:
        raise ValueError("fps must be positive and substeps at least 1")
    for key in ("curl", "camera", "render"):
        if cfg[key]:
            _check(key, cfg[key])
    if not cfg["emitters"]:
        raise ValueError("a preset needs at least one emitter")
    emitters = []
    for raw in cfg["emitters"]:
        bad = set(raw) - set(EMITTER_DEFAULTS) - {"comment"}
        if bad:
            raise ValueError(f"unknown emitter keys: {sorted(bad)}")
        e = {**EMITTER_DEFAULTS, **raw}
        for key in ("speed", "life", "size", "spin"):
            e[key] = _pair(e[key], key)
        if e["life"][0] <= 0:
            raise ValueError("life must be greater than 0")
        if e["shape"]["type"] not in SHAPES:
            raise ValueError(f"shape type must be one of {SHAPES}")
        _check("shape", e["shape"], SHAPE_NEEDS[e["shape"]["type"]])
        _check("drag", e["drag"])
        _check("style", e["style"])
        if e["style"].get("kind", "dot") not in STYLE_KINDS:
            raise ValueError(f"style kind must be one of {STYLE_KINDS}")
        if e["style"].get("beam"):
            _check("beam", e["style"]["beam"], ("point", "direction", "radius"))
        for b in e["bursts"]:
            _check("burst", b, ("time", "count"))
        model = e["drag"].get("model", "none")
        if model not in DRAG_MODELS:
            raise ValueError(f"drag model must be one of {DRAG_MODELS}")
        if model == "linear" and ("terminal_speed" in e["drag"]) == ("response_time" in e["drag"]):
            raise ValueError("linear drag needs exactly one of terminal_speed or response_time")
        if model == "quadratic" and "terminal_speed" not in e["drag"]:
            raise ValueError("quadratic drag needs terminal_speed")
        if ("launch_terminal_speed" in e["drag"]) != ("launch_time" in e["drag"]) or (
                "launch_time" in e["drag"] and model != "quadratic"):
            raise ValueError("launch_terminal_speed and launch_time go together, with quadratic drag")
        for key in ("terminal_speed", "response_time", "launch_terminal_speed", "launch_time"):
            if key in e["drag"] and min(_pair(e["drag"][key], key)) <= 0:
                raise ValueError(f"{key} must be greater than 0")
        emitters.append(e)
    cfg["emitters"] = emitters
    for c in cfg["colliders"]:
        if c.get("type") not in ("plane", "sphere"):
            raise ValueError("collider type must be plane or sphere")
        _check("collider", c, COLLIDER_NEEDS[c["type"]])
    return cfg


def _uniform(rng, lo, hi, n):
    return lo + (hi - lo) * rng.random(n)


def _unit_sphere(rng, n):
    z = rng.random(n) * 2.0 - 1.0
    a = rng.random(n) * 2.0 * math.pi
    r = np.sqrt(1.0 - z * z)
    return np.stack((r * np.cos(a), r * np.sin(a), z), axis=1)


def _cone(rng, direction, spread_deg, n):
    """Directions uniform over the solid angle of a cone (not uniform in angle)."""
    axis = np.asarray(direction, dtype=float)
    axis = axis / np.linalg.norm(axis)
    helper = np.array([1.0, 0, 0]) if abs(axis[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(axis, helper)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    cos_t = 1.0 - rng.random(n) * (1.0 - math.cos(math.radians(spread_deg)))
    sin_t = np.sqrt(np.maximum(0.0, 1.0 - cos_t * cos_t))
    phi = rng.random(n) * 2.0 * math.pi
    return cos_t[:, None] * axis + sin_t[:, None] * (np.cos(phi)[:, None] * u + np.sin(phi)[:, None] * v)


def _shape_points(rng, shape, n):
    centre = np.asarray(shape.get("position", [0, 0, 0]), dtype=float)
    kind = shape["type"]
    if kind == "point":
        return np.tile(centre, (n, 1))
    if kind == "box":
        return centre + (rng.random((n, 3)) - 0.5) * np.asarray(shape["size"], dtype=float)
    if kind == "sphere":   # cube root keeps the volume density even
        return centre + _unit_sphere(rng, n) * (shape["radius"] * np.cbrt(rng.random(n)))[:, None]
    if kind == "disc":     # square root keeps the area density even; lies in the XZ plane
        r = shape["radius"] * np.sqrt(rng.random(n))
        a = rng.random(n) * 2.0 * math.pi
        return centre + np.stack((r * np.cos(a), np.zeros(n), r * np.sin(a)), axis=1)
    a, b = np.asarray(shape["from"], float), np.asarray(shape["to"], float)
    return a + rng.random(n)[:, None] * (b - a)


def _path_offset(path, t):
    """Emitter translation at times t from keyframes [[time, x, y, z], ...]."""
    keys = np.asarray(path, dtype=float)
    return np.stack([np.interp(t, keys[:, 0], keys[:, i]) for i in (1, 2, 3)], axis=1)


class Simulator:
    """Advance with step_frame(); read .state (dict of arrays) after each call."""

    def __init__(self, preset, seed: int | None = None, integrator: str = "semi_implicit"):
        self.cfg = load_preset(preset)
        self.seed = int(self.cfg["seed"] if seed is None else seed)
        if integrator not in ("semi_implicit", "explicit"):
            raise ValueError("integrator must be semi_implicit or explicit")
        self.integrator = integrator
        self.dt = 1.0 / (self.cfg["fps"] * int(self.cfg["substeps"]))
        # One independent stream per emitter: editing one emitter does not reshuffle the others.
        self.rngs = [np.random.Generator(np.random.PCG64(np.random.SeedSequence([self.seed, i])))
                     for i in range(len(self.cfg["emitters"]))]
        self.debt = [0.0] * len(self.rngs)
        self.next_id = 0
        self.step_index = -int(round(self.cfg["prewarm"] / self.dt))
        self.state = {k: np.zeros((0, n)) if n > 1 else np.zeros(0) for k, n in FIELDS.items()}
        curl = self.cfg["curl"]
        self.curl = None
        if curl:
            args = {**curl, "drift": tuple(curl.get("drift", (0, 0, 0)))}
            self.curl = CurlField(seed=self.seed, **args)
        while self.step_index < 0:
            self._substep()

    @property
    def time(self) -> float:
        return self.step_index * self.dt

    @property
    def count(self) -> int:
        return len(self.state["age"])

    def _emit(self, index: int, t0: float) -> None:
        e, rng, dt = self.cfg["emitters"][index], self.rngs[index], self.dt
        half = dt * 0.5
        active = e["start"] - half <= t0 and (e["end"] is None or t0 < e["end"] - half)
        # With prewarm, continuous emitters run from before time zero.
        if t0 < 0 and e["start"] <= 0:
            active = True
        n = 0
        if active and e["rate"] > 0:
            self.debt[index] += e["rate"] * dt
            n = int(self.debt[index] + 1e-9)
            self.debt[index] -= n
        # Spread births evenly across the step so fast emitters do not print discrete shells.
        lead = (np.arange(n) + rng.random(n)) / n * dt if n else np.zeros(0)
        burst = sum(int(b["count"]) for b in e["bursts"] if t0 - half < b["time"] <= t0 + half)
        lead = np.concatenate((lead, np.full(burst, dt)))
        room = e["max_alive"] - int((self.state["emitter"] == index).sum())
        lead = lead[:max(0, room)]
        n = len(lead)
        if not n:
            return
        pos = _shape_points(rng, e["shape"], n)
        if e["path"]:
            pos = pos + _path_offset(e["path"], t0 + dt - lead)
        vel = _cone(rng, e["direction"], e["spread_deg"], n) * _uniform(rng, *e["speed"], n)[:, None]
        drag = e["drag"]
        model = drag.get("model", "none")
        vt = np.zeros(n)
        vt0 = np.zeros(n)
        tau = np.zeros(n)
        if model != "none":
            key = "terminal_speed" if "terminal_speed" in drag else "response_time"
            values = _uniform(rng, *_pair(drag[key], key), n)
            gmag = float(np.linalg.norm(self.cfg["gravity"])) or 9.81
            if model == "quadratic":
                vt = values
                if "launch_terminal_speed" in drag:
                    vt0 = _uniform(rng, *_pair(drag["launch_terminal_speed"], "launch_terminal_speed"), n)
            else:
                tau = values / gmag if key == "terminal_speed" else values
        spin = _unit_sphere(rng, n) * _uniform(rng, *e["spin"], n)[:, None]
        new = {"pos": pos + vel * lead[:, None], "vel": vel, "age": lead.copy(),
               "life": _uniform(rng, *e["life"], n), "size": _uniform(rng, *e["size"], n),
               "phase": _unit_sphere(rng, n) * (rng.random(n) * math.pi)[:, None], "spin": spin,
               "vt": vt, "vt0": vt0, "blend": np.full(n, float(drag.get("launch_time", 0.0))),
               "tau": tau, "gscale": np.full(n, float(e["gravity_scale"])),
               "cscale": np.full(n, float(e["curl_scale"])), "rand": rng.random(n),
               "emitter": np.full(n, float(index)),
               "id": np.arange(self.next_id, self.next_id + n, dtype=float)}
        self.next_id += n
        for key in FIELDS:
            self.state[key] = np.concatenate((self.state[key], new[key]))

    def _substep(self) -> None:
        dt, t = self.dt, self.time
        old = self.count
        for i in range(len(self.rngs)):
            self._emit(i, t)
        s = self.state
        if old:   # particles born in this step were already advanced by their lead time
            pos, vel = s["pos"][:old], s["vel"][:old]
            air = np.tile(np.asarray(self.cfg["wind"], float), (old, 1))
            if self.curl is not None:
                air += self.curl.velocity(pos, t) * s["cscale"][:old, None]
            g = np.asarray(self.cfg["gravity"], float)[None, :] * s["gscale"][:old, None]
            new_vel = vel + g * dt
            tau, vt = s["tau"][:old], s["vt"][:old]
            lin = tau > 0
            if lin.any():   # exact solution of dv/dt = (air - v)/tau + g over one step
                k = np.exp(-dt / tau[lin])[:, None]
                target = air[lin] + g[lin] * tau[lin][:, None]
                new_vel[lin] = target + (vel[lin] - target) * k
            quad = vt > 0
            if quad.any():  # implicit in the drag factor, so it cannot overshoot
                rel = new_vel[quad] - air[quad]
                vt_now = vt[quad]
                launch = (s["vt0"][:old][quad] > 0) & (s["blend"][:old][quad] > 0)
                if launch.any():   # geometric blend from the launch value to the resting value
                    u = np.clip(s["age"][:old][quad][launch] / s["blend"][:old][quad][launch], 0.0, 1.0)
                    start = s["vt0"][:old][quad][launch]
                    vt_now[launch] = start * (vt_now[launch] / start) ** u
                gmag = float(np.linalg.norm(self.cfg["gravity"])) or 9.81
                # Speed from the start of the step: the resting speed is then exact at any dt.
                speed = np.linalg.norm(vel[quad] - air[quad], axis=1)
                new_vel[quad] = air[quad] + rel / (1.0 + gmag / vt_now ** 2 * speed * dt)[:, None]
            free = ~(lin | quad)
            if free.any() and self.curl is not None:
                new_vel[free] += (air[free] - self.cfg["wind"]) * dt   # no drag: noise acts as a force
            step_vel = new_vel if self.integrator == "semi_implicit" else vel
            s["pos"][:old] = pos + step_vel * dt
            s["vel"][:old] = new_vel
            s["age"][:old] += dt
        dead = self._collide()
        s["phase"] += s["spin"] * dt
        keep = (s["age"] < s["life"]) & ~dead
        if not keep.all():
            self.state = {k: v[keep] for k, v in s.items()}
        self.step_index += 1

    def _collide(self) -> np.ndarray:
        s = self.state
        dead = np.zeros(self.count, dtype=bool)
        for c in self.cfg["colliders"]:
            e, friction = c.get("restitution", 0.3), c.get("friction", 0.2)
            radius = s["size"] * 0.5
            if c["type"] == "plane":
                depth = c.get("height", 0.0) + radius - s["pos"][:, 1]
                normal = np.tile((0.0, 1.0, 0.0), (self.count, 1))
            else:
                offset = s["pos"] - np.asarray(c["center"], float)
                dist = np.maximum(np.linalg.norm(offset, axis=1), 1e-9)
                normal = offset / dist[:, None]
                depth = c["radius"] + radius - dist
            hit = depth > 0
            if not hit.any():
                continue
            if c.get("die"):
                dead |= hit
                continue
            n = normal[hit]
            v = s["vel"][hit]
            vn = (v * n).sum(axis=1)
            tangent = v - vn[:, None] * n
            rest = c.get("rest_speed", 0.15)
            bounce = np.where(-vn * e > rest, -vn * e, 0.0)     # below rest_speed: stop jittering
            approaching = vn < 0
            out_n = np.where(approaching, bounce, vn)
            # Coulomb friction: tangential speed lost is friction times the normal impulse.
            lost = friction * np.where(approaching, out_n - vn, 0.0)
            tspeed = np.linalg.norm(tangent, axis=1)
            scale = np.maximum(0.0, tspeed - lost) / np.maximum(tspeed, 1e-12)
            s["vel"][hit] = tangent * scale[:, None] + out_n[:, None] * n
            # A bouncing particle is mirrored about the surface; a resting one is put on it.
            push = depth[hit] * (1.0 + np.where(out_n > 0, e, 0.0))
            s["pos"][hit] += n * push[:, None]
            resting = out_n == 0.0
            idx = np.flatnonzero(hit)[resting]
            s["spin"][idx] *= math.exp(-16.0 * self.dt)   # rate per second, not per step
        return dead

    def step_frame(self) -> dict:
        for _ in range(int(self.cfg["substeps"])):
            self._substep()
        return self.state

    def digest(self, decimals: int = 6) -> str:
        """Hash of the rounded state, for reproducibility checks."""
        h = hashlib.sha256()
        for key in ("id", "pos", "vel", "age"):
            h.update((np.round(self.state[key], decimals) + 0.0).tobytes())
        return h.hexdigest()


def simulate(preset, frames: int, seed: int | None = None):
    """Yield (frame number from 1, simulator). Frame 1 is one frame after time zero."""
    sim = Simulator(preset, seed)
    for frame in range(1, frames + 1):
        sim.step_frame()
        yield frame, sim


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Simulate a particle preset with a fixed timestep.")
    p.add_argument("preset", help="preset JSON file")
    p.add_argument("--frames", type=int, default=48)
    p.add_argument("--seed", type=int, help="override the preset seed")
    p.add_argument("--cache", help="write every frame's pos, vel, age, size and id to this .npz")
    p.add_argument("--report", action="store_true", help="print JSON: counts per frame, peak, final digest")
    a = p.parse_args(argv)
    if a.frames < 1:
        p.error("--frames must be at least 1")
    try:
        counts, cache, sim = [], {}, None
        for frame, sim in simulate(a.preset, a.frames, a.seed):
            counts.append(sim.count)
            if a.cache:
                for key in ("pos", "vel", "age", "size", "id"):
                    dtype = np.int64 if key == "id" else np.float32
                    cache[f"f{frame:04d}_{key}"] = sim.state[key].astype(dtype)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as problem:
        print(f"particle_sim: {problem}", file=sys.stderr)
        return 2
    if a.cache:
        Path(a.cache).parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(a.cache, **cache)
    if a.report or not a.cache:
        print(json.dumps({"preset": sim.cfg["name"], "seed": sim.seed, "frames": a.frames,
                          "dt": sim.dt, "emitted": sim.next_id, "peak_alive": max(counts),
                          "final_alive": counts[-1], "digest": sim.digest(), "counts": counts}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
