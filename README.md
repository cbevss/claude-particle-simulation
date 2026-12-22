<p align="center">
  <img src="assets/banner.svg" alt="Particle Simulation: Particles with direction: dust, sparks, confetti and motes" width="100%">
</p>

# Particle Simulation

> Claude can design, simulate and render particle layers that repeat exactly and serve the shot, in NumPy, three.js and Blender.

[![Validate](https://github.com/cbevss/claude-particle-simulation/actions/workflows/validate.yml/badge.svg)](https://github.com/cbevss/claude-particle-simulation/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/cbevss/claude-particle-simulation?sort=semver)](https://github.com/cbevss/claude-particle-simulation/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-compatible-informational)](https://agentskills.io)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-8A63D2)](https://code.claude.com/docs/en/skills)

A particle effect usually fails in one of two ways: it behaves differently every time it renders, or it behaves reliably and reads as noise. This skill addresses both. It gives Claude fixed-step, seeded simulation with numbers for drag, turbulence, timing and lens behaviour, and rules for deciding where particles go and when they stop.

![A spark jet and an impact burst, streaked by a 180 degree shutter and bouncing on a floor](assets/previews/sparks_burst.webp)

`templates/sparks_burst.json` rendered by `scripts/particle_render.py` (NumPy 2.5.5, Pillow 13.0.0), frames 2 to 56 at 24 fps, every second frame.

## What it does

- Simulates emitters, lifetimes, gravity, wind, linear and quadratic drag, curl noise and plane or sphere collisions with a deterministic NumPy simulator.
- Renders stills, sequences and animated WebP with defocus, shutter streaks, spinning flakes and one pass per emitter.
- Reports, per emitter, the first, peak and clear frame and how much of a keep-clear rectangle is covered.
- Provides curl noise in Python and JavaScript that agree to 1e-9, with a divergence check.
- Builds three.js particles: a fixed-step instanced core that can seek to any frame, and shader layers that are a function of time.
- Sets up Blender 5.3 particle systems and Geometry Nodes simulation zones from the command line.
- Sizes a system before it is built: live count, memory, upload rate, overdraw and substeps.

## Use cases

- Dust in a light shaft behind a product, spark bursts on an impact, confetti or gold flakes on an end card.
- A web hero animation that must export to video with identical frames.
- Diagnosing particles that explode, tunnel, clump, twinkle or differ between renders.
- Producing additive and alpha elements for a compositor.

## Install

Requires [Claude Code](https://code.claude.com/docs/en/setup). The commands use the [`skills` CLI](https://github.com/vercel-labs/skills), which needs Node.js 22.20 or newer.

Every project on this machine:

```bash
npx skills add cbevss/claude-particle-simulation --agent claude-code --global --yes
```

One project (run in the project root):

```bash
npx skills add cbevss/claude-particle-simulation --agent claude-code --yes
```

Without Node.js, clone the repository into your skills folder under the skill's name:

```bash
git clone https://github.com/cbevss/claude-particle-simulation.git ~/.claude/skills/particle-simulation
```

On Windows PowerShell use `git clone https://github.com/cbevss/claude-particle-simulation.git "$HOME\.claude\skills\particle-simulation"`. For a single project, clone into `.claude/skills/particle-simulation` inside it.

Start a new Claude Code session, or run `/reload-skills`, then type `/particle-simulation`.

To update: `npx skills update particle-simulation --global`. To remove: `npx skills remove particle-simulation --global --agent claude-code`.

To install the whole collection, see [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Use

Claude loads the skill from its description when a task involves particles, or you can call it: `/particle-simulation <task>`.

```text
Add dust motes in a light shaft behind the bottle. They must not cross the label.
Put a spark burst on the lid closing at frame 41 and have it cleared by frame 70.
My three.js confetti looks different in every exported video. Make it frame-accurate.
These Blender particles fall much too fast at 60 fps. Why?
Write a simulation zone that emits embers and curls them upwards from this mesh.
How many sparks can I afford at 1080p30 in the browser before overdraw hurts?
The gold flakes read as coloured noise. Art-direct them.
```

## Example output

A layered shot, `examples/advanced/hit_shot.json`: motes as the bed, sparks on frame 24, gold flakes as the tail. The flakes stay out of the central product zone; the motes are meant to sit behind the product.

![Six frames of the layered shot: motes, the spark burst, its decay and the flakes arriving](assets/previews/hit_shot_sheet.webp)

Frames 20, 24, 28, 44, 60 and 84, produced by `examples/make_previews.py numpy` (NumPy 2.5.5, Pillow 13.0.0).

![Confetti cannons, a glitter burst and drifting motes in three.js](assets/previews/threejs_confetti.webp)

`examples/intermediate/` captured in headless Chrome with three 0.188.0 (SwiftShader).

| Blender particle system, confetti | Blender particle system, sparks | Blender simulation zone |
|---|---|---|
| ![Coloured flakes falling to a dark floor](assets/previews/blender_confetti.webp) | ![Spark streaks arcing and bouncing](assets/previews/blender_sparks.webp) | ![Glowing sparks reflected in a floor](assets/previews/blender_sim_zone.webp) |

Rendered by `scripts/blender_particles.py` and `scripts/blender_sim_zone.py` with Blender 5.3.1, Cycles on CPU.

Also in `assets/previews/`: `dust_motes.webp` and `hit_shot.webp`.

The simulator's report for the spark preset (48 frames, counts omitted):

```json
{"preset": "sparks_burst", "seed": 11, "frames": 48, "emitted": 1210, "peak_alive": 653, "final_alive": 251}
```

## Compatibility

| Item | Status |
|---|---|
| Python tools, Python 3.13, NumPy 2.5.5, Pillow 13.0.0 | Tested |
| JavaScript modules, Node.js 26.15.1 | Tested |
| three 0.188.0, headless Chrome with SwiftShader | Tested |
| Blender 5.3.1 scripts | Tested |
| Live browser mode, headless only | Tested |
| Blender 4.x, hardware GPUs, other browsers, GPU compute | Documented, not tested |

Full matrix in [references/compatibility.md](references/compatibility.md).

## Requirements

To use the guidance: nothing beyond Claude Code.

To run the scripts:

- Python 3.11 or newer with `numpy` and `pillow` (tested on 3.13).
- For the web example: Node.js 20 or newer (tested on 26.15.1), Google Chrome or Edge, and `npm install` inside `examples/intermediate/`.
- For Blender scripts: Blender 5.3.
- FFmpeg only for the compositing example.

## Repository structure

```text
SKILL.md                     working instructions for Claude
references/                  formulas, workflows, three.js, Blender, QC, sources
scripts/
  particle_sim.py            deterministic simulator
  particle_render.py         NumPy renderer
  particle_budget.py         count, memory, overdraw, substeps
  particle_math.py           shared formulas
  curl_noise.py / .mjs       divergence-free noise
  particle_core.mjs          fixed-step browser core
  points_layers.mjs          stateless GPU layers
  blender_particles.py       particle system setup, bake, render
  blender_sim_zone.py        simulation zone setup and render
  validate.py                repository checks
templates/                   presets, JSON schema, particle brief
examples/                    basic, intermediate, advanced, make_previews.py
tests/                       pytest suite
assets/previews/             output of this code
```

## Testing and validation

The tests cover known values for the formulas, the noise gradient and divergence, Python and JavaScript agreement, seeded reproducibility, semi-implicit against explicit energy behaviour, drag terminal speed and stability, collisions, preset validation against the schema, the renderer, its keep-clear timeline and the command-line tools.

```bash
python -m pip install -r tests/requirements.txt
python scripts/validate.py
python -m pytest tests -q
```

The Blender tests need `blender` on PATH, or `BLENDER_CMD` set to a command that runs it in background mode; otherwise they skip. The two Node.js tests skip without Node.js.

Local result on Windows 11 with Blender 5.3.1 and Node.js 26.15.1: 63 tests passed, none failed or skipped, with `BLENDER_CMD` set; without Blender the 2 Blender tests skip. The GitHub Actions job runs the validator and the tests on Ubuntu without Blender.

Not tested: Linux and macOS locally, Blender 4.x, hardware GPU rendering of the web example, its live mode on a real display, and simulation zone baking to disk.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Blender particles too fast or slow | set particle `timestep` to `1 / fps` |
| Simulation zone almost empty on a late frame | step every frame or bake first |
| Capture cannot launch a browser | install Chrome or pass `--channel msedge` |
| `unknown preset keys`, `unknown emitter keys` or `unknown style keys` | check spelling (`colour`, not `color`) against `templates/preset.schema.json` |
| Confetti stops just above the cannon | add `launch_terminal_speed` and `launch_time` |

More in [references/troubleshooting.md](references/troubleshooting.md).

## FAQ

**Why not just use `Math.random()` in a `requestAnimationFrame` loop?** It cannot be seeded and frame time varies, so no frame can be reproduced.

**Do the Python and JavaScript sides give the same picture?** Only the curl noise is shared exactly. The JavaScript core is a smaller simulator for flakes.

**How do I know the product stays visible?** Pass its rectangle to `particle_render.py --keep-clear`; add `--max-covered 0` to make the command fail when a layer crosses it.

**Is this a physics solver?** No. Terminal speeds and turbulence are physically grounded; particles do not push each other or the air.

**Can it emit from a logo?** The gathering recipe in `references/workflows.md` describes it; it is not implemented.

## Known limitations

- No particle-to-particle interaction, flocking or two-way fluid coupling.
- Colliders are planes and spheres.
- Streaks follow the shutter; persistent ribbon trails are not implemented.
- Flake aerodynamics (tumbling lift, side-slip) are imitated with spin and curl noise.
- The NumPy renderer is for previsualisation and simple elements: no lighting beyond a flake term and no occlusion between passes.
- The Blender scripts have fixed presets and do not read the JSON presets.

## Related skills

- [fluid-simulation](https://github.com/cbevss/claude-fluid-simulation): smoke, fire and liquid.
- [destruction-simulation](https://github.com/cbevss/claude-destruction-simulation): fracture and rigid debris.
- [blender-physics-simulation](https://github.com/cbevss/claude-blender-physics-simulation): cloth and rigid bodies.
- [procedural-vfx](https://github.com/cbevss/claude-procedural-vfx): effects that are not particle systems.
- [blender-geometry-nodes](https://github.com/cbevss/claude-blender-geometry-nodes): node group authoring.
- [cinematic-logo-reveals](https://github.com/cbevss/claude-cinematic-logo-reveals): logo reveal design.

Collection hub: [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Contributing

Corrections with a source and reproducible reports are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

If this skill saves you time, a star helps other people find it.

## License

[MIT](LICENSE)
