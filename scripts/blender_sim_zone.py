#!/usr/bin/env python3
"""Build a spark simulation in a Geometry Nodes simulation zone and render it. Blender 5.3.1.

    blender -b -t 4 --factory-startup --python-exit-code 1 --python blender_sim_zone.py -- \
        --frames 36 --still sparks.png --report sim.json

Each step: emit points, curl a noise potential into wind, solve linear drag and gravity exactly
over Delta Time, move, bounce on z = 0, age and delete. The script steps the frames in order,
because a simulation zone computes a frame from the previous one.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path


# RMS length of the curl of the Noise Texture colour (Scale 1, Detail 0), measured in Blender 5.3.1
# over 20 000 random points. Dividing by it makes --turbulence an RMS wind speed.
NOISE_CURL_RMS = 0.84


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="blender_sim_zone.py", description="Simulation-zone sparks.")
    p.add_argument("--frames", type=int, default=36)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--per-frame", type=int, default=24, help="points emitted each frame")
    p.add_argument("--life", type=float, default=0.9, help="longest lifetime, s")
    p.add_argument("--terminal-speed", type=float, default=7.0)
    p.add_argument("--restitution", type=float, default=0.35)
    p.add_argument("--turbulence", type=float, default=0.5, help="RMS curl wind speed, m/s")
    p.add_argument("--shutter", type=float, default=180.0, help="streak length as a shutter angle")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--still")
    p.add_argument("--samples", type=int, default=48)
    p.add_argument("--resolution", default="960x540")
    p.add_argument("--report")
    p.add_argument("--save-blend")
    return p.parse_args(argv)


def build_group(args):
    import bpy

    group = bpy.data.node_groups.new("spark_simulation", "GeometryNodeTree")
    group.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes, link = group.nodes, group.links.new

    def node(kind, **props):
        n = nodes.new(kind)
        for key, value in props.items():
            setattr(n, key, value)
        return n

    def feed(socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            link(value, socket)
        else:
            socket.default_value = value

    def vmath(op, a, b=None, scale=None):
        n = node("ShaderNodeVectorMath", operation=op)
        feed(n.inputs[0], a)
        if b is not None:
            feed(n.inputs[1], b)
        if scale is not None:
            feed(n.inputs["Scale"], scale)
        return n.outputs["Value" if op in ("LENGTH", "DOT_PRODUCT") else "Vector"]

    def math_(op, a, b=None):
        n = node("ShaderNodeMath", operation=op)
        feed(n.inputs[0], a)
        if b is not None:
            feed(n.inputs[1], b)
        return n.outputs[0]

    def random(kind, low, high, offset):
        n = node("FunctionNodeRandomValue", data_type=kind)
        sockets = [s for s in n.inputs if s.enabled]
        feed(sockets[0], low)
        feed(sockets[1], high)
        link(uid_out, n.inputs["ID"])
        n.inputs["Seed"].default_value = args.seed * 100 + offset
        return next(s for s in n.outputs if s.enabled)

    def store(geometry, name, data_type, value, selection=None):
        n = node("GeometryNodeStoreNamedAttribute", data_type=data_type, domain="POINT")
        feed(n.inputs["Geometry"], geometry)
        n.inputs["Name"].default_value = name
        link(value, next(s for s in n.inputs if s.enabled and s.name == "Value"))
        if selection is not None:
            link(selection, n.inputs["Selection"])
        return n.outputs["Geometry"]

    def read(name, data_type):
        n = node("GeometryNodeInputNamedAttribute", data_type=data_type)
        n.inputs["Name"].default_value = name
        return next(s for s in n.outputs if s.enabled)

    # --- simulation zone -------------------------------------------------------------------
    zone_in = node("GeometryNodeSimulationInput")
    zone_out = node("GeometryNodeSimulationOutput")
    zone_in.pair_with_output(zone_out)
    dt = zone_in.outputs["Delta Time"]
    state = zone_in.outputs["Geometry"]

    # Emission. A stable unique id (frame * per_frame + index) makes every random draw repeatable.
    clock = node("GeometryNodeInputSceneTime")
    index = node("GeometryNodeInputIndex")
    uid = node("FunctionNodeIntegerMath", operation="MULTIPLY_ADD")
    uid_frame = node("FunctionNodeFloatToInt")
    link(clock.outputs["Frame"], uid_frame.inputs[0])
    link(uid_frame.outputs[0], uid.inputs[0])
    uid.inputs[1].default_value = args.per_frame
    link(index.outputs["Index"], uid.inputs[2])
    uid_out = uid.outputs[0]

    points = node("GeometryNodePoints")
    points.inputs["Count"].default_value = args.per_frame
    points.inputs["Position"].default_value = (-0.75, 0.0, 0.55)
    points.inputs["Radius"].default_value = 0.0
    new = store(points.outputs[0], "uid", "INT", uid_out)
    uid_out = read("uid", "INT")   # downstream random nodes read the stored id
    new = store(new, "velocity", "FLOAT_VECTOR",
                random("FLOAT_VECTOR", (1.6, -0.7, -0.2), (3.8, 0.7, 2.0), 1))
    new = store(new, "life", "FLOAT", random("FLOAT", args.life * 0.35, args.life, 2))
    zero = node("FunctionNodeInputVector").outputs[0]
    new = store(new, "age", "FLOAT", vmath("LENGTH", zero))
    # The whole frame's motion is applied below, so pull each birth back along its velocity by a random
    # part of a frame: points end the frame anywhere from the nozzle to one frame away, without shells.
    lead = node("GeometryNodeSetPosition")
    link(new, lead.inputs["Geometry"])
    link(vmath("SCALE", read("velocity", "FLOAT_VECTOR"),
               scale=random("FLOAT", -1.0 / args.fps, 0.0, 3)), lead.inputs["Offset"])

    join = node("GeometryNodeJoinGeometry")
    link(state, join.inputs[0])
    link(lead.outputs["Geometry"], join.inputs[0])

    # Wind = curl of the noise colour, by central differences: divergence-free, no particle clumps.
    position = node("GeometryNodeInputPosition").outputs[0]
    frequency, h = 1.3, 0.02

    def potential(offset):
        n = node("ShaderNodeTexNoise", noise_dimensions="3D")
        link(vmath("SCALE", vmath("ADD", position, offset), scale=frequency), n.inputs["Vector"])
        n.inputs["Scale"].default_value = 1.0
        n.inputs["Detail"].default_value = 0.0
        return n.outputs["Color"]

    jac = []
    for axis in range(3):
        step = [0.0, 0.0, 0.0]
        step[axis] = h
        plus, minus = potential(tuple(step)), potential(tuple(-v for v in step))
        delta = node("ShaderNodeSeparateXYZ")
        link(vmath("SCALE", vmath("SUBTRACT", plus, minus), scale=1.0 / (2 * h * frequency)),
             delta.inputs[0])
        jac.append(delta.outputs)      # jac[b][a] = d potential_a / d x_b
    curl = node("ShaderNodeCombineXYZ")
    for i, (a, b) in enumerate((((1, 2), (2, 1)), ((2, 0), (0, 2)), ((0, 1), (1, 0)))):
        link(math_("SUBTRACT", jac[a[0]][a[1]], jac[b[0]][b[1]]), curl.inputs[i])
    wind = vmath("SCALE", curl.outputs[0], scale=args.turbulence / NOISE_CURL_RMS)

    # Linear drag, solved exactly: v = target + (v - target) * exp(-dt / tau), tau = v_t / g.
    tau = args.terminal_speed / 9.81
    decay = math_("POWER", math.e, math_("MULTIPLY", dt, -1.0 / tau))
    target = vmath("ADD", wind, (0.0, 0.0, -9.81 * tau))
    old = read("velocity", "FLOAT_VECTOR")
    new_velocity = vmath("ADD", target, vmath("SCALE", vmath("SUBTRACT", old, target), scale=decay))
    moving = store(join.outputs[0], "velocity", "FLOAT_VECTOR", new_velocity)
    move = node("GeometryNodeSetPosition")
    link(moving, move.inputs["Geometry"])
    link(vmath("SCALE", read("velocity", "FLOAT_VECTOR"), scale=dt), move.inputs["Offset"])

    # Floor bounce: reflect position and normal velocity, take friction off the tangent.
    split_p = node("ShaderNodeSeparateXYZ")
    link(position, split_p.inputs[0])
    below = node("FunctionNodeCompare", data_type="FLOAT", operation="LESS_THAN")
    link(split_p.outputs["Z"], below.inputs[0])
    below.inputs[1].default_value = 0.0
    hit = store(move.outputs["Geometry"], "hit", "BOOLEAN", below.outputs[0])
    split_v = node("ShaderNodeSeparateXYZ")
    link(read("velocity", "FLOAT_VECTOR"), split_v.inputs[0])
    bounced = node("ShaderNodeCombineXYZ")
    link(math_("MULTIPLY", split_v.outputs["X"], 0.75), bounced.inputs["X"])
    link(math_("MULTIPLY", split_v.outputs["Y"], 0.75), bounced.inputs["Y"])
    link(math_("MULTIPLY", math_("ABSOLUTE", split_v.outputs["Z"]), args.restitution), bounced.inputs["Z"])
    hit = store(hit, "velocity", "FLOAT_VECTOR", bounced.outputs[0], selection=read("hit", "BOOLEAN"))
    mirrored = node("ShaderNodeCombineXYZ")
    link(split_p.outputs["X"], mirrored.inputs["X"])
    link(split_p.outputs["Y"], mirrored.inputs["Y"])
    link(math_("ABSOLUTE", split_p.outputs["Z"]), mirrored.inputs["Z"])
    lift = node("GeometryNodeSetPosition")
    link(hit, lift.inputs["Geometry"])
    link(read("hit", "BOOLEAN"), lift.inputs["Selection"])
    link(mirrored.outputs[0], lift.inputs["Position"])

    aged = store(lift.outputs["Geometry"], "age", "FLOAT", math_("ADD", read("age", "FLOAT"), dt))
    expired = node("FunctionNodeCompare", data_type="FLOAT", operation="GREATER_THAN")
    link(read("age", "FLOAT"), expired.inputs[0])
    link(read("life", "FLOAT"), expired.inputs[1])
    cull = node("GeometryNodeDeleteGeometry", domain="POINT")
    link(aged, cull.inputs["Geometry"])
    link(expired.outputs[0], cull.inputs["Selection"])
    link(cull.outputs["Geometry"], zone_out.inputs["Geometry"])

    # --- display: a thin prism per point, stretched along the velocity ------------------------
    streak = node("GeometryNodeMeshCylinder")
    streak.inputs["Vertices"].default_value = 5
    streak.inputs["Radius"].default_value = 1.0
    streak.inputs["Depth"].default_value = 1.0
    hot = bpy.data.materials.new("spark")
    if hot.node_tree is None:
        hot.use_nodes = True
    bsdf = hot.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0, 0, 0, 1)
    # Cooling: the shader reads "heat" (1 at birth, 0 at death) from the instance and ramps colour and power.
    tree = hot.node_tree
    heat = tree.nodes.new("ShaderNodeAttribute")
    heat.attribute_type, heat.attribute_name = "INSTANCER", "heat"
    ramp = tree.nodes.new("ShaderNodeValToRGB").color_ramp
    ramp.elements[0].position, ramp.elements[0].color = 0.0, (0.35, 0.03, 0.004, 1)
    ramp.elements[1].position, ramp.elements[1].color = 1.0, (1.0, 0.62, 0.22, 1)
    ramp.elements.new(0.55).color = (1.0, 0.24, 0.03, 1)
    ramp_node = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeValToRGB")
    power = tree.nodes.new("ShaderNodeMapRange")
    power.inputs["To Min"].default_value, power.inputs["To Max"].default_value = 0.4, 7.0
    for target in (ramp_node.inputs[0], power.inputs["Value"]):
        tree.links.new(heat.outputs["Fac"], target)
    tree.links.new(ramp_node.outputs["Color"], bsdf.inputs["Emission Color"])
    tree.links.new(power.outputs["Result"], bsdf.inputs["Emission Strength"])
    paint = node("GeometryNodeSetMaterial")
    link(streak.outputs["Mesh"], paint.inputs["Geometry"])
    paint.inputs["Material"].default_value = hot

    velocity = read("velocity", "FLOAT_VECTOR")
    align = node("FunctionNodeAlignRotationToVector", axis="Z")
    link(velocity, align.inputs["Vector"])
    size = node("ShaderNodeCombineXYZ")
    thin = random("FLOAT", 0.0012, 0.0032, 4)
    link(thin, size.inputs["X"])
    link(thin, size.inputs["Y"])
    link(math_("ADD", math_("MULTIPLY", vmath("LENGTH", velocity),
                            args.shutter / 360.0 / args.fps), 0.006), size.inputs["Z"])
    instance = node("GeometryNodeInstanceOnPoints")
    heat_left = math_("SUBTRACT", 1.0, math_("DIVIDE", read("age", "FLOAT"), read("life", "FLOAT")))
    link(store(zone_out.outputs["Geometry"], "heat", "FLOAT", heat_left), instance.inputs["Points"])
    link(paint.outputs["Geometry"], instance.inputs["Instance"])
    link(align.outputs["Rotation"], instance.inputs["Rotation"])
    link(size.outputs[0], instance.inputs["Scale"])
    output = node("NodeGroupOutput")
    link(instance.outputs["Instances"], output.inputs[0])
    return group


def build_scene(args):
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = args.fps
    scene.frame_start, scene.frame_end = 1, args.frames
    holder = bpy.data.objects.new("sparks", bpy.data.meshes.new("sparks"))
    scene.collection.objects.link(holder)
    holder.modifiers.new("simulation", "NODES").node_group = build_group(args)

    mesh = bpy.data.meshes.new("floor")
    mesh.from_pydata([(-20, -20, -0.004), (20, -20, -0.004), (20, 20, -0.004), (-20, 20, -0.004)],
                     [], [(0, 1, 2, 3)])
    dark = bpy.data.materials.new("floor")
    if dark.node_tree is None:
        dark.use_nodes = True
    bsdf = dark.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.015, 0.016, 0.02, 1)
    bsdf.inputs["Roughness"].default_value = 0.3
    mesh.materials.append(dark)
    scene.collection.objects.link(bpy.data.objects.new("floor", mesh))

    cam = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    scene.collection.objects.link(cam)
    cam.location = (0.2, -2.7, 0.8)
    cam.rotation_euler = (Vector((0.15, 0, 0.32)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.angle = math.radians(42)
    scene.camera = cam
    world = bpy.data.worlds.new("world")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.004, 0.007, 1)
    return scene, holder


def read_state(holder):
    """(point count, rounded hash) from the evaluated instances."""
    import bpy
    geometry = holder.evaluated_get(bpy.context.evaluated_depsgraph_get()).evaluated_geometry()
    cloud = geometry.instances_pointcloud()
    if cloud is None:
        return 0, hashlib.sha256().hexdigest()
    values = [0.0] * (len(cloud.points) * 3)
    cloud.attributes["velocity"].data.foreach_get("vector", values)
    text = ",".join(f"{v:.4f}" for v in values)
    return len(cloud.points), hashlib.sha256(text.encode()).hexdigest()


def run(args, jump: bool = False):
    scene, holder = build_scene(args)
    counts = []
    for frame in ([1, args.frames] if jump else range(1, args.frames + 1)):
        scene.frame_set(frame)
        count, digest = read_state(holder)
        counts.append(count)
    return scene, counts, digest


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = parse_args(argv)
    try:
        import bpy
    except ImportError:
        print("blender_sim_zone.py must run inside Blender: blender -b --python blender_sim_zone.py -- ...",
              file=sys.stderr)
        return 2
    if args.frames < 2 or args.per_frame < 1:
        print("--frames must be at least 2 and --per-frame at least 1", file=sys.stderr)
        return 2
    _, jumped, _ = run(args, jump=True)       # what a single jump to the last frame gives
    _, _, first_digest = run(args)
    scene, counts, digest = run(args)
    report = {"blender": bpy.app.version_string, "frames": args.frames, "fps": args.fps,
              "per_frame": args.per_frame, "alive": counts[-1], "peak": max(counts), "counts": counts,
              "repeatable": digest == first_digest, "digest": digest,
              "alive_if_frames_skipped": jumped[-1]}
    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.save_blend).resolve()))
    if args.still:
        width, height = (int(v) for v in args.resolution.split("x"))
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = args.samples
        scene.cycles.use_denoising = True
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(Path(args.still).resolve())
        bpy.ops.render.render(write_still=True)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("SIM_REPORT " + json.dumps(report))
    return 0 if report["repeatable"] else 1


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
