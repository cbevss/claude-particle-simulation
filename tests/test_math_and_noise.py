import json
import math
import shutil
import subprocess

import numpy as np
import pytest
from conftest import ROOT

import curl_noise
import particle_math as pm


def test_stokes_settling_known_value():
    # 10 um sphere of water density in air: about 3 mm/s
    assert pm.stokes_settling_speed(10e-6) == pytest.approx(3.007e-3, rel=1e-3)
    assert pm.stokes_settling_speed(20e-6) == pytest.approx(4 * pm.stokes_settling_speed(10e-6))


def test_flake_terminal_speed():
    assert pm.terminal_speed(0.08) == pytest.approx(math.sqrt(2 * 0.08 * 9.81 / (1.225 * 1.28)))
    assert 0.95 < pm.terminal_speed(0.08) < 1.05


def test_camera_formulas():
    assert pm.exposure_time(24, 180) == pytest.approx(1 / 48)
    assert pm.streak_length(6, 24) == pytest.approx(0.125)
    assert pm.coc_pixels(0.05, 2.0, 2.0, 1080, 35) == 0
    assert pm.focal_pixels(1080, 90) == pytest.approx(540)


def test_ramp_matches_paper_endpoints():
    assert pm.ramp(0) == 0 and pm.ramp(1) == 1 and pm.ramp(-2) == -1
    assert pm.ramp(0.5) == pytest.approx(15 / 8 * 0.5 - 10 / 8 * 0.125 + 3 / 8 * 0.5 ** 5)


def test_blender_drag_size_inverts_measured_law():
    size = pm.blender_drag_size(1.1, drag_factor=0.5, mass=1.0)
    assert math.sqrt(1.0 * 9.81 / (0.5 * size ** 2)) == pytest.approx(1.1)
    assert pm.blender_restitution_damping(0.35) == pytest.approx(0.65)


def test_noise_gradient_is_analytic_derivative():
    points = np.random.default_rng(0).random((200, 3)) * 20 - 10
    _, grad = curl_noise.noise(points, 3)
    h = 1e-6
    for axis in range(3):
        step = np.eye(3)[axis] * h
        numeric = (curl_noise.noise(points + step, 3)[0] - curl_noise.noise(points - step, 3)[0]) / (2 * h)
        np.testing.assert_allclose(grad[:, axis], numeric, atol=1e-5)


@pytest.mark.parametrize("kwargs", [{}, {"octaves": 3, "evolve_hz": 0.3}, {"floor": 0.0, "octaves": 2}])
def test_curl_noise_is_divergence_free(kwargs):
    field = curl_noise.CurlField(strength=0.4, scale=0.7, seed=4, **kwargs)
    points = np.random.default_rng(1).random((600, 3)) * 8 - 4
    if "floor" in kwargs:
        points[:, 1] = np.abs(points[:, 1]) * 0.3
    assert curl_noise.divergence_report(field, points, t=0.8)["relative_divergence"] < 1e-4


def test_raw_noise_as_velocity_is_not_divergence_free():
    class Raw:
        scale = 1.0

        def velocity(self, x, t=0.0):
            return np.stack([curl_noise.noise(x + o, 0)[0] for o in (0.0, 17.3, 41.9)], axis=1)

    points = np.random.default_rng(1).random((600, 3)) * 8
    assert curl_noise.divergence_report(Raw(), points)["relative_divergence"] > 0.1


def test_floor_boundary_has_no_normal_velocity():
    field = curl_noise.CurlField(strength=1.0, scale=0.5, floor=0.2, octaves=2, seed=9)
    points = np.random.default_rng(2).random((300, 3)) * 4
    points[:, 1] = 0.2
    velocity = field.velocity(points)
    assert np.abs(velocity[:, 1]).max() < 1e-9
    assert np.abs(velocity[:, [0, 2]]).max() > 0.1


def test_strength_is_rms_speed():
    field = curl_noise.CurlField(strength=0.5, seed=6)
    points = np.random.default_rng(3).random((20000, 3)) * 60
    rms = math.sqrt((field.velocity(points) ** 2).sum(axis=1).mean())
    assert rms == pytest.approx(0.5, rel=0.05)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_javascript_noise_matches_python():
    kwargs = {"strength": 0.35, "scale": 0.6, "octaves": 3, "evolve_hz": 0.25, "seed": 5}
    points = np.random.default_rng(4).random((50, 3)) * 6 - 3
    module = (ROOT / "scripts" / "curl_noise.mjs").as_uri()
    code = (
        f"import {{createCurlField}} from '{module}';"
        "const f = createCurlField({strength: 0.35, scale: 0.6, octaves: 3, evolveHz: 0.25, seed: 5,"
        " floor: -1, drift: [0.1, 0, 0]});"
        f"console.log(JSON.stringify({json.dumps(points.tolist())}.map(p => f.velocity(p[0], p[1], p[2], 1.7))));"
    )
    done = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True)
    python = curl_noise.CurlField(floor=-1.0, drift=(0.1, 0, 0), **kwargs).velocity(points, 1.7)
    np.testing.assert_allclose(np.array(json.loads(done.stdout)), python, atol=1e-9)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
def test_javascript_core_seek_is_repeatable():
    module = (ROOT / "scripts" / "particle_core.mjs").as_uri()
    code = f"""
    import {{createParticleSystem}} from '{module}';
    const make = () => createParticleSystem({{capacity: 50, seed: 3, fps: 30, curl: {{strength: 0.3}},
      bursts: [{{time: 0.1, count: 50, position: [0, 0.1, 0], direction: [0, 1, 0], spreadDeg: 20,
        speed: [3, 6], size: [0.04, 0.05], spin: 5, terminalSpeed: [0.8, 1.2]}}]}});
    const a = make(), b = make();
    const first = Array.from(a.seek(40).pos);
    b.seek(80); const again = Array.from(b.seek(40).pos);
    const minY = Math.min(...first.filter((_, i) => i % 3 === 1));
    console.log(JSON.stringify({{same: first.join() === again.join(), count: a.state.count, minY}}));
    """
    done = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, check=True)
    result = json.loads(done.stdout)
    assert result["same"] and result["count"] == 50
    assert result["minY"] >= 0
