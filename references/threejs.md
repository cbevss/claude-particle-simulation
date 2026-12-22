# Particles in three.js

Tested with three 0.188.0 (r188), `WebGLRenderer`, headless Chrome with SwiftShader.

## Contents

- [Instanced meshes or points](#instanced-meshes-or-points)
- [InstancedMesh checklist](#instancedmesh-checklist)
- [Points checklist](#points-checklist)
- [Fixed step and frame seeking](#fixed-step-and-frame-seeking)
- [Seeded curl noise](#seeded-curl-noise)
- [Headless capture](#headless-capture)

## Instanced meshes or points

| Need | Use |
|---|---|
| Rotating, lit, shaped pieces (confetti, shards of paper) | `InstancedMesh` |
| Round soft dots, many of them (dust, glitter) | `Points` with a `ShaderMaterial` |
| Sprites larger than the point size limit, or streaks | instanced quads |

Points are square, screen-aligned and limited by `ALIASED_POINT_SIZE_RANGE`; only a maximum of at least 1 is guaranteed and MDN warns not to assume more than desktop hardware shows. Query it and clamp (the example also caps at 64 px). A point whose centre leaves the view may vanish whole, so large points pop at the edges.

## InstancedMesh checklist

- Allocate the maximum capacity once; set `mesh.count` to the live number.
- `instanceMatrix.setUsage(THREE.DynamicDrawUsage)` before the first render; usage cannot change afterwards.
- After `setMatrixAt` / `setColorAt`, set `instanceMatrix.needsUpdate` / `instanceColor.needsUpdate`.
- Create `instanceColor` before the first render (call `setColorAt` once). Adding it later works, but r188 then switches to another shader program, which costs a compile hitch on that frame.
- Bounds are not updated for you. Recompute with `computeBoundingSphere()` or set `frustumCulled = false`.
- Reuse `Matrix4`, `Vector3`, `Quaternion` objects; allocating per particle per frame stutters.
- Call `dispose()` when removing the mesh.

## Points checklist

- `transparent: true`, `depthWrite: false`, `AdditiveBlending` for light; sorting is then irrelevant.
- `frustumCulled = false` when positions are computed in the shader.
- Size in pixels: `worldSize x 0.5 x drawingBufferHeight x projectionMatrix[1][1] / -mvPosition.z`. Use the drawing-buffer height (multiply by the pixel ratio).
- Clamp to at least 1.5 px and multiply alpha by `(true / drawn)^2`.
- Include `#include <colorspace_fragment>` in a custom fragment shader so output matches the renderer's colour space.
- That chunk encodes each fragment to sRGB before the blender adds it, so overlapping dots add in display space and saturate early. For a linear add, render the scene into a half-float target (`EffectComposer` uses one) and convert once at the end with `OutputPass`; the bundled example uses the simple path.
- `PointsMaterial` is enough for uniform dots; per-particle size needs a shader.

## Fixed step and frame seeking

`scripts/particle_core.mjs` exposes `substep()` for real time and `seek(frame)` for offline rendering. `examples/intermediate/main.js` shows both: the live loop feeds an accumulator, caps the frame time at 0.1 s and interpolates between the previous and current positions. Shader layers must use the same interpolated time, `(step - 1 + alpha) dt`, or they stutter against the meshes. Capture calls `window.seek(frame)`.

Rules for deterministic frames: a seeded generator (never `Math.random()`), no reading of the clock inside the simulation, a fixed `dt`, and reset-then-step when seeking backwards. Cost of a seek is proportional to the frame number; cache states if shots are long.

## Seeded curl noise

`scripts/curl_noise.mjs` mirrors `curl_noise.py` (the tests compare them to 1e-9). It runs on the CPU. For shader-side flow, prefer baking the field into a 3D texture from the Python module over writing a second noise implementation that will not match.

## Headless capture

`capture.mjs` starts a local server, opens the page with `playwright-core` (`channel: "chrome"`, headless), calls `seek` per frame and screenshots the canvas. It passes `--use-angle=swiftshader` so the picture does not depend on the GPU; remove it to use the GPU. It re-renders one earlier frame at the end and fails if the bytes differ.
