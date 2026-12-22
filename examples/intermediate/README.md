# Intermediate: confetti, glitter and motes in three.js

Demonstrates a 640-flake `InstancedMesh` stepped at a fixed 90 Hz with seeded curl noise, plus two stateless GPU point layers (wrapping motes and a closed-form glitter burst). Three draw calls.

```bash
cd examples/intermediate
npm install
npm run capture -- --frames 72 --every 3
```

Needs Node.js 20 or newer and Google Chrome (or `--channel msedge`). Expected: 24 PNG files in `out/` and a line such as `{"written":24,"checkedFrame":39,"repeatable":true,...,"confetti":640,"drawCalls":3,"errors":[]}`. The command exits 1 if the re-rendered frame differs or the page logs an error.

| File | Role |
|---|---|
| `main.js` | scene, instance updates, `window.seek(frame)`, live loop with interpolation |
| `capture.mjs` | local server and headless capture |
| `../../scripts/particle_core.mjs` | fixed-step CPU core |
| `../../scripts/points_layers.mjs` | shader layers |

To watch it live, serve the repository root with any static server and open `examples/intermediate/index.html?live=1` (run here for 3 s in headless Chrome only).

Status: Tested (Node.js 26.15.1, three 0.188.0, playwright-core 1.66.1, headless Chrome, SwiftShader).
