# Basic: simulate and render one preset

Demonstrates: a seeded emitter, a burst, quadratic drag, a floor bounce and shutter streaks.

Run from the repository root:

```bash
python scripts/particle_sim.py templates/sparks_burst.json --frames 48 --report
python scripts/particle_render.py templates/sparks_burst.json --frames 48 --out out/sparks.webp
```

Expected: the report shows `"emitted": 1210`, `"peak_alive": 653`, `"final_alive": 251` and a `digest` that is the same on every run; the render writes a 640x360, 48-frame animation. Numbers can differ by platform (see `references/compatibility.md`).

Then change `--seed`, or `rate` and `spread_deg` in a copy of the preset, and compare.

Status: Tested (Python 3.13, NumPy 2.5.5, Pillow 13.0.0).
