#!/usr/bin/env python3
"""Build, bake and render a legacy particle system in Blender (tested with 5.3.1). Z up, metres.

    blender -b -t 4 --factory-startup --python-exit-code 1 --python blender_particles.py -- \
        --preset confetti --frames 72 --still confetti.png --report confetti.json

Presets: confetti (a drop from above) and sparks (a jet that bounces). The particle clock is set
to 1 / scene fps (Blender's default is 0.04 s per frame whatever the frame rate), drag is derived
from a target terminal speed, and the cache is baked before rendering.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from particle_math import blender_drag_size, blender_restitution_damping  # noqa: E402

DRAG_FACTOR = 0.5

PRESETS = {
    "confetti": {
        "count": 900, "emit_frames": (1, 30), "life_s": 10.0, "terminal": 1.1, "subframes": 2,
        "emitter_at": (0.0, 0.0, 2.6), "emitter_size": (2.6, 1.0), "velocity": (0.0, 0.0, -0.4),
        "random": 0.5, "size_random": 0.25, "turbulence": (1.6, 0.35), "restitution": 0.05,
        "friction": 0.9, "piece": (0.042, 0.024), "spin": 7.0,
        "colours": [(0.85, 0.52, 0.04), (0.8, 0.8, 0.82), (0.7, 0.05, 0.09), (0.03, 0.34, 0.5)],
        "camera": ((0.0, -5.4, 1.2), (0.0, 0.0, 0.9), 42.0), "emission": 0.0,
    },
    "sparks": {
        "count": 700, "emit_frames": (1, 48), "life_s": 0.8, "terminal": 8.0, "subframes": 3,
        "emitter_at": (-0.7, 0.0, 0.55), "emitter_size": (0.02, 0.02), "velocity": (2.6, 0.0, 0.9),
        "random": 0.9, "size_random": 0.3, "turbulence": (0.0, 0.3), "restitution": 0.35,
        "friction": 0.25, "piece": (0.03, 0.004), "spin": 0.0,
        "colours": [(1.0, 0.42, 0.07)],
        "camera": ((0.0, -2.7, 0.75), (0.0, 0.0, 0.4), 42.0), "emission": 12.0,
    },
}


def settings_for(name: str, fps: float, count: int | None = None, terminal: float | None = None) -> dict:
    """Pure part: turn a preset into the values written to Blender."""
    p = dict(PRESETS[name])
    p["count"] = count or p["count"]
    p["terminal"] = terminal or p["terminal"]
    p["timestep"] = 1.0 / fps
    p["lifetime_frames"] = round(p["life_s"] * fps)
    p["particle_size"] = blender_drag_size(p["terminal"], DRAG_FACTOR)
    p["collision_damping"] = blender_restitution_damping(p["restitution"])
    return p


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="blender_particles.py", description="Particle system setup, bake, render.")
    p.add_argument("--preset", choices=sorted(PRESETS), default="confetti")
    p.add_argument("--frames", type=int, default=72, help="last frame to bake")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--count", type=int)
    p.add_argument("--terminal-speed", type=float)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--still", help="render the last frame to this PNG")
    p.add_argument("--samples", type=int, default=48)
    p.add_argument("--resolution", default="960x540")
    p.add_argument("--report", help="write measured results as JSON")
    p.add_argument("--save-blend", help="save the baked scene")
    return p.parse_args(argv)


def build(args, cfg):
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = args.fps
    scene.frame_start, scene.frame_end = 1, args.frames

    def mesh_object(name, verts, faces, location=(0, 0, 0)):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        ob = bpy.data.objects.new(name, mesh)
        ob.location = location
        scene.collection.objects.link(ob)
        return ob

    def quad(name, sx, sy, location=(0, 0, 0)):
        v = [(-sx / 2, -sy / 2, 0), (sx / 2, -sy / 2, 0), (sx / 2, sy / 2, 0), (-sx / 2, sy / 2, 0)]
        return mesh_object(name, v, [(0, 1, 2, 3)], location)

    def material(name, colour, emission=0.0, roughness=0.35, metallic=0.0):
        mat = bpy.data.materials.new(name)
        if mat.node_tree is None:     # always present from 5.0; use_nodes is deprecated
            mat.use_nodes = True
        b = mat.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*colour, 1)
        b.inputs["Roughness"].default_value = roughness
        b.inputs["Metallic"].default_value = metallic
        if emission:
            b.inputs["Emission Color"].default_value = (*colour, 1)
            b.inputs["Emission Strength"].default_value = emission
        return mat

    floor = quad("floor", 30, 30)
    floor.data.materials.append(material("floor", (0.018, 0.02, 0.028), roughness=0.55))
    floor.modifiers.new("collision", "COLLISION")
    floor.collision.damping_factor = cfg["collision_damping"]
    floor.collision.friction_factor = cfg["friction"]

    if cfg["turbulence"][0]:
        bpy.ops.object.effector_add(type="TURBULENCE", location=(0, 0, 1.2))
        field = bpy.context.object.field
        field.strength, field.size = cfg["turbulence"]
        field.seed = args.seed

    systems = []
    # One emitter and one instance object per colour: each system is independent and seeded.
    for i, colour in enumerate(cfg["colours"]):
        emitter = quad(f"emitter_{i}", *cfg["emitter_size"], location=cfg["emitter_at"])
        length, width = cfg["piece"]
        size = cfg["particle_size"]
        piece = quad(f"piece_{i}", length / size, width / size, location=(0, 0, -50))
        piece.data.materials.append(material(f"piece_{i}", colour, cfg["emission"],
                                             roughness=0.25, metallic=0.0 if cfg["emission"] else 0.55))
        emitter.modifiers.new("particles", "PARTICLE_SYSTEM")
        emitter.show_instancer_for_render = False
        psys = emitter.particle_systems[0]
        psys.seed = args.seed * 101 + i
        s = psys.settings
        s.count = cfg["count"] // len(cfg["colours"])
        s.frame_start, s.frame_end = cfg["emit_frames"]
        s.lifetime = cfg["lifetime_frames"]
        s.lifetime_random = 0.3
        s.emit_from = "FACE"
        s.distribution = "RAND"
        s.normal_factor = 0.0
        s.object_align_factor = cfg["velocity"]
        s.factor_random = cfg["random"]
        s.physics_type = "NEWTON"
        s.integrator = "MIDPOINT"
        s.timestep = cfg["timestep"]
        s.subframes = cfg["subframes"]
        s.mass = 1.0
        s.drag_factor = DRAG_FACTOR
        s.particle_size = size
        s.size_random = cfg["size_random"]
        s.render_type = "OBJECT"
        s.instance_object = piece
        s.use_rotations = True
        if cfg["spin"]:
            s.rotation_mode = "GLOB_X"
            s.rotation_factor_random = 1.0
            s.phase_factor_random = 2.0
            s.angular_velocity_mode = "RAND"
            s.angular_velocity_factor = cfg["spin"]
        else:
            s.rotation_mode = "VEL"       # local X of the streak follows the velocity
            s.use_dynamic_rotation = True
        psys.point_cache.frame_start, psys.point_cache.frame_end = 1, args.frames
        systems.append(emitter)

    eye, target, lens_angle = cfg["camera"]
    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    scene.collection.objects.link(cam)
    cam.location = eye
    cam.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    cam.data.angle = math.radians(lens_angle)
    scene.camera = cam

    world = bpy.data.worlds.new("world")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.012, 0.014, 0.022, 1)
    for name, loc, power, colour in (("key", (-2.0, -2.5, 3.5), 180, (1.0, 0.93, 0.85)),
                                     ("rim", (2.5, 1.5, 2.5), 140, (0.6, 0.72, 1.0))):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.color, light.size = power, colour, 1.2
        ob = bpy.data.objects.new(name, light)
        ob.location = loc
        ob.rotation_euler = (Vector((0, 0, 0.8)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(ob)
    return scene, systems


def snapshot(systems):
    """(alive count, speeds of particles still falling, rounded state hash)."""
    import bpy
    graph = bpy.context.evaluated_depsgraph_get()
    alive, speeds, digest = 0, [], hashlib.sha256()
    for emitter in systems:
        for particle in emitter.evaluated_get(graph).particle_systems[0].particles:
            if particle.alive_state != "ALIVE":
                continue
            alive += 1
            if particle.location.z > 0.3:
                speeds.append(particle.velocity.length)
            digest.update(",".join(f"{c:.4f}" for c in particle.location).encode())
    return alive, sorted(speeds), digest.hexdigest()


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = parse_args(argv)
    try:
        import bpy
    except ImportError:
        print("blender_particles.py must run inside Blender: blender -b --python blender_particles.py -- ...",
              file=sys.stderr)
        return 2
    cfg = settings_for(args.preset, args.fps, args.count, args.terminal_speed)
    scene, systems = build(args, cfg)
    bpy.ops.ptcache.bake_all(bake=True)
    scene.frame_set(args.frames)
    alive, speeds, digest = snapshot(systems)
    report = {"preset": args.preset, "blender": bpy.app.version_string, "frame": args.frames,
              "fps": args.fps, "timestep": cfg["timestep"], "particle_size": cfg["particle_size"],
              "target_terminal_speed": cfg["terminal"], "alive": alive,
              "median_airborne_speed": speeds[len(speeds) // 2] if speeds else None,
              "baked": all(e.particle_systems[0].point_cache.is_baked for e in systems), "digest": digest}
    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.save_blend).resolve()))
    if args.still:
        width, height = (int(v) for v in args.resolution.split("x"))
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = args.samples
        scene.cycles.use_denoising = True
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.render.use_motion_blur = args.preset == "sparks"
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(Path(args.still).resolve())
        bpy.ops.render.render(write_still=True)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("PARTICLE_REPORT " + json.dumps(report))
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
