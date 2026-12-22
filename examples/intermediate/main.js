import * as THREE from 'three';
import { createParticleSystem } from '../../scripts/particle_core.mjs';
import { createBurst, createMotes } from '../../scripts/points_layers.mjs';

const query = new URLSearchParams(location.search);
const width = Number(query.get('w') || 960);
const height = Number(query.get('h') || 540);
const FPS = 30;

const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setSize(width, height);
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0c0e14);
const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 50);
camera.position.set(0, 1.35, 5);
camera.lookAt(0, 1.25, 0);

scene.add(new THREE.HemisphereLight(0xbfd2ff, 0x20160c, 1.4));
const key = new THREE.DirectionalLight(0xfff2dc, 2.6);
key.position.set(1.5, 3, 2.5);
scene.add(key);

const cannon = (time, x, dirX) => ({
  time, count: 320, position: [x, 0.05, 0], direction: [dirX, 1, 0], spreadDeg: 20,
  speed: [4.5, 13], size: [0.04, 0.06], spin: 9, terminalSpeed: [0.8, 1.4],
  launchTerminalSpeed: [4, 8], launchTime: 0.8,
});
const system = createParticleSystem({
  capacity: 640, seed: 5, fps: FPS, substeps: 3,
  curl: { strength: 0.35, scale: 0.6, octaves: 2, evolveHz: 0.25 },
  bursts: [cannon(0.1, -1.8, 0.3), cannon(0.25, 1.8, -0.3)],
});

const flake = new THREE.PlaneGeometry(1, 0.55);
const paper = new THREE.MeshStandardMaterial({ side: THREE.DoubleSide, roughness: 0.38, metalness: 0.2 });
const confetti = new THREE.InstancedMesh(flake, paper, 640);
confetti.instanceMatrix.setUsage(THREE.DynamicDrawUsage); // set before the first render
confetti.frustumCulled = false; // bounds computed at spawn would cull flakes that have moved
const palette = [0xf2c23d, 0xe6e6ee, 0xdb4759, 0x409ebd].map((c) => new THREE.Color(c));
for (let i = 0; i < 640; i++) confetti.setColorAt(i, palette[0]);
scene.add(confetti);

const motes = createMotes(THREE, { count: 700, size: [0.006, 0.03], intensity: 0.9 });
const glitter = createBurst(THREE, { time: 1.0, position: [0, 1.6, -0.3] });
for (const points of [motes, glitter]) {
  const [, maxPoint] = renderer.getContext().getParameter(renderer.getContext().ALIASED_POINT_SIZE_RANGE);
  Object.assign(points.material.uniforms.uPixelHeight, { value: height });
  points.material.uniforms.uFocus.value = 5;
  points.material.uniforms.uAperture.value = 0.09;
  points.material.uniforms.uMaxPoint.value = Math.min(maxPoint, 64);
  scene.add(points);
}

const matrix = new THREE.Matrix4();
const position = new THREE.Vector3();
const rotation = new THREE.Quaternion();
const scale = new THREE.Vector3();

// alpha blends the last two physics states; offline frames pass 1 (exactly on a step).
function draw(time, alpha = 1) {
  const s = system.state;
  for (let i = 0; i < s.count; i++) {
    position.fromArray(s.prev, i * 3).lerp(scale.fromArray(s.pos, i * 3), alpha);
    rotation.fromArray(s.quat, i * 4);
    scale.setScalar(s.size[i]);
    confetti.setMatrixAt(i, matrix.compose(position, rotation, scale));
    confetti.setColorAt(i, palette[s.colour[i]]);
  }
  confetti.count = s.count;
  confetti.instanceMatrix.needsUpdate = true;
  confetti.instanceColor.needsUpdate = true;
  motes.material.uniforms.uTime.value = time;
  glitter.material.uniforms.uTime.value = time;
  renderer.render(scene, camera);
}

// Offline contract used by capture.mjs: same frame number, same picture, in any order.
window.seek = (frame) => {
  system.seek(frame);
  draw(frame / FPS);
  return { frame, confetti: system.state.count, drawCalls: renderer.info.render.calls };
};

if (query.has('live')) {
  // Real time: fixed physics step fed by an accumulator, interpolated for display.
  let last = performance.now();
  let accumulator = 0;
  renderer.setAnimationLoop((now) => {
    accumulator += Math.min((now - last) / 1000, 0.1); // cap: avoids the spiral of death
    last = now;
    while (accumulator >= system.dt) { system.substep(); accumulator -= system.dt; }
    // The picture lies between the last two physics states; the shader layers use the same time.
    const alpha = accumulator / system.dt;
    draw(Math.max(0, system.step - 1 + alpha) * system.dt, alpha);
  });
} else {
  window.seek(Number(query.get('frame') || 0));
}
window.ready = true;
