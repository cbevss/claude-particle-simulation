#!/usr/bin/env python3
"""Render a particle preset to stills, a frame sequence or an animated WebP with NumPy.

A software renderer for previsualisation and simple finished elements: perspective camera,
thin-lens defocus, shutter-angle motion streaks, spinning flakes, linear-light compositing.

    python particle_render.py templates/sparks_burst.json --frames 48 --out out/sparks.webp
    python particle_render.py templates/confetti_drop.json --frame 60 --out out/confetti.png
    python particle_render.py shot.json --frames 72 --out out/seq --passes
    python particle_render.py shot.json --frames 72 --out out/shot.webp --keep-clear 0.4,0.3,0.6,0.9

--keep-clear adds a timeline per emitter to the JSON output: first, peak and clear frame, and how much
of the rectangle (x0,y0,x1,y1 as fractions of the frame, y down) it covers on its worst frame.

Frame numbers start at 1. Needs NumPy and Pillow.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError:  # pragma: no cover
    sys.exit("particle_render needs NumPy and Pillow: python -m pip install numpy pillow")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from particle_math import exposure_time, focal_pixels  # noqa: E402
from particle_sim import Simulator  # noqa: E402

CAMERA = {"position": [0.0, 1.0, 4.0], "target": [0.0, 1.0, 0.0], "vfov": 35.0,
          "focus": None, "aperture": 0.0}
RENDER = {"background": [0.02, 0.02, 0.03], "exposure": 1.0, "bloom": 0.0, "shutter_angle": 180.0,
          "light": [0.4, 0.8, 0.5]}
# Age ramp for hot metal, linear RGB: white-yellow, orange, dull red.
SPARK_RAMP = np.array([[1.0, 0.86, 0.55], [1.0, 0.45, 0.08], [0.45, 0.05, 0.01]])


def srgb_to_linear(c):
    c = np.asarray(c, dtype=float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


class Camera:
    def __init__(self, spec: dict | None, width: int, height: int):
        s = {**CAMERA, **(spec or {})}
        self.pos = np.asarray(s["position"], float)
        forward = np.asarray(s["target"], float) - self.pos
        distance = float(np.linalg.norm(forward))
        self.forward = forward / distance
        right = np.cross(self.forward, (0.0, 1.0, 0.0))
        self.right = right / np.linalg.norm(right)
        self.up = np.cross(self.right, self.forward)
        self.focus = float(s["focus"] or distance)
        self.aperture = float(s["aperture"])
        self.f = focal_pixels(height, s["vfov"])
        self.width, self.height = width, height

    def project(self, points: np.ndarray):
        rel = points - self.pos
        depth = rel @ self.forward
        safe = np.maximum(depth, 1e-6)
        x = self.width / 2 + (rel @ self.right) / safe * self.f
        y = self.height / 2 - (rel @ self.up) / safe * self.f
        return np.stack((x, y), axis=1), depth

    def coc(self, depth):
        return self.aperture * self.f * np.abs(1.0 / self.focus - 1.0 / np.maximum(depth, 1e-6))


def _window(x0, y0, x1, y1, w, h):
    a, b = max(int(math.floor(x0)), 0), max(int(math.floor(y0)), 0)
    c, d = min(int(math.ceil(x1)) + 1, w), min(int(math.ceil(y1)) + 1, h)
    if a >= c or b >= d:
        return None
    return slice(b, d), slice(a, c)


def capsule(buf_w, buf_h, p0, p1, radius, soft):
    """Coverage mask of a line segment with round caps (a disc when p0 == p1)."""
    pad = radius + soft
    win = _window(min(p0[0], p1[0]) - pad, min(p0[1], p1[1]) - pad,
                  max(p0[0], p1[0]) + pad, max(p0[1], p1[1]) + pad, buf_w, buf_h)
    if win is None:
        return None, None
    ys = np.arange(win[0].start, win[0].stop) + 0.5
    xs = np.arange(win[1].start, win[1].stop) + 0.5
    gx, gy = np.meshgrid(xs - p0[0], ys - p0[1])
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length2 = dx * dx + dy * dy
    t = np.clip((gx * dx + gy * dy) / length2, 0, 1) if length2 > 1e-12 else 0.0
    dist = np.hypot(gx - t * dx, gy - t * dy)
    return win, np.clip((radius - dist) / soft + 0.5, 0.0, 1.0)


def polygon(buf_w, buf_h, corners, samples=4):
    """Antialiased coverage of a convex quad by supersampling."""
    win = _window(corners[:, 0].min(), corners[:, 1].min(), corners[:, 0].max(), corners[:, 1].max(),
                  buf_w, buf_h)
    if win is None:
        return None, None
    offs = (np.arange(samples) + 0.5) / samples
    ys = (np.arange(win[0].start, win[0].stop)[:, None] + offs).ravel()
    xs = (np.arange(win[1].start, win[1].stop)[:, None] + offs).ravel()
    gx, gy = np.meshgrid(xs, ys)
    edges = np.roll(corners, -1, axis=0) - corners
    sides = [ex * (gy - cy) - ey * (gx - cx) for (cx, cy), (ex, ey) in zip(corners, edges)]
    inside = np.all([s >= 0 for s in sides], axis=0) | np.all([s <= 0 for s in sides], axis=0)
    h, w = win[0].stop - win[0].start, win[1].stop - win[1].start
    return win, inside.reshape(h, samples, w, samples).mean(axis=(1, 3))


def _rotate(vectors, rotvec):
    """Rodrigues rotation of (m, 3) vectors by one rotation vector."""
    angle = float(np.linalg.norm(rotvec))
    if angle < 1e-9:
        return vectors
    k = rotvec / angle
    c, s = math.cos(angle), math.sin(angle)
    return vectors * c + np.cross(k, vectors) * s + np.outer(vectors @ k, k) * (1 - c)


def _fade(age, life, style):
    fade_in, fade_out = style.get("fade_in", 0.05), style.get("fade_out", 0.25)
    a = np.clip(age / max(fade_in, 1e-6), 0, 1) if fade_in else np.ones_like(age)
    b = np.clip((life - age) / max(fade_out, 1e-6), 0, 1) if fade_out else np.ones_like(age)
    return (a * a * (3 - 2 * a)) * (b * b * (3 - 2 * b))


def _beam(pos, beam):
    """Gaussian falloff with distance from a light shaft: motes show only where lit."""
    origin, d = np.asarray(beam["point"], float), np.asarray(beam["direction"], float)
    d = d / np.linalg.norm(d)
    rel = pos - origin
    across = rel - np.outer(rel @ d, d)
    return np.exp(-(across * across).sum(axis=1) / beam["radius"] ** 2)


def draw_layers(sim: Simulator, camera: Camera, settings: dict, only: int | None = None):
    """Return (premultiplied over-layer RGB, its alpha, additive RGB), all linear light."""
    w, h = camera.width, camera.height
    over = np.zeros((h, w, 3))
    alpha = np.zeros((h, w))
    add = np.zeros((h, w, 3))
    s = sim.state
    if not sim.count:
        return over, alpha, add
    screen, depth = camera.project(s["pos"])
    fade = np.ones(sim.count)
    styles = [e["style"] for e in sim.cfg["emitters"]]
    emitter = s["emitter"].astype(int)
    for i, style in enumerate(styles):
        m = emitter == i
        fade[m] = _fade(s["age"][m], s["life"][m], style)
        if style.get("beam"):
            fade[m] *= _beam(s["pos"][m], style["beam"])
    coc = camera.coc(depth)
    exposure = exposure_time(sim.cfg["fps"], settings["shutter_angle"])
    # A particle born while the shutter is open has only smeared since its birth.
    open_time = np.minimum(exposure, s["age"])[:, None]
    tail, tail_depth = camera.project(s["pos"] - s["vel"] * open_time)
    light = np.asarray(settings["light"], float)
    light = light / np.linalg.norm(light)
    half_vector = light - camera.forward
    half_vector = half_vector / np.linalg.norm(half_vector)

    for n in np.argsort(-depth, kind="stable"):       # far to near
        i = emitter[n]
        if (only is not None and i != only) or depth[n] < 0.05 or fade[n] <= 0.002:
            continue
        style = styles[i]
        kind = style.get("kind", "dot")
        colour = srgb_to_linear(style.get("colour", [1, 1, 1]))
        palette = style.get("palette")
        if palette:
            colour = srgb_to_linear(palette[int(s["rand"][n] * len(palette)) % len(palette)])
        level = style.get("intensity", 1.0) * fade[n]
        true_px = s["size"][n] * camera.f / depth[n]
        if kind == "flake":
            aspect = style.get("aspect", 0.6)
            half = s["size"][n] / 2
            local = np.array([(-1, -aspect, 0), (1, -aspect, 0), (1, aspect, 0), (-1, aspect, 0)]) * half
            world = s["pos"][n] + _rotate(local, s["phase"][n])
            corners, cz = camera.project(world)
            if (cz < 0.05).any():
                continue
            normal = _rotate(np.array([[0.0, 0.0, 1.0]]), s["phase"][n])[0]
            shade = 0.25 + 0.75 * abs(float(normal @ light))
            glint = style.get("glint", 0.6) * abs(float(normal @ half_vector)) ** 40
            if coc[n] > 1.5:     # out of focus: a soft disc of equal area replaces the quad
                area = true_px * true_px * aspect * abs(float(normal @ camera.forward))
                radius = max(coc[n] / 2, 0.75)
                win, mask = capsule(w, h, screen[n], screen[n], radius, max(1.0, radius * 0.4))
                if win is None:
                    continue
                mask = mask * min(1.0, area / (math.pi * radius * radius))
            else:
                win, mask = polygon(w, h, corners)
                if win is None:
                    continue
            a = np.clip(mask * level, 0, 1)
            rgb = colour * shade + glint
            over[win] = over[win] * (1 - a[..., None]) + rgb * a[..., None]
            alpha[win] = alpha[win] * (1 - a) + a
            continue
        # dot and spark are light emitters or scatterers: additive
        diameter = max(true_px, coc[n], 1.5)          # never narrower than 1.5 px: stops twinkling
        coverage = min(1.0, (max(true_px, 1e-3) / diameter) ** 2)
        p1 = screen[n]
        p0 = p1
        if kind == "spark":
            t = min(0.999, s["age"][n] / s["life"][n]) * (len(SPARK_RAMP) - 1)
            k = int(t)
            colour = SPARK_RAMP[k] + (SPARK_RAMP[k + 1] - SPARK_RAMP[k]) * (t - k)
            width = max(true_px, coc[n], 1.2)
            if tail_depth[n] > 0.05:
                p0 = tail[n]
            length = float(np.hypot(*(p1 - p0)))
            # The same light spread over a longer, wider mark is dimmer per pixel.
            coverage = min(1.0, max(true_px, 0.6) / width) * width / (width + 0.15 * length)
            diameter = width
        radius = diameter / 2
        soft = 1.0 if kind == "spark" else max(1.0, radius * 0.5)
        win, mask = capsule(w, h, p0, p1, radius, soft)
        if win is None:
            continue
        add[win] += mask[..., None] * colour * (level * coverage)
    return over, alpha, add


def _blur(img, radius):
    """Three box blurs approximate a Gaussian; cumulative sums keep the cost flat in radius."""
    for _ in range(3):
        for axis in (0, 1):
            pad = [(radius + 1, radius) if i == axis else (0, 0) for i in range(img.ndim)]
            c = np.cumsum(np.pad(img, pad, mode="edge"), axis=axis)
            n = 2 * radius + 1
            upper = [slice(None)] * img.ndim
            lower = [slice(None)] * img.ndim
            upper[axis], lower[axis] = slice(n, None), slice(None, -n)
            img = (c[tuple(upper)] - c[tuple(lower)]) / n
    return img


def bloom(add, strength):
    h, w = add.shape[:2]
    small = add[: h // 4 * 4, : w // 4 * 4].reshape(h // 4, 4, w // 4, 4, 3).mean(axis=(1, 3))
    wide = _blur(small, max(1, h // 90))
    up = np.repeat(np.repeat(wide, 4, axis=0), 4, axis=1)
    up = np.pad(up, ((0, h - up.shape[0]), (0, w - up.shape[1]), (0, 0)), mode="edge")
    return add + _blur(up, 4) * strength   # radius 4 hides the 4 px blocks


def composite(over, alpha, add, settings) -> np.ndarray:
    """Background, then over-layer, then additive light; soft highlight shoulder; 8-bit sRGB."""
    background = srgb_to_linear(settings["background"])
    if settings["bloom"]:
        add = bloom(add, settings["bloom"])
    img = (background * (1 - alpha[..., None]) + over + add) * settings["exposure"]
    knee = 0.8
    img = np.where(img > knee, knee + (1 - knee) * (1 - np.exp(-(img - knee) / (1 - knee))), img)
    return (linear_to_srgb(img) * 255 + 0.5).astype(np.uint8)


def render_frames(preset, frames: list[int], width: int, height: int, seed: int | None = None):
    """Yield (frame, image array, simulator) for the requested frame numbers, in order."""
    sim = Simulator(preset, seed)
    camera = Camera(sim.cfg["camera"], width, height)
    settings = {**RENDER, **sim.cfg["render"]}
    wanted = set(frames)
    for frame in range(1, max(wanted) + 1):
        sim.step_frame()
        if frame in wanted:
            yield frame, composite(*draw_layers(sim, camera, settings), settings), sim


def write_passes(sim, camera, settings, folder: Path, frame: int) -> None:
    """One file per emitter: <name>.flake.NNNN.png (straight alpha) or <name>.add.NNNN.png (on black)."""
    for i, e in enumerate(sim.cfg["emitters"]):
        over, alpha, add = draw_layers(sim, camera, settings, only=i)
        if e["style"].get("kind") == "flake":
            straight = over / np.maximum(alpha, 1e-6)[..., None]
            rgba = np.dstack((linear_to_srgb(straight), alpha))
            Image.fromarray((rgba * 255 + 0.5).astype(np.uint8)).save(folder / f"{e['name']}.flake.{frame:04d}.png")
        else:
            img = (linear_to_srgb(add * settings["exposure"]) * 255 + 0.5).astype(np.uint8)
            Image.fromarray(img).save(folder / f"{e['name']}.add.{frame:04d}.png")


class Timeline:
    """Measures, per emitter, when it is visible and how much of a keep-clear rectangle it covers."""

    VISIBLE = 0.02     # linear light or alpha below this does not count as a mark

    def __init__(self, rect):
        x0, y0, x1, y1 = rect
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
            raise ValueError("--keep-clear needs x0,y0,x1,y1 as fractions with x0 < x1 and y0 < y1")
        self.rect, self.rows = rect, {}

    def add(self, sim, camera, settings, frame):
        w, h = camera.width, camera.height
        x0, y0, x1, y1 = self.rect
        window = (slice(int(y0 * h), math.ceil(y1 * h)), slice(int(x0 * w), math.ceil(x1 * w)))
        for i, e in enumerate(sim.cfg["emitters"]):
            _, alpha, light = draw_layers(sim, camera, settings, only=i)
            signal = np.maximum(alpha, light.max(axis=2) * settings["exposure"])
            marks = signal > self.VISIBLE
            self.rows.setdefault((i, e["name"]), []).append(
                (frame, float(signal.sum()), bool(marks.any()), float(marks[window].mean())))

    def report(self) -> dict:
        out = {}
        for (i, name), rows in self.rows.items():
            seen = [r[0] for r in rows if r[2]]
            after = [r[0] for r in rows if seen and r[0] > seen[-1]]
            worst = max(rows, key=lambda r: r[3])
            out[name if name not in out else f"{name}#{i}"] = {
                "first_frame": seen[0] if seen else None,
                "peak_frame": max(rows, key=lambda r: r[1])[0] if seen else None,
                "clear_frame": after[0] if after else None,      # None: still visible on the last frame
                "keep_clear_frames": sum(r[3] > 0 for r in rows),
                "keep_clear_worst": {"frame": worst[0], "covered": round(worst[3], 4)}}
        return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Render a particle preset with NumPy.")
    p.add_argument("preset", help="preset JSON file")
    p.add_argument("--out", required=True, help=".png (one frame), .webp or .gif (animation), or a folder")
    p.add_argument("--frames", type=int, default=48, help="last frame to simulate")
    p.add_argument("--frame", type=int, help="render only this frame (still)")
    p.add_argument("--every", type=int, default=1, help="keep every Nth frame")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=360)
    p.add_argument("--seed", type=int)
    p.add_argument("--quality", type=int, default=80, help="WebP quality")
    p.add_argument("--passes", action="store_true", help="folder output: also write one pass per emitter")
    p.add_argument("--keep-clear", metavar="X0,Y0,X1,Y1",
                   help="report each emitter's timing and its coverage of this rectangle (fractions, y down)")
    p.add_argument("--max-covered", type=float,
                   help="with --keep-clear: exit 1 if any emitter covers more than this fraction of it")
    a = p.parse_args(argv)
    if min(a.frames, a.every, a.width, a.height) < 1 or (a.frame is not None and a.frame < 1):
        p.error("frame numbers and sizes must be at least 1")
    if a.max_covered is not None and not a.keep_clear:
        p.error("--max-covered needs --keep-clear")
    out = Path(a.out)
    if out.suffix and out.suffix.lower() not in (".png", ".webp", ".gif"):
        p.error("--out must end in .png, .webp, .gif or be a folder")
    frames = [a.frame] if a.frame else list(range(a.every, a.frames + 1, a.every))
    if not frames:
        p.error("--every is larger than --frames: nothing to render")
    if out.suffix.lower() == ".png" and len(frames) > 1:
        frames = [frames[-1]]
    try:
        images, stats = [], []
        timeline = Timeline([float(v) for v in a.keep_clear.split(",")]) if a.keep_clear else None
        (out.parent if out.suffix else out).mkdir(parents=True, exist_ok=True)
        for frame, img, sim in render_frames(a.preset, frames, a.width, a.height, a.seed):
            stats.append(sim.count)
            if timeline:
                timeline.add(sim, Camera(sim.cfg["camera"], a.width, a.height),
                             {**RENDER, **sim.cfg["render"]}, frame)
            if not out.suffix:
                Image.fromarray(img).save(out / f"frame.{frame:04d}.png")
                if a.passes:
                    camera = Camera(sim.cfg["camera"], a.width, a.height)
                    write_passes(sim, camera, {**RENDER, **sim.cfg["render"]}, out, frame)
            else:
                images.append(Image.fromarray(img))
        if out.suffix.lower() == ".png":
            images[-1].save(out, optimize=True)
        elif out.suffix.lower() in (".webp", ".gif"):
            duration = round(1000 * a.every / sim.cfg["fps"])
            extra = {"quality": a.quality, "method": 4} if out.suffix.lower() == ".webp" else {}
            images[0].save(out, save_all=True, append_images=images[1:], duration=duration, loop=0, **extra)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as problem:
        print(f"particle_render: {problem}", file=sys.stderr)
        return 2
    result = {"out": out.name, "frames_written": len(frames), "peak_alive": max(stats),
              "width": a.width, "height": a.height}
    layers = timeline.report() if timeline else {}
    if timeline:
        result["keep_clear"] = timeline.rect
        result["layers"] = layers
    print(json.dumps(result))
    if a.max_covered is not None and any(v["keep_clear_worst"]["covered"] > a.max_covered for v in layers.values()):
        print("particle_render: keep-clear limit exceeded", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
