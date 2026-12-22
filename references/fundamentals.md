# Fundamentals

The model behind every tool in this skill. SI units throughout (metres, seconds); NumPy and three.js are Y up, Blender is Z up.

## Contents

- [State and step order](#state-and-step-order)
- [Integration](#integration)
- [Drag and terminal speed](#drag-and-terminal-speed)
- [Emission](#emission)
- [Curl noise](#curl-noise)
- [Collisions](#collisions)
- [Camera: size, blur, streaks](#camera-size-blur-streaks)
- [Determinism](#determinism)

## State and step order

A particle needs position, velocity, age, lifetime and a few constants drawn once at birth (size, drag, colour index, spin). Draw every random attribute at birth and never again; anything re-randomised per step cannot be reproduced and reads as noise.

Each fixed step: emit, accumulate forces into velocity, move with the new velocity, collide, age, remove.

## Integration

Semi-implicit (symplectic) Euler: `v += a dt; x += v dt`. Explicit Euler swaps the two lines (`x` uses the old velocity) and adds energy. Measured with `particle_sim.py`: a particle dropped from 1 m onto a perfectly elastic floor at 24 fps for 20 s, energy expressed as equivalent height.

| Integrator | Substeps | Lowest | Highest | After 20 s |
|---|---|---|---|---|
| Semi-implicit | 1 | 0.91 | 1.15 | 1.04 |
| Semi-implicit | 4 | 0.95 | 1.02 | 0.99 |
| Semi-implicit | 16 | 0.99 | 1.01 | 1.00 |
| Explicit | 1 | 1.00 | 9.24 | 9.24 |
| Explicit | 4 | 1.00 | 3.03 | 3.03 |
| Explicit | 16 | 1.00 | 1.51 | 1.51 |

The semi-implicit error stays bounded; the explicit error grows without limit, and more substeps only slow it.

Timestep rules:

- Use a fixed `dt`. A variable frame time makes a different simulation on every machine.
- Real time: accumulate elapsed time, take whole steps of `dt`, cap the accumulated frame time (0.1 s), and draw `previous + (current - previous) * accumulator / dt`.
- Offline: exactly `substeps` steps per output frame.
- Substeps so that the fastest particle moves less than the thinnest collider per step: `substeps >= speed / (fps * thickness)`.

## Drag and terminal speed

Art-direct drag by terminal speed `v_t`, the speed a particle settles to when falling. It can be estimated, filmed or guessed, and it says directly how the material should read.

**Linear drag** (fine dust, smoke-like sparkle), `dv/dt = (u - v)/tau + g`, air velocity `u`, `tau = v_t / g`. Exact over one step, stable for any `dt`:

```text
target = u + g tau
v      = target + (v - target) exp(-dt / tau)
```

Closed form with no wind, usable directly in a shader: `x(t) = x0 + v_t t + (v0 - v_t) tau (1 - exp(-t / tau))`, with `v_t = g tau` as a vector.

**Quadratic drag** (paper, grit, sparks), `dv/dt = -(g / v_t^2) |w| w + g`, `w = v - u`. Apply gravity, then divide the relative velocity by `1 + g |w0| dt / v_t^2`, with `|w0|` the relative speed at the start of the step (this makes the resting speed exact at any step size; using the speed after gravity settled at 1.01 m/s instead of 1.2 with `dt = 1/24`). It cannot overshoot; explicit subtraction can reverse the velocity when `g |w| dt / v_t^2 > 1`.

Estimates:

- Small sphere (Stokes, Reynolds number below 1): `v = 2 (rho_p - rho_air) g r^2 / (9 mu)`, with `mu = 1.81e-5 Pa s`.
- Flat flake broadside (NASA Glenn flat plate, Cd 1.28): `v = sqrt(2 m_a g / (rho_air Cd))`, `m_a` mass per area.

| Material | Terminal speed | Source of the number |
|---|---|---|
| 1 um sphere, 1000 kg/m^3 | 0.03 mm/s | Stokes |
| 10 um mote | 3 mm/s | Stokes |
| 30 um mote | 27 mm/s | Stokes |
| 100 um grain | about 0.3 m/s (upper bound; Re 2) | Stokes, outside its range |
| 80 g/m^2 paper, face on | 1.0 m/s | flat-plate formula |
| Confetti as art-directed here | 0.8 to 1.4 m/s | around the value above |
| Metal sparks as art-directed here | 4 to 11 m/s | art direction, not measured |

`python scripts/particle_math.py --gsm 120` prints the table for another paper weight.

Dust is moved by the air, not by gravity: at 3 mm/s a mote falls 12 mm in 4 s. Set `gravity_scale` near 0 and let a weak curl field carry it.

**Buoyant embers**: gravity reversed (`gravity_scale` -1) with linear drag makes `terminal_speed` the rise speed.

In `particle_sim.py`, `gravity_scale` s changes the resting speed to `s v_t` with linear drag and to `sqrt(|s|) v_t` with quadratic drag, upwards when s is negative. Wind acts only through drag; an emitter with `drag` `none` ignores it.

A cannon burst is different from a single flake. Clumped paper and the gas jet around it travel several metres before flakes separate, while a lone flake with `v_t = 1 m/s` loses its launch speed within about `v_t^2 / g = 0.1 m`. The preset keys `launch_terminal_speed` and `launch_time` blend from a high value at birth to the resting value. This is an art-direction device, not aerodynamics.

## Emission

- Steady count alive = rate x mean lifetime (Little's law). Check the budget before building.
- Fractional rates: carry the remainder between steps (`debt += rate * dt`), do not round per step.
- Spread births across the step (random lead time, position advanced by `v * lead`). Without it, fast emitters print concentric shells.
- A moving emitter must interpolate its own position across the step as well, or it leaves beads.
- Uniform over a disc: `r = R sqrt(U)`. Inside a sphere: `r = R cbrt(U)`. Over a cone's solid angle: `cos(theta) = 1 - U (1 - cos(spread))`.
- Prewarm continuous emitters by at least the longest lifetime so frame 1 is already full.

## Curl noise

Velocity is the curl of a vector potential `psi`, so `div v = 0` by construction: no sources, no sinks, no clumping (Bridson, Hourihan and Nordenstam, SIGGRAPH 2007).

```text
v = (d psi_z/dy - d psi_y/dz,  d psi_x/dz - d psi_z/dx,  d psi_y/dx - d psi_x/dy)
psi_i(x) = (a L) N(x / L + offset_i)
```

`N` is gradient noise with a quintic fade (C2), `L` the eddy size, `a` the speed. The three offsets decorrelate the components.

- Octaves: halve `L`, multiply speed by `2^(-1/3) = 0.79` (Kolmogorov scaling). Two octaves are usually enough; four cost four times as much.
- Modulate or mask the **potential**, never the velocity. `v * mask` has divergence; `curl(mask * psi)` does not.
- Time: translate the field (`drift`) and/or blend two independent potentials as `cos(wt) A + sin(wt) B`.
- Ground plane: multiply the tangential potential components by `ramp(d / L)`, `ramp(r) = 15/8 r - 10/8 r^3 + 3/8 r^5`, keep the normal one. The velocity normal to the plane is then zero on it.
- `curl_noise.py` uses analytic derivatives. With finite differences, use a step about 1e-4 of the eddy size (the paper's suggestion relative to the domain) or accept that divergence is only zero for the matching stencil.
- Plain Perlin noise used directly as velocity is not divergence-free and collects particles into gutters.

Choose `strength` against terminal speed: below `v_t` particles fall through the turbulence; several times `v_t` they are carried by it.

## Collisions

For a plane or sphere: find penetration depth, split velocity into normal and tangent, set the normal part to `-e v_n`, reduce the tangent speed by at most `friction x (change in normal speed)` (Coulomb), mirror the position. Below a rest speed (0.15 m/s here) set the normal velocity to zero, or settled particles buzz.

Swept tests or more substeps are required for thin geometry; a discrete test misses it.

## Camera: size, blur, streaks

- Focal length in pixels: `f = H / (2 tan(vfov/2))`. On-screen diameter: `size f / depth`.
- Defocus diameter: `c = A f |1/focus - 1/depth|`, `A` the aperture diameter in metres.
- Exposure time: `(shutter angle / 360) / fps`. At 24 fps and 180 degrees it is 1/48 s.
- Streak length in the world: `speed x exposure`. A 6 m/s spark at 24 fps smears 125 mm.
- Energy: a particle drawn larger than it is (blurred, or widened to 1.5 px) must be dimmed by the ratio of areas. Without this, bokeh gets brighter as it grows and sub-pixel dots twinkle.

## Determinism

Same preset, seed, NumPy build and machine give identical arrays. Across machines, cosine and power functions can differ in the last bit; NumPy documents that `Generator` streams are not guaranteed across builds. Freeze a cache (`particle_sim.py --cache`) when a second machine must match exactly.

One random stream per emitter keeps edits local: changing the sparks does not move the dust.
