import json

import numpy as np
import pytest
from conftest import ROOT

from particle_sim import Simulator, load_preset


def one(**emitter):
    base = {"shape": {"type": "point", "position": [0, 1, 0]}, "bursts": [{"time": 0, "count": 1}],
            "life": 100, "size": 0}
    return {**base, **emitter}


def run(preset, frames, **kwargs):
    sim = Simulator(preset, **kwargs)
    for _ in range(frames):
        sim.step_frame()
    return sim


@pytest.mark.parametrize("name", ["sparks_burst", "confetti_drop", "dust_motes", "embers_rise"])
def test_presets_are_reproducible_and_seed_dependent(name):
    path = ROOT / "templates" / f"{name}.json"
    a, b, c = run(path, 30), run(path, 30), run(path, 30, seed=999)
    assert a.count > 0 and a.digest() == b.digest() != c.digest()
    for key in ("pos", "vel"):
        np.testing.assert_array_equal(a.state[key], b.state[key])
    assert np.isfinite(a.state["pos"]).all()


def test_free_fall_matches_semi_implicit_solution():
    sim = run({"fps": 24, "substeps": 4, "emitters": [one()]}, 24)
    dt, n = sim.dt, 24 * 4 - 1          # born during step 0, integrated from step 1
    y0 = 1.0
    assert sim.state["vel"][0, 1] == pytest.approx(-9.81 * n * dt)
    assert sim.state["pos"][0, 1] == pytest.approx(y0 - 9.81 * dt * dt * n * (n + 1) / 2)


def test_energy_bounded_semi_implicit_but_grows_explicit():
    preset = {"fps": 24, "substeps": 4, "emitters": [one()],
              "colliders": [{"type": "plane", "restitution": 1.0, "friction": 0, "rest_speed": 0}]}
    worst = {}
    for integrator in ("semi_implicit", "explicit"):
        sim = Simulator(preset, integrator=integrator)
        heights = []
        for _ in range(24 * 20):
            sim.step_frame()
            y, vy = sim.state["pos"][0, 1], sim.state["vel"][0, 1]
            heights.append(y + vy * vy / (2 * 9.81))
        worst[integrator] = (min(heights), max(heights))
    assert 0.9 < worst["semi_implicit"][0] and worst["semi_implicit"][1] < 1.1
    assert worst["explicit"][1] > 2.0


def test_inelastic_bounce_loses_energy_and_comes_to_rest():
    preset = {"emitters": [one()], "colliders": [{"type": "plane", "restitution": 0.4}]}
    sim = run(preset, 96)
    assert sim.state["pos"][0, 1] == pytest.approx(0.0, abs=1e-9)
    assert abs(sim.state["vel"][0, 1]) < 1e-9


@pytest.mark.parametrize("model", ["linear", "quadratic"])
@pytest.mark.parametrize("substeps", [1, 8])
def test_drag_reaches_terminal_speed(model, substeps):
    preset = {"substeps": substeps, "emitters": [one(drag={"model": model, "terminal_speed": 1.2})]}
    sim = run(preset, 96)
    assert -sim.state["vel"][0, 1] == pytest.approx(1.2, rel=0.03)


@pytest.mark.parametrize("model", ["linear", "quadratic"])
def test_drag_is_stable_far_beyond_the_explicit_limit(model):
    preset = {"fps": 24, "substeps": 1, "emitters": [one(speed=50, drag={"model": model, "terminal_speed": 0.05})]}
    sim = Simulator(preset)
    for _ in range(48):
        sim.step_frame()
        assert abs(sim.state["vel"][0, 1]) <= 50.0


def test_dust_follows_the_wind():
    preset = {"wind": [0.5, 0, 0], "emitters": [one(gravity_scale=0, drag={"model": "linear", "response_time": 0.2})]}
    np.testing.assert_allclose(run(preset, 72).state["vel"][0], [0.5, 0, 0], atol=1e-4)


def test_steady_count_is_rate_times_life():
    preset = {"emitters": [{"rate": 100, "life": 2.0}]}
    assert run(preset, 120).count == pytest.approx(200, abs=3)


def test_prewarm_fills_frame_one():
    preset = {"prewarm": 3.0, "emitters": [{"rate": 50, "life": 2.0}]}
    assert run(preset, 1).count == pytest.approx(100, abs=3)


def test_births_are_spread_within_the_step():
    preset = {"fps": 24, "substeps": 1, "gravity": [0, 0, 0],
              "emitters": [{"rate": 2400, "life": 9, "speed": 2, "direction": [1, 0, 0]}]}
    x = np.sort(run(preset, 6).state["pos"][:, 0])
    assert len(np.unique(x.round(5))) > 0.9 * len(x)


def test_emitter_streams_are_independent():
    a = {"name": "a", "rate": 40, "speed": 1, "spread_deg": 30, "life": 5}
    alone = run({"emitters": [a]}, 24)
    both = run({"emitters": [a, {"name": "b", "rate": 500, "life": 5}]}, 24)
    np.testing.assert_array_equal(alone.state["pos"], both.state["pos"][both.state["emitter"] == 0])


def test_nothing_passes_through_the_floor_or_a_sphere():
    preset = {"substeps": 6, "colliders": [{"type": "plane"}, {"type": "sphere", "center": [0, 0.4, 0], "radius": 0.3}],
              "emitters": [{"rate": 200, "shape": {"type": "disc", "position": [0, 1.2, 0], "radius": 0.3},
                            "life": 3, "size": 0.01}]}
    sim = run(preset, 72)
    assert sim.state["pos"][:, 1].min() >= 0.0049
    assert np.linalg.norm(sim.state["pos"] - [0, 0.4, 0], axis=1).min() > 0.29


@pytest.mark.parametrize("bad", [
    {"emitters": []},
    {"emitters": [{}], "typo": 1},
    {"emitters": [{"liftime": 2}]},
    {"emitters": [{"life": 0}]},
    {"emitters": [{"style": {"color": [1, 0, 0]}}]},
    {"emitters": [{"shape": {"type": "sphere"}}]},
    {"emitters": [{}], "curl": {"evolveHz": 1}},
    {"emitters": [{}], "colliders": [{"type": "sphere", "radius": 1}]},
    {"emitters": [{"drag": {"model": "linear"}}]},
    {"emitters": [{"drag": {"model": "quadratic", "terminal_speed": 0}}]},
    {"emitters": [{"drag": {"model": "linear", "terminal_speed": 1, "launch_time": 1}}]},
])
def test_bad_presets_are_rejected(bad):
    with pytest.raises(ValueError):
        load_preset(bad)


def test_schema_accepts_every_preset_and_tracks_the_code():
    jsonschema = pytest.importorskip("jsonschema")
    import particle_render
    import particle_sim

    schema = json.loads((ROOT / "templates" / "preset.schema.json").read_text(encoding="utf-8"))
    presets = [p for p in (ROOT / "templates").glob("*.json") if not p.name.endswith("schema.json")]
    presets.append(ROOT / "examples" / "advanced" / "hit_shot.json")
    for path in presets:
        jsonschema.validate(json.loads(path.read_text(encoding="utf-8")), schema)
    emitter = schema["$defs"]["emitter"]["properties"]
    style = emitter["style"]["properties"]
    documented = {"curl": schema["properties"]["curl"], "collider": schema["properties"]["colliders"]["items"],
                  "camera": schema["properties"]["camera"], "render": schema["properties"]["render"],
                  "shape": emitter["shape"], "burst": emitter["bursts"]["items"], "drag": emitter["drag"],
                  "style": emitter["style"], "beam": style["beam"]}
    assert {k: set(v["properties"]) for k, v in documented.items()} == particle_sim.NESTED
    assert set(particle_sim.DEFAULTS) <= set(schema["properties"])
    assert set(particle_sim.EMITTER_DEFAULTS) <= set(schema["$defs"]["emitter"]["properties"])
    assert set(particle_render.RENDER) == set(schema["properties"]["render"]["properties"])
    assert set(particle_render.CAMERA) == set(schema["properties"]["camera"]["properties"])


def test_buoyant_particle_rises_at_its_terminal_speed():
    preset = {"emitters": [one(gravity_scale=-1.0, drag={"model": "linear", "terminal_speed": 0.7})]}
    assert run(preset, 72).state["vel"][0, 1] == pytest.approx(0.7, rel=1e-3)


@pytest.mark.parametrize("frame", [1, 24])
def test_burst_time_formula_puts_the_first_particle_on_the_wanted_frame(frame):
    preset = {"fps": 24, "substeps": 4, "emitters": [one(bursts=[{"time": (frame - 1) / 24, "count": 1}])]}
    assert run(preset, frame - 1).count == 0
    assert run(preset, frame).count == 1
