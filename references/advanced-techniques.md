# Advanced techniques

## Contents

- [Stateless particles](#stateless-particles)
- [Art direction of density and motion](#art-direction-of-density-and-motion)
- [Layering](#layering)
- [Scaling up](#scaling-up)
- [Motion blur beyond streaks](#motion-blur-beyond-streaks)

## Stateless particles

If position is a function of `(particle constants, time)`, any frame can be drawn on its own, in any order, on any worker, and nothing is uploaded per frame. Use it whenever the motion allows:

| Motion | Closed form |
|---|---|
| Ballistic with linear drag | `x0 + vt t + (v0 - vt) tau (1 - exp(-t/tau))` |
| Looping drift in a box | `fract(start + drift t / box)`, fade near the faces |
| Wobble | two or three sines with per-particle phase |
| Looping emitter | `age = mod(t + phase * life, life)`, respawn constants from `floor((t + phase * life) / life)` hashed with the id |

Collisions, interaction and integrated noise fields need state. Then either cache the simulation or step from frame 0 to the wanted frame, as `particle_core.mjs` `seek()` does. Video renderers that fetch frames out of order (for example Remotion) need one of these two; a running `requestAnimationFrame` loop will not do.

`scripts/points_layers.mjs` holds two tested closed-form layers.

## Art direction of density and motion

Treat the particle field as one more element in the composition.

- **One direction.** A layer reads as intentional when it has a dominant flow (rising, converging, falling). Random directions read as static.
- **Density gradient.** Densest near the action, thinning outwards; keep the product, type and faces in a clear zone. Mask the emitter, or modulate the potential so flow carries particles around the zone.
- **Power-law sizes.** `size = lo + (hi - lo) U^2` or `U^3`: many small, few large.
- **Contrast budget.** Only one layer should carry high contrast at a time. Dim the bed when the event layer fires.
- **Timing.** Events peak on an edit or sound hit, then decay. A constant emission rate through a 15 s spot becomes wallpaper.
- **Rest.** Give the end card a clean second: stop emitters early by the longest lifetime.
- **Speed ramp.** For slow motion, scale simulation time, not playback: step with `dt * scale` and keep the exposure at the output frame rate so streaks shorten with it.

## Layering

A shot usually needs three layers: a bed (motes, always on, low contrast), an event (sparks, confetti, on a hit) and a tail (slow settling pieces that carry to the cut). Give each its own emitter and random stream. `examples/advanced/hit_shot.json` is that structure.

## Scaling up

| Count | Method |
|---|---|
| up to about 10,000 | CPU simulation, `InstancedMesh`, one draw call |
| 10,000 to 100,000 | stateless shader points or quads; NumPy for offline (see timings in `compatibility.md`) |
| above 100,000 with state | GPU state: three.js `GPUComputationRenderer` (float textures, ping-pong) or WebGPU compute. Documented, not tested here |

With `GPUComputationRenderer`, keep position in one RGBA float texture and velocity in another, declare both as dependencies of each, call `init()` and treat a non-null return as fatal, call `compute()` once per fixed step, and sample `getCurrentRenderTarget(variable).texture` by a per-vertex UV. Results differ between GPUs, so it is not a route to identical frames on a render farm.

Overdraw, not vertex count, is usually the limit: `alive x pi/4 x size_px^2 / (width x height)` screens of blending. Above about 4, shrink sprites or render the layer at half resolution. `particle_budget.py` computes it.

## Motion blur beyond streaks

- Streaks (one stretched primitive per particle) are right for fast, small, emissive particles.
- For rotating flakes, render several sub-frame samples and average in linear light: simulate at `substeps`, draw at `n` evenly spaced times inside the shutter interval, divide by `n`. Eight samples are usually enough at 180 degrees; fewer shows stepping on fast flakes. This skill's renderer does not do it.
- In Blender, motion blur of particle instances is set on the scene (`render.use_motion_blur`).
