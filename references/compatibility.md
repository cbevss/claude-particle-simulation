# Compatibility

Statuses: `Tested` (run here, with the version), `Documented, not tested` (from documentation), `Conceptual` (reasoned, not run). The test machine is Windows 11 x64.

| Item | Status | Detail |
|---|---|---|
| Python tools (`particle_math`, `curl_noise`, `particle_sim`, `particle_render`, `particle_budget`) | Tested | Python 3.13, NumPy 2.5.5, Pillow 13.0.0 |
| Test suite on Linux | Documented, not tested | the workflow runs it on `ubuntu-latest`; no run has been observed here |
| `curl_noise.mjs`, `particle_core.mjs` | Tested | Node.js 26.15.1; the noise matches Python to 1e-9 |
| `points_layers.mjs`, intermediate example | Tested | three 0.188.0, playwright-core 1.66.1, headless Chrome with SwiftShader |
| Same example on hardware GPUs, Edge, Firefox, Safari, mobile | Documented, not tested | standard WebGL 2 through three.js |
| Live mode (`index.html?live=1`) | Tested | headless Chrome with SwiftShader: ran for 3 s without errors, picture advancing; smoothness on a real display was not judged |
| `blender_particles.py`, `blender_sim_zone.py` | Tested | Blender 5.3.1, background mode, Cycles CPU |
| Blender 4.2 LTS and other releases | Documented, not tested | the 5.0 release notes list API changes; these scripts were not run on 4.x |
| Simulation zone bake to disk | Documented, not tested | operator exists in 5.3.1 |
| FFmpeg composite of passes (`examples/advanced/`) | Tested | FFmpeg 9.1 |
| `GPUComputationRenderer`, WebGPU compute | Documented, not tested | no code bundled |
| Gathering-into-a-shape recipe, sub-frame motion blur for flakes | Conceptual | described, not implemented |

## Measured simulator cost

One machine, other work running, one substep per frame, `particle_sim.py` with linear drag. Treat as order of magnitude.

| Particles | No curl | Curl, one octave |
|---|---|---|
| 1,000 | 0.2 ms | 2.6 ms |
| 10,000 | 1.0 ms | 12 ms |
| 50,000 | 5 ms | 71 ms |

Cost scales with substeps and octaves. The renderer draws particles one by one in Python and is slower than the simulator for dense frames.

## Platform notes

- NumPy and three.js code is Y up; Blender is Z up. Presets are not interchangeable with the Blender scripts, which have their own preset tables.
- The JavaScript core models confetti-style quadratic drag only. It is not a port of the whole Python simulator, and the two do not produce the same particle positions.
