# Blender particles and simulation zones

Everything marked "measured" was observed in Blender 5.3.1 in background mode on Windows.

## Contents

- [Which system](#which-system)
- [Particle system traps](#particle-system-traps)
- [Setting up from Python](#setting-up-from-python)
- [Simulation zones](#simulation-zones)
- [Rendering](#rendering)

## Which system

| Need | Use |
|---|---|
| Emit, fall, bounce, instance objects, force fields, quick bake | particle system (`blender_particles.py`) |
| Custom forces, per-particle logic, curl flow, procedural control, exported attributes | Geometry Nodes simulation zone (`blender_sim_zone.py`) |
| Scatter with no time evolution | plain Geometry Nodes, no simulation (`blender-geometry-nodes`) |

## Particle system traps

| Behaviour (measured) | Consequence | Do |
|---|---|---|
| `settings.timestep` defaults to 0.04 s per frame whatever `scene.render.fps` is | at 60 fps particles run 2.4 times faster than real time | set `timestep = 1 / fps` |
| Drag: acceleration = `-drag_factor x particle_size^2 x |v| v / mass` | the same drag value gives different speeds for different sizes and masses | derive from terminal speed: `size = sqrt(mass g / drag) / v_t` |
| `particle_size` also scales the instanced object | a physics-driven size blows up the instances | model the instance at `wanted / particle_size` |
| `damping` multiplies velocity by `1 - 25 x damping x timestep / (subframes + 1)` on each substep (per-frame factor at damping 0.2: 0.80 at the default 0.04 s, 0.79 at 1/24 s, 0.92 at 1/60 s) | the value is tuned to the 0.04 s default, so it means something else after `timestep` is corrected; subframes shift it slightly | prefer drag; if damping is used, set `timestep` first |
| Collision `damping_factor` d gives restitution `1 - d` (rebound height `(1 - d)^2`) | 0.5 already looks almost dead | `damping_factor = 1 - e` |
| `integrator`: in free fall Midpoint (default) and RK4 matched the analytic drop, Euler fell short and Verlet overshot by 4.2 per cent over 1 s at 24 fps, 1 per cent with 3 subframes | first-order error scales with the substep | keep Midpoint; add subframes for fast particles |
| Same seed and settings gave identical positions in two runs | reproducible on one machine | set `particle_system.seed` |

The manual notes that Euler gains energy without damping (bouncing particles climb).

## Setting up from Python

Core calls, all verified:

```python
emitter.modifiers.new("particles", "PARTICLE_SYSTEM")
psys = emitter.particle_systems[0]
psys.seed = 7
s = psys.settings
s.count, s.frame_start, s.frame_end, s.lifetime = 900, 1, 30, 240
s.emit_from, s.normal_factor, s.object_align_factor = "FACE", 0.0, (0.0, 0.0, -0.4)
s.physics_type, s.integrator, s.timestep, s.subframes = "NEWTON", "MIDPOINT", 1 / 24, 2
s.render_type, s.instance_object = "OBJECT", piece
s.use_rotations, s.angular_velocity_mode, s.angular_velocity_factor = True, "RAND", 7.0
psys.point_cache.frame_start, psys.point_cache.frame_end = 1, 72
bpy.ops.ptcache.bake_all(bake=True)        # works in background mode
```

Read results from the evaluated object, not the original: `emitter.evaluated_get(depsgraph).particle_systems[0].particles` with `location`, `velocity`, `alive_state`.

The point cache defaults to 250 frames; set it to the shot length or baking wastes time. After changing settings, free the bake (`bpy.ops.ptcache.free_bake_all()`) before expecting a new result.

Force fields: `bpy.ops.object.effector_add(type="TURBULENCE" | "WIND" | "VORTEX")`, then `object.field.strength`, `size`, `seed`. With particle mass 1 they behave as accelerations.

## Simulation zones

```python
zone_in = nodes.new("GeometryNodeSimulationInput")
zone_out = nodes.new("GeometryNodeSimulationOutput")
zone_in.pair_with_output(zone_out)                       # required, returns True
dt = zone_in.outputs["Delta Time"]
# extra state: zone_out.state_items.new("FLOAT", "name"); Geometry exists by default
```

Rules, each found by running it:

- **A frame is computed from the previous one.** Stepping frames 1 to 36 in the bundled scene left 333 points; jumping from frame 1 straight to 36 left 48 (two steps). Never render a late frame from an unbaked file; step every frame or bake first.
- Delta Time is the frame duration; multiply every rate by it so a frame-rate change does not change the motion.
- To put births inside the step, pull each new point back by `velocity x random(0, dt)` before the step moves it. Pushing it forwards leaves a gap at the nozzle.
- Give each point a stable id (`frame x per_frame + index`) and use it as the `ID` of every Random Value node.
- Store velocity, age and life as named point attributes; they persist in the state geometry.
- Curl wind: sample the Noise Texture colour at six offsets and take central differences. The colour output supplies the three potential components. The curl of that colour at Scale 1, Detail 0 has an RMS length of 0.84 (measured over 20,000 points), so multiply by `speed / 0.84` to get a wind of a known speed.
- Delete expired points inside the zone or the state grows for ever.
- Count results through `object.evaluated_get(graph).evaluated_geometry()`: `pointcloud` for points, `instances_pointcloud()` for instances.

Baking to disk (`bpy.ops.object.simulation_nodes_cache_bake`, needs a saved file) exists in 5.3.1 but was not run here. The bundled script renders in the same process that stepped the frames.

## Rendering

- Instanced particles render in Cycles in background mode; hide the emitter with `object.show_instancer_for_render = False`.
- Sparks: emission only, black base colour. One flat emission colour reads as matchsticks. Store a point attribute that falls from 1 to 0 over the life, read it with an Attribute node (`attribute_type = "INSTANCER"`) and ramp both colour and strength; the bundled zone runs from 7 down to 0.4.
- Flakes: moderately rough, partly metallic, lit by a key and a rim light so some catch a glint.
- Test with `--factory-startup` so user preferences cannot change the result, and `--python-exit-code 1` so a Python error fails the command.

Cache, emission and integrator behaviour are documented in the Blender manual (see `sources.md`). Versions before 5.0 need `material.use_nodes = True`; the scripts set it only when the node tree is missing. Other 4.x differences have not been tested.
