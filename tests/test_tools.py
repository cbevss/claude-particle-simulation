import json
import os
import shlex
import shutil
import subprocess
import sys

import numpy as np
import pytest
from conftest import ROOT

SCRIPTS = ROOT / "scripts"
CLI = ["particle_math.py", "curl_noise.py", "particle_sim.py", "particle_render.py", "particle_budget.py",
       "blender_particles.py", "blender_sim_zone.py"]
BLENDER = shlex.split(os.environ.get("BLENDER_CMD", "")) or ([shutil.which("blender")] if shutil.which("blender") else [])


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], capture_output=True, text=True)


@pytest.mark.parametrize("script", CLI)
def test_help(script):
    done = run(script, "--help")
    assert done.returncode == 0 and "usage" in done.stdout.lower()


def test_budget_numbers_and_exit_codes():
    done = run("particle_budget.py", "--rate", "400", "--life", "1.5", "--size-px", "6", "--fps", "60")
    report = json.loads(done.stdout)
    assert done.returncode == 0 and report["alive"] == 600
    assert report["cpu_upload_mb_per_s"] == pytest.approx(600 * 64 * 60 / 1e6)
    done = run("particle_budget.py", "--burst", "5000", "--speed", "8", "--collider-thickness", "0.02",
               "--max-alive", "1000")
    report = json.loads(done.stdout)
    assert done.returncode == 1 and report["substeps_needed"] == 14 and report["over_limit"] == ["alive"]
    assert run("particle_budget.py", "--rate", "10").returncode == 2


def test_sim_cli_cache(tmp_path):
    preset = str(ROOT / "templates" / "sparks_burst.json")
    cache = tmp_path / "c.npz"
    done = run("particle_sim.py", preset, "--frames", "6", "--cache", str(cache), "--report")
    report = json.loads(done.stdout)
    data = np.load(cache)
    assert done.returncode == 0 and len(data["f0006_pos"]) == report["final_alive"]
    assert run("particle_sim.py", "missing.json").returncode == 2


def test_render_still_passes_and_animation(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    shot = str(ROOT / "examples" / "advanced" / "hit_shot.json")
    done = run("particle_render.py", shot, "--frames", "4", "--width", "160", "--height", "90",
               "--out", str(tmp_path / "seq"), "--passes")
    assert done.returncode == 0, done.stderr
    names = sorted(p.name for p in (tmp_path / "seq").iterdir())
    assert "frame.0004.png" in names and "motes.add.0004.png" in names and "flakes_left.flake.0004.png" in names
    done = run("particle_render.py", shot, "--frames", "4", "--width", "160", "--height", "90",
               "--out", str(tmp_path / "a.webp"))
    assert done.returncode == 0 and Image.open(tmp_path / "a.webp").n_frames > 1
    for name in ("one.png", "two.png"):
        run("particle_render.py", shot, "--frame", "30", "--width", "160", "--height", "90",
            "--out", str(tmp_path / name))
    one = np.asarray(Image.open(tmp_path / "one.png"))
    np.testing.assert_array_equal(one, np.asarray(Image.open(tmp_path / "two.png")))
    assert one.max() > 150


def test_defocus_dims_a_particle_but_keeps_its_light():
    from particle_render import RENDER, Camera, draw_layers
    from particle_sim import Simulator

    preset = {"gravity": [0, 0, 0], "emitters": [{
        "shape": {"type": "point", "position": [0, 0, 0]}, "bursts": [{"time": 0, "count": 1}],
        "life": 10, "size": 0.05, "style": {"kind": "dot", "fade_in": 0}}]}
    sim = Simulator(preset)
    sim.step_frame()
    light = {}
    for aperture in (0.0, 0.3):
        camera = Camera({"position": [0, 0, 2], "target": [0, 0, 0], "focus": 1.0, "aperture": aperture}, 320, 180)
        add = draw_layers(sim, camera, dict(RENDER))[2]
        light[aperture] = (add.max(), add.sum())
    assert light[0.3][0] < 0.5 * light[0.0][0]
    assert light[0.3][1] == pytest.approx(light[0.0][1], rel=0.35)


def test_keep_clear_report_and_limit(tmp_path):
    pytest.importorskip("PIL.Image")
    preset = {"name": "t", "fps": 24, "gravity": [0, 0, 0],
              "camera": {"position": [0, 0, 2], "target": [0, 0, 0]},
              "emitters": [{"name": "middle", "bursts": [{"time": 2 / 24, "count": 1}], "life": 4 / 24, "size": 0.2,
                            "style": {"kind": "dot", "fade_in": 0, "fade_out": 0}}]}
    path = tmp_path / "p.json"
    path.write_text(json.dumps(preset), encoding="utf-8")
    base = [str(path), "--frames", "10", "--width", "160", "--height", "90", "--out", str(tmp_path / "a.webp")]
    done = run("particle_render.py", *base, "--keep-clear", "0.4,0.4,0.6,0.6", "--max-covered", "0")
    layer = json.loads(done.stdout)["layers"]["middle"]
    assert done.returncode == 1 and layer["first_frame"] == 3 and layer["clear_frame"] in (6, 7)
    assert layer["keep_clear_worst"]["covered"] > 0.1
    done = run("particle_render.py", *base, "--keep-clear", "0,0,0.2,0.2", "--max-covered", "0")
    assert done.returncode == 0 and json.loads(done.stdout)["layers"]["middle"]["keep_clear_frames"] == 0
    assert run("particle_render.py", *base, "--keep-clear", "0.5,0,0.2,1").returncode == 2


def test_blender_preset_mapping():
    from blender_particles import settings_for

    cfg = settings_for("confetti", fps=60, terminal=1.1)
    assert cfg["timestep"] == pytest.approx(1 / 60) and cfg["lifetime_frames"] == 600
    assert cfg["particle_size"] == pytest.approx((9.81 / 0.5) ** 0.5 / 1.1)


@pytest.mark.skipif(not BLENDER, reason="Blender not on PATH (set BLENDER_CMD)")
@pytest.mark.parametrize("script,args", [
    ("blender_particles.py", ["--preset", "sparks", "--frames", "12"]),
    ("blender_sim_zone.py", ["--frames", "10"]),
])
def test_blender_scripts(tmp_path, script, args):
    report = tmp_path / "r.json"
    done = subprocess.run([*BLENDER, *([] if len(BLENDER) > 1 else ["-b"]), "--factory-startup",
                           "--python-exit-code", "1", "--python", str(SCRIPTS / script), "--", *args,
                           "--report", str(report)], capture_output=True, text=True, timeout=3000)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["alive"] > 0
    assert data.get("baked", True) and data.get("repeatable", True)
