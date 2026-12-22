# Quality control

## Contents

- [Numbers to check](#numbers-to-check)
- [Picture checklist](#picture-checklist)
- [Delivery checklist](#delivery-checklist)

## Numbers to check

| Check | How | Pass |
|---|---|---|
| Reproducibility | `particle_sim.py preset --report` twice | identical `digest` |
| Frame independence (web) | render a frame, seek elsewhere, seek back | identical bytes (`capture.mjs` does this) |
| Curl field | `python scripts/curl_noise.py` with the shot's settings | relative divergence 1e-4 or less |
| Timing and clear zone | `particle_render.py preset --frames N --out seq --keep-clear x0,y0,x1,y1` | `peak_frame` and `clear_frame` match the brief; `keep_clear_worst` is 0 for every layer in front of the product |
| Budget | `particle_budget.py --preset ... --max-overdraw 4` | exit 0 |
| Collisions | `particle_budget.py --speed V --collider-thickness T --substeps n` | no tunnelling note |
| Terminal speed (Blender) | `median_airborne_speed` in the report | within 25 per cent of the target when turbulence is on |
| Frame rate change | simulate the same seconds at 24 and 60 fps | same framing and timing by eye; counts within a few per cent |

## Picture checklist

- [ ] The first frame is already populated where the layer should be established (prewarm).
- [ ] No particle pops in or out: births fade or happen off screen or at a source; deaths fade or leave frame.
- [ ] Smallest drawn width is at least 1.5 px at delivery resolution.
- [ ] Product, type and faces stay clear on every frame, not only on the hero frame.
- [ ] One dominant direction per layer.
- [ ] Fast particles are streaked consistently with the shutter angle of the plate.
- [ ] Depth: at least two size and blur classes when the lens is shallow.
- [ ] Contact: particles that reach a surface bounce, settle or die there, and do not pass through.
- [ ] Emissive particles have a motivating source; bursts light their surroundings.
- [ ] No more than three bright flashes in any one-second period over a large area (WCAG 2.2, 2.3.1).
- [ ] Compression test: encode at delivery bit rate and look again. Dense small particles are what codecs smear first; reduce count or enlarge.

## Delivery checklist

- [ ] Seed, preset and tool versions recorded with the shot.
- [ ] Additive and alpha elements delivered separately and labelled.
- [ ] Cache or bake stored if another machine renders.
- [ ] Frame numbers of peak and clear agree with the edit.
