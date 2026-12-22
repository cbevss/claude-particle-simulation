---
name: particle-simulation
description: "Design and simulate particle systems: sparks, dust, confetti, embers, curl noise, drag, collisions; NumPy, three.js instancing and points, Blender particles and simulation zones. Use when particles look like noise, explode, jitter, clump, differ per render or need an exact frame. Not for smoke or liquid (fluid-simulation), fracture (destruction-simulation), cloth (blender-physics-simulation) or non-particle effects (procedural-vfx)."
license: MIT
compatibility: "Python 3.11+ with NumPy and Pillow for the simulator and renderer (tested 3.13); Node.js and three 0.188 for the web code; Blender 5.3 for the Blender scripts. The guidance needs nothing."
metadata:
  author: cbevss
  version: "1.0.0"
  collection: cinematic-production-skills
  category: vfx
---

# Particle simulation

Build particle layers that have a purpose in the frame and behave the same on every render. Core principle: **fix the timestep and the seed, set physics by terminal speed, then art-direct density, direction and light.**

## Settle first

Inspect the project: renderer (three.js, Blender, video framework, compositor), frame rate, resolution, shutter angle, whether frames render out of order, and what the particles must not cover. Ask only what you cannot find: what should the particles say, on which frame do they peak, and by which frame must they be gone?

## Choose the approach

| Need | Use | Avoid |
|---|---|---|
| Previsualisation or a rendered element without a 3D app | `particle_sim.py` + `particle_render.py` | hand-keyframing dots |
| Lit, rotating pieces on the web | `InstancedMesh`, fixed-step core | one `Mesh` per particle |
| Thousands of soft dots, any frame on demand | `Points` with closed-form shader motion | re-uploading positions each frame |
| Out-of-order rendering with collisions or noise | `seek()` from frame 0, or a cache | a free-running animation loop |
| Objects emitted and falling in a 3D scene | Blender particle system | keyframes |
| Custom forces or per-particle logic in Blender | simulation zone | the particle system |
| Liquid, smoke, fire | `fluid-simulation` | particles pretending |

## Workflow

1. **Brief** (`templates/particle_brief.md`). Exit: purpose, peak frame, clear frame and keep-clear area are written down.
2. **Budget**: `particle_budget.py`. Exit: count, overdraw and substeps within limits.
3. **Block motion** at 10 to 20 per cent of the count. Exit: direction and timing read at playback speed.
4. **Physics**: terminal speed, lifetime, forces, colliders. Exit: same digest on two runs; nothing tunnels.
5. **Look**: three size classes, motivated light, defocus, shutter streaks. Exit: smallest mark at least 1.5 px.
6. **Verify frames**: births, peak, last particle; seek back to a frame and compare; run `particle_render.py --keep-clear` over the product or type rectangle. Exit: identical frames, `peak_frame` and `clear_frame` as briefed, zone clear.
7. **Deliver** layers separately (light on black to add; matter with alpha to lay over). Exit: seed and preset recorded.

## Rules and reasons

- Fixed `dt`, semi-implicit Euler (velocity, then position). Explicit Euler turned a 1 m elastic bounce into 9 m within 20 s at 24 fps.
- Solve drag exponentially (linear) or implicitly (quadratic); explicit drag reverses light particles.
- One seeded stream per emitter; draw attributes once at birth; never `Math.random()` in a render.
- Terminal speed is the art-direction control: 10 um dust 3 mm/s, paper about 1 m/s, stylised sparks 4 to 11 m/s.
- Dust is carried by air: gravity near 0, weak curl field.
- Turbulence must be curl of a potential. Mask the potential, not the velocity, or particles clump.
- A burst first visible on frame `f` has `time = (f - 1) / fps`. To clear the frame by `f`, end emission at `f / fps - longest life`.
- Embers and other buoyant bits: `gravity_scale` -1 with linear drag; terminal speed is then the rise speed.
- Spread births within the step and interpolate moving emitters, or shells and beads appear.
- Streak length is `speed x angle/360 / fps`. Widened or blurred particles get dimmer by the area ratio.
- Confetti needs rotation and two sides. A cannon also needs low drag at launch (`launch_terminal_speed`, `launch_time`), otherwise flakes stop within centimetres.
- Blender: set particle `timestep = 1/fps` (the default 0.04 s ignores scene fps); step or bake simulation zones, never jump to a late frame.
- Blender drag is `drag x size^2 x v^2 / mass`; compute `size = sqrt(mass g / drag) / v_t`. Collision `damping_factor = 1 - restitution`.
- Photosensitivity: no more than three large bright flashes in one second.

## Failure, cause, fix

| Failure | Cause | Fix |
|---|---|---|
| Looks like lens dirt or TV noise | equal brightness, one size, no light source | beam mask, power-law sizes, depth of field |
| Twinkling | sub-pixel marks | 1.5 px minimum, alpha by area |
| Differs between renders | clock or unseeded random | fixed step, seeded streams |
| Clumps and lines | raw noise as velocity | curl noise |
| Passes through the floor | velocity ignores boundary or step too large | collider, `curl.floor`, substeps |
| Settled pieces buzz | no rest threshold | rest speed |
| three.js instances disappear | stale bounds | `frustumCulled = false` or recompute |

## Acceptance criteria

- Two runs give the same digest; a re-sought web frame is byte-identical.
- Curl field relative divergence at most 1e-4.
- No mark under 1.5 px; blended coverage under 4 screens.
- `peak_frame` and `clear_frame` match the brief.
- Every layer in front of product, type or faces reports `keep_clear_worst` 0, or the overlap is a stated choice with a frame range.

## Scripts

```bash
python "${CLAUDE_SKILL_DIR}/scripts/particle_sim.py" preset.json --frames 96 --report --cache out/cache.npz
python "${CLAUDE_SKILL_DIR}/scripts/particle_render.py" preset.json --frames 96 --out out/seq --passes --keep-clear 0.4,0.3,0.6,0.9
python "${CLAUDE_SKILL_DIR}/scripts/particle_budget.py" --rate 400 --life 1.5 --size-px 6 --fps 30 --speed 6 --substeps 3
python "${CLAUDE_SKILL_DIR}/scripts/curl_noise.py" --strength 0.35 --scale 0.6 --octaves 2
python "${CLAUDE_SKILL_DIR}/scripts/particle_math.py" --gsm 120
blender -b -t 4 --factory-startup --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_particles.py" -- --preset confetti --frames 72 --still confetti.png
blender -b -t 4 --factory-startup --python-exit-code 1 --python "${CLAUDE_SKILL_DIR}/scripts/blender_sim_zone.py" -- --frames 36 --still sparks.png --report sim.json
```

JavaScript modules to copy into a web project: `scripts/particle_core.mjs` (fixed-step, `seek(frame)`), `scripts/points_layers.mjs` (closed-form motes and burst), `scripts/curl_noise.mjs` (matches the Python field).

The simulator is Y up, Blender is Z up; Blender scripts carry their own presets. The renderer composites sprites in depth order and draws each pass without occlusion from other passes.

## Read when

| File | Open it when |
|---|---|
| `references/fundamentals.md` | choosing integrator, drag, curl, emission or blur formulas |
| `references/workflows.md` | building dust, sparks, embers, confetti, gathering shapes or composite elements |
| `references/advanced-techniques.md` | stateless motion, art direction, layering, large counts |
| `references/threejs.md` | writing instanced or point particles for the web |
| `references/blender.md` | using Blender particles or simulation zones |
| `references/troubleshooting.md` | something looks or behaves wrong |
| `references/quality-control.md` | before sign-off |
| `references/compatibility.md` | before promising a version or platform |
| `references/sources.md` | checking where a claim comes from |
| `templates/preset.schema.json` | writing a preset |
| `templates/sparks_burst.json`, `templates/confetti_drop.json`, `templates/dust_motes.json`, `templates/embers_rise.json` | starting a preset |
| `examples/basic/README.md` | first run |
| `examples/intermediate/README.md` | web capture pipeline |
| `examples/advanced/README.md` | layered shot, passes, FFmpeg and Blender |

## Related skills

- `fluid-simulation`: smoke, fire, liquid. `destruction-simulation`: fracture and debris. `blender-physics-simulation`: cloth and rigid bodies.
- `procedural-vfx`: non-particle effects. `blender-geometry-nodes`: node authoring in depth. `cinematic-logo-reveals`: reveal design.

If a neighbour is not installed, say where the boundary is and continue with the basics.
