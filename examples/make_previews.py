#!/usr/bin/env python3
"""Regenerate the files in assets/previews/ from this repository's code.

    python examples/make_previews.py numpy
    python examples/make_previews.py threejs examples/intermediate/out     (after npm run capture)
    python examples/make_previews.py blender <folder holding confetti.png, sparks.png, sim_zone.png>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import particle_render  # noqa: E402

OUT = ROOT / "assets" / "previews"


def animate(images, path, duration):
    images[0].save(path, save_all=True, append_images=images[1:], duration=duration, loop=0,
                   quality=70, method=6)


def numpy_previews():
    for name, preset, frames, every in (
            ("sparks_burst", ROOT / "templates" / "sparks_burst.json", 56, 2),
            ("dust_motes", ROOT / "templates" / "dust_motes.json", 72, 3),
            ("hit_shot", ROOT / "examples" / "advanced" / "hit_shot.json", 96, 3)):
        particle_render.main([str(preset), "--frames", str(frames), "--every", str(every), "--width", "480",
                              "--height", "270", "--quality", "70", "--out", str(OUT / f"{name}.webp")])
    sheet = Image.new("RGB", (960, 810))
    frames = [20, 24, 28, 44, 60, 84]
    shot = ROOT / "examples" / "advanced" / "hit_shot.json"
    for n, (frame, array, _) in enumerate(particle_render.render_frames(shot, frames, 480, 270)):
        tile = Image.fromarray(array)
        ImageDraw.Draw(tile).text((8, 6), f"frame {frame}", fill=(200, 200, 200))
        sheet.paste(tile, ((n % 2) * 480, (n // 2) * 270))
    sheet.save(OUT / "hit_shot_sheet.webp", quality=86, method=6)


def main(argv=None):
    p = argparse.ArgumentParser(description="Regenerate preview images.")
    p.add_argument("what", choices=("numpy", "threejs", "blender"))
    p.add_argument("folder", nargs="?", help="input frames for threejs or blender")
    a = p.parse_args(argv)
    if a.what != "numpy" and not a.folder:
        p.error(f"{a.what} needs the input folder")
    OUT.mkdir(parents=True, exist_ok=True)
    if a.what == "numpy":
        numpy_previews()
    elif a.what == "threejs":
        files = sorted(Path(a.folder).glob("frame.*.png"))
        if not files:
            p.error("no frame.*.png in that folder")
        images = [Image.open(f).convert("RGB").resize((480, 270), Image.LANCZOS) for f in files]
        animate(images, OUT / "threejs_confetti.webp", 100)
    else:
        for name in ("confetti", "sparks", "sim_zone"):
            image = Image.open(Path(a.folder) / f"{name}.png").convert("RGB")
            image.resize((800, 450), Image.LANCZOS).save(OUT / f"blender_{name}.webp", quality=86, method=6)


if __name__ == "__main__":
    main()
