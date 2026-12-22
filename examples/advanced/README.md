# Advanced: a layered product-hit shot

`hit_shot.json` is a 4 second, 24 fps structure for a fictional product reveal: dust motes in a light shaft behind the product as the bed, a spark burst on the impact (first seen on frame 24), then gold flakes falling on either side as the tail.

## Render, check the product zone and composite

From the repository root:

```bash
python scripts/particle_budget.py --preset examples/advanced/hit_shot.json --size-px 8 --fps 24 --max-overdraw 4
python scripts/particle_render.py examples/advanced/hit_shot.json --frames 96 --width 640 --height 360 --out out/shot --passes --keep-clear 0.4,0.25,0.6,0.95
cd out/shot
ffmpeg -y -f lavfi -i "color=c=0x141318:s=640x360:r=24:d=4" -framerate 24 -i motes.add.%04d.png -f lavfi -i "color=c=0x3a4048:s=96x220:r=24:d=4" -framerate 24 -i impact.add.%04d.png -framerate 24 -i flakes_left.flake.%04d.png -framerate 24 -i flakes_right.flake.%04d.png -filter_complex "[0:v]format=gbrp[bg];[1:v]format=gbrp[m];[3:v]format=gbrp[s];[bg][m]blend=all_mode=screen:shortest=1[a];[a][2:v]overlay=x=272:y=110:format=gbrp:shortest=1[p];[p][s]blend=all_mode=screen:shortest=1[b];[b][4:v]overlay=format=gbrp:shortest=1[c];[c][5:v]overlay=format=gbrp:shortest=1,format=yuv420p[v]" -map "[v]" -c:v libx264 -crf 18 composite.mp4
```

The flat colour stands in for the plate and the grey block for the product: motes go under it, sparks and flakes over it. Screen is used because it cannot clip; it is not a physically exact add.

Expected:

- a budget report with `alive` 1695 and no limit exceeded;
- one file per layer per frame, and `layers` in the JSON output: `impact` has `first_frame` and `peak_frame` 24 and `clear_frame` 52; both flake layers have `keep_clear_frames` 0. Sparks cross the product zone for 28 frames, at most 13 per cent of it. Motes also overlap it, which is harmless because they sit behind the product;
- a 96-frame 640x360 MP4.

## The same idea in Blender

```bash
blender -b -t 4 --factory-startup --python-exit-code 1 --python scripts/blender_particles.py -- --preset confetti --frames 60 --still confetti.png --report confetti.json
blender -b -t 4 --factory-startup --python-exit-code 1 --python scripts/blender_particles.py -- --preset sparks --frames 30 --still sparks.png
blender -b -t 4 --factory-startup --python-exit-code 1 --python scripts/blender_sim_zone.py -- --frames 36 --still sim_zone.png --report sim.json
```

Expected: confetti report with `"alive": 900`, `"baked": true`, `median_airborne_speed` near 1.2 against a target of 1.1 (turbulence adds to it); simulation report with `"alive": 333`, `"repeatable": true` and `"alive_if_frames_skipped": 48`, which shows why frames must be stepped in order.

Status: Tested (Python 3.13, FFmpeg 9.1, Blender 5.3.1 Cycles CPU).
