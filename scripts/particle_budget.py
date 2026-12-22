#!/usr/bin/env python3
"""Size a particle system before building it: live count, memory, upload rate, overdraw, streaks.

    python particle_budget.py --rate 400 --life 1.5 --size-px 6 --fps 60 --resolution 1920x1080
    python particle_budget.py --burst 5000 --life 4 --size-px 12 --speed 8 --collider-thickness 0.02
    python particle_budget.py --preset ../templates/sparks_burst.json --size-px 4

Live count of a steady emitter is rate x mean life (Little's law). Exit code 1 means a limit
given with --max-overdraw, --max-upload-mbs or --max-alive was exceeded.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from particle_math import streak_length  # noqa: E402

POINT_SIZE_SAFE = 64  # px. WebGL only guarantees 1; most hardware allows far more but not unlimited.


def preset_load(path: str) -> tuple[float, int]:
    """Peak steady-state count and total burst count of a preset (upper bound)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    steady, burst = 0.0, 0
    for e in data["emitters"]:
        life = e.get("life", [1, 1])
        longest = life if isinstance(life, (int, float)) else life[1]
        window = longest if e.get("end") is None else min(longest, e["end"] - e.get("start", 0))
        steady += e.get("rate", 0) * window
        burst += sum(b["count"] for b in e.get("bursts", []))
    return steady, burst


def budget(alive: int, size_px: float, width: int, height: int, fps: float, *,
           bytes_per_instance: int = 64, coverage: float = math.pi / 4, speed: float = 0.0,
           shutter: float = 180.0, substeps: int = 1, collider_thickness: float | None = None,
           gpu_state_bytes: int = 16, gpu_textures: int = 2) -> dict:
    """bytes_per_instance 64 is a three.js instance matrix; add 12 for instanceColor."""
    covered = alive * coverage * size_px * size_px
    side = math.ceil(math.sqrt(max(alive, 1)))
    report = {
        "alive": alive,
        "draw_calls_instanced": 1,
        "overdraw_screens": covered / (width * height),
        "cpu_upload_mb_per_s": alive * bytes_per_instance * fps / 1e6,
        "cpu_state_mb": alive * 64 / 1e6,
        # ping-pong: two render targets per state texture, RGBA32F = 16 bytes per texel
        "gpu_state_texture": f"{side}x{side}",
        "gpu_state_mb": side * side * gpu_state_bytes * gpu_textures * 2 / 1e6,
        "notes": [],
    }
    notes = report["notes"]
    if speed > 0:
        travel = speed / (fps * substeps)
        report["travel_per_substep_m"] = travel
        report["streak_length_m"] = streak_length(speed, fps, shutter)
        if collider_thickness and travel > collider_thickness:
            need = math.ceil(speed / (fps * collider_thickness))
            report["substeps_needed"] = need
            notes.append(f"particles move {travel:.3f} m per substep, more than the collider is thick: "
                         f"use at least {need} substeps or a swept test")
    if size_px > POINT_SIZE_SAFE:
        notes.append("point sprites this large risk clamping at ALIASED_POINT_SIZE_RANGE: use instanced quads")
    if size_px < 1.5:
        notes.append("sub-pixel particles twinkle: draw at least 1.5 px wide and scale alpha by the area ratio")
    if report["overdraw_screens"] > 4:
        notes.append("more than 4 full screens of blending per frame: shrink sprites, cut count, "
                     "or render the particle layer at half resolution")
    if report["cpu_upload_mb_per_s"] > 500:
        notes.append("CPU-to-GPU upload is heavy: move motion into a shader (closed form) or state textures")
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Particle budget: count, memory, upload, overdraw, substeps.")
    p.add_argument("--rate", type=float, default=0.0, help="particles per second")
    p.add_argument("--burst", type=int, default=0, help="particles emitted at once")
    p.add_argument("--life", type=float, help="mean lifetime in seconds (needed with --rate)")
    p.add_argument("--preset", help="take counts from a preset instead")
    p.add_argument("--size-px", type=float, default=8.0, help="typical on-screen diameter in pixels")
    p.add_argument("--resolution", default="1920x1080")
    p.add_argument("--fps", type=float, default=30.0)
    p.add_argument("--bytes-per-instance", type=int, default=64)
    p.add_argument("--speed", type=float, default=0.0, help="fastest particle, m/s")
    p.add_argument("--shutter", type=float, default=180.0, help="shutter angle in degrees")
    p.add_argument("--substeps", type=int, default=1)
    p.add_argument("--collider-thickness", type=float, help="thinnest collider, m")
    p.add_argument("--max-alive", type=int)
    p.add_argument("--max-overdraw", type=float)
    p.add_argument("--max-upload-mbs", type=float)
    a = p.parse_args(argv)
    try:
        width, height = (int(v) for v in a.resolution.lower().split("x"))
        if a.preset:
            steady, burst = preset_load(a.preset)
        else:
            if a.rate and not a.life:
                p.error("--rate needs --life")
            steady, burst = a.rate * (a.life or 0), a.burst
    except (OSError, ValueError, KeyError) as problem:
        print(f"particle_budget: {problem}", file=sys.stderr)
        return 2
    alive = math.ceil(steady) + burst
    if alive <= 0 or width <= 0 or height <= 0:
        p.error("give --rate and --life, --burst, or --preset; resolution must be positive")
    report = budget(alive, a.size_px, width, height, a.fps, bytes_per_instance=a.bytes_per_instance,
                    speed=a.speed, shutter=a.shutter, substeps=a.substeps,
                    collider_thickness=a.collider_thickness)
    over = [name for name, value, limit in (
        ("alive", alive, a.max_alive), ("overdraw_screens", report["overdraw_screens"], a.max_overdraw),
        ("cpu_upload_mb_per_s", report["cpu_upload_mb_per_s"], a.max_upload_mbs))
        if limit is not None and value > limit]
    report["over_limit"] = over
    print(json.dumps({k: round(v, 4) if isinstance(v, float) else v for k, v in report.items()}, indent=2))
    return 1 if over else 0


if __name__ == "__main__":
    raise SystemExit(main())
