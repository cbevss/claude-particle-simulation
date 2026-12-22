# Workflows

## Contents

- [Common pipeline](#common-pipeline)
- [Dust motes in a light shaft](#dust-motes-in-a-light-shaft)
- [Impact sparks](#impact-sparks)
- [Embers](#embers)
- [Confetti](#confetti)
- [Gathering into a shape](#gathering-into-a-shape)
- [Delivering elements to compositing](#delivering-elements-to-compositing)

## Common pipeline

1. Write the brief (`templates/particle_brief.md`): purpose, peak frame, keep-clear area.
2. Block motion first at 10 to 20 per cent of the count, large and flat. Fix direction and timing before looks.
3. Set physics from terminal speed, lifetime from the frame where the layer must be gone: `life = (gone frame - birth frame) / fps`.
4. Add count, size variation and depth. Three size classes read better than a uniform spread: many small, some medium, very few large.
5. Add light response, defocus and motion blur.
6. Watch at speed, then step through frame by frame around births, the peak and the last particle.
7. Lock the seed. Try five to ten seeds on the hero frame and record the chosen one; a seed is an art-direction choice.

## Dust motes in a light shaft

| Setting | Start value | Reason |
|---|---|---|
| Count in frame | 500 to 1500 | enough to imply air, not snow |
| Size | 1.5 to 6 mm, most near the small end | real motes are invisible; these are the stylised read |
| Speed | 10 to 40 mm/s from curl, eddies 0.3 to 0.5 m | slow enough to feel like still air |
| Gravity | 0 | settling is below what the shot can show |
| Life and fade | 4 to 8 s, 1 s fade each end | no popping |
| Prewarm | at least the longest life | frame 1 is full |
| Light | only inside the beam (`style.beam`) | motes are seen by scattering; unmotivated dots look like sensor dirt |
| Lens | focus on the subject, 40 to 80 mm aperture diameter in preview units | near and far motes turn to soft discs and give depth |

Start from `templates/dust_motes.json`. Decision: if the camera moves, the motes must live in world space (3D simulation or shader positions), not as a screen overlay, or parallax betrays them.

## Impact sparks

1. Put the burst on the impact frame: `bursts[].time = (frame - 1) / fps`. The burst is then first visible on that frame, with one frame of travel. (`time = frame / fps` shows it one frame late.)
2. Aim the cone away from the surface normal of the hit; 60 to 110 degrees half-angle reads as an impact, 10 to 20 as a grinder jet.
3. Speeds 1 to 4 m/s for a tabletop hit, life 0.25 to 1.1 s, with most of the energy gone in 0.5 s.
4. Streaks, not dots: length from the shutter angle. Colour by age, white-yellow to orange to dull red.
5. One floor bounce (`restitution` 0.3 to 0.4) sells contact. Kill on collision (`die`) if the surface is soft.
6. Add a 2 to 4 frame light on the set at the hit; sparks that light nothing look pasted on. That light is a flash: keep to no more than three in any one second.

Start from `templates/sparks_burst.json`.

## Embers

| Setting | Start value | Reason |
|---|---|---|
| Rise | `gravity_scale` -1, linear drag, terminal speed 0.35 to 0.9 m/s | the terminal speed becomes the rise speed |
| Wander | curl strength about a third of the rise speed, eddies 0.4 m, drift upwards at 0.5 m/s | the pattern travels with the hot air instead of standing still |
| Count | 45 per second plus a pop of 130 on the hit | a steady rate alone becomes wallpaper |
| Look | `spark` style: colour cools with age; 3 to 9 mm | uniform orange dots read as fairy lights |
| Emitter | below the frame edge, or behind the hot object | embers must come from something |

Clearing the frame: end the emitter at `(clear frame / fps) - longest life`. In `templates/embers_rise.json` the emitter ends at 2.6 s and the longest life is 2.2 s, so the frame must be empty by 4.8 s (frame 144 at 30 fps); measured, the last ember fades on frame 137.

## Confetti

| Decision | Choice |
|---|---|
| Celebration with energy | two side cannons with `launch_terminal_speed`, centre kept clear |
| Calm premium drop | overhead box emitter for 1.5 s, terminal speed 0.45 to 0.8 m/s |
| Readability | flakes 35 to 60 mm in scene scale; smaller reads as noise at 1080p |
| Flutter | curl strength 0.3 to 0.4 with eddies 0.6 m, spin 3 to 12 rad/s |
| Look | two-sided, one glint lobe, at most four colours from the brand palette |

Flakes need rotation; a confetti of camera-facing dots reads as bokeh. The simple model does not reproduce aerodynamic tumbling or side-slip; curl noise and spin stand in for it.

## Gathering into a shape

For logos or product silhouettes, do not simulate towards the target and hope. Interpolate:

```text
p(t) = mix(flow(t), target_i, s_i(t)),   s_i(t) = smoothstep(start_i, start_i + 0.6, t)
```

`flow(t)` is the free motion (curl advected), `target_i` a point sampled from the shape (area-weighted), `start_i` spread over 0.3 to 0.5 s, ordered by distance so the shape reads progressively. Arrival is then exact on the frame you choose. This recipe is reasoned, not run here. Reveal design and clear space belong to `cinematic-logo-reveals`.

## Delivering elements to compositing

- Light (sparks, glints, motes): render on black and add in linear light. Screen in display space is the fallback; it keeps highlights from clipping but is not physically additive.
- Occluding matter (confetti, debris): render with alpha and composite "over".
- Keep layers separate (`particle_render.py --passes`) so density can be changed in the edit.
- Keep grain and bloom to the end of the composite, applied once.

Passes are rendered per emitter, so one pass does not occlude another. Order them in the composite by depth.
