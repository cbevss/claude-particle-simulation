# Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Different result every run | unseeded random, variable timestep, clock read inside the simulation | seeded generator per emitter, fixed `dt` |
| Concentric shells or beads behind an emitter | all births at the step start; emitter jumps per step | random birth lead time; interpolate the emitter path |
| Particles collect in lines and pools | noise used directly as velocity | curl of a potential |
| Flow pushes particles through the floor | velocity field ignores the boundary | ramp the tangential potential near the plane (`curl.floor`) |
| Particles explode or reverse under drag | explicit drag with `dt g abs(w) / v_t^2 > 1` | implicit or exponential drag solve |
| Bounces grow higher | explicit Euler | semi-implicit Euler |
| Particles tunnel through thin geometry | travel per substep exceeds thickness | more substeps or a swept test (`particle_budget.py`) |
| Burst appears one frame late | `time = frame / fps` | `time = (frame - 1) / fps` |
| Wind has no effect | the emitter has no drag | give it a drag model |
| Settled particles jitter | bounce velocity never reaches zero | rest speed threshold |
| Twinkling, crawling dots | sub-pixel size | 1.5 px minimum with alpha scaled by area |
| Bokeh discs brighter than the sharp dots | no energy compensation | alpha times `(true / drawn)^2` |
| Looks like noise on the lens | motes everywhere at equal brightness | light them with a beam, vary depth and size |
| Confetti looks like coloured dots | camera-facing, or too small | rotating two-sided quads, at least 8 to 10 px on screen |
| Cannon confetti stops 10 cm from the nozzle | lone-flake drag from birth | `launch_terminal_speed` and `launch_time` |
| Sparks look like rice | constant length and colour | streak length from velocity, colour and brightness by age |
| Dark halos around composited sparks | additive element rendered with alpha and composited "over" | render on black, add |
| Banding in the glow | 8-bit gradients | composite in 16-bit or float, dither or add grain at the end |
| Blender particles far too fast at 60 fps | particle clock is 0.04 s per frame | `timestep = 1 / fps` |
| Blender simulation zone nearly empty on a late frame | frames were skipped | step all frames or bake |
| Blender collision looks dead | `damping_factor` is one minus restitution, so 0.5 keeps a quarter of the height | `damping_factor = 1 - e` |
| three.js particles vanish when the camera turns | stale or zero bounding sphere | `frustumCulled = false` or recompute bounds |
| three.js shader `transformed undeclared` | built-in chunk names used in a `ShaderMaterial` without their chunk | pass your own local position |
| `npm run capture` cannot find Chrome | no Chrome for `channel: "chrome"` | `node capture.mjs --channel msedge` |
| `unknown emitter keys`, `unknown style keys` | typo in a preset; the key is `colour`, not `color` | keys are listed in `templates/preset.schema.json` |
