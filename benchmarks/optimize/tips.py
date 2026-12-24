"""What scene construction costs per frame. blender -b -P tips.py [-- test,test]. One `OPT` line per case: first frame, next frames, VRAM.

Every case is a fresh scene at 1920x1080, 64 fixed samples, OIDN, persistent data, with a moving camera and one moving object.
"""

import json
import math
import os
import random
import statistics
import subprocess
import sys
import time

import bpy
import numpy as np

only = sys.argv[sys.argv.index("--") + 1].split(",") if "--" in sys.argv else None
S = 64


def use_gpu():
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.refresh_devices()
    for d in p.devices:
        d.use = d.type == "OPTIX"


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


def material(name, color=(0.8, 0.3, 0.2), rough=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value, b.inputs["Roughness"].default_value = (*color, 1), rough
    return m


def base(cam=(0, -26, 12)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    use_gpu()
    s = bpy.context.scene
    s.render.engine, s.cycles.device, s.cycles.samples = "CYCLES", "GPU", S
    s.cycles.use_adaptive_sampling, s.cycles.use_denoising, s.cycles.denoising_use_gpu = False, True, True
    s.cycles.max_bounces = 6
    s.render.use_persistent_data = True
    s.render.image_settings.file_format = "JPEG"
    s.render.filepath = "/tmp/tip.jpg"
    s.world = bpy.data.worlds.new("w")
    s.world.use_nodes = True
    s.world.node_tree.nodes["Background"].inputs[0].default_value = (0.3, 0.4, 0.6, 1)
    bpy.ops.mesh.primitive_plane_add(size=200)
    c = link(bpy.data.objects.new("cam", bpy.data.cameras.new("cam")))
    s.camera = c
    t = link(bpy.data.objects.new("aim", None))
    k = c.constraints.new("TRACK_TO")
    k.target = t
    for f, dx in ((1, 0), (10, 2)):
        c.location = (cam[0] + dx, cam[1], cam[2])
        c.keyframe_insert("location", frame=f)
    sun = link(bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")))
    sun.data.energy, sun.rotation_euler = 3, (0.7, 0.2, 0.3)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(0, -6, 2))
    o = bpy.context.object
    for f, z in ((1, 2), (10, 4)):
        o.location.z = z
        o.keyframe_insert("location", frame=f)
    return s


def vram():
    r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True)
    return int(r.stdout.split()[0])


def run(test, case, note="", frames=5):
    s, times = bpy.context.scene, []
    first_sample, peak = [], [0]

    def stats(*a):
        if any(isinstance(x, str) and "Sample " in x for x in a) and len(first_sample) < len(times) + 1:
            first_sample.append(time.perf_counter() - t)
            peak[0] = max(peak[0], vram())

    bpy.app.handlers.render_stats.clear()
    bpy.app.handlers.render_stats.append(stats)
    for f in range(1, frames + 1):
        t = time.perf_counter()
        s.frame_set(f)
        bpy.ops.render.render(write_still=True)
        times.append(time.perf_counter() - t)
    row = dict(test=test, case=case, first_s=round(times[0], 2), next_s=round(statistics.median(times[1:]), 2), sync_next_s=round(statistics.median(first_sample[1:] or [0]), 2), vram_mb=peak[0], note=note)
    print("OPT " + json.dumps(row), flush=True)


def monkey(level, name="m"):
    bpy.ops.mesh.primitive_monkey_add()
    o = bpy.context.object
    m = o.modifiers.new("s", "SUBSURF")
    m.levels = m.render_levels = level
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(o)
    me.materials.append(material(name))
    return me


def spots(n, seed=1):
    r = random.Random(seed)
    side = math.ceil(math.sqrt(n))
    w = 34 / side
    return [((i % side - side / 2) * w, (i // side - side / 2) * w + 6, 0.6, r.random() * 6.28, min(1, w * 0.45)) for i in range(n)]


def t_instancing():
    for case in ("linked objects", "real copies"):
        base()
        me = monkey(4)
        for x, y, z, a, k in spots(400):
            o = link(bpy.data.objects.new("i", me if case == "linked objects" else me.copy()))
            o.location, o.rotation_euler.z, o.scale = (x, y, z), a, (k, k, k)
        run("instancing", case, f"400 x {len(me.polygons) * 2} triangles")


def t_objects():
    """The same 20,000 boxes as objects, as one mesh, as geometry-nodes instances."""
    n = 20000
    for case in ("20,000 linked objects", "20,000 linked objects, joined in one mesh", "geometry nodes instances on points"):
        base()
        r = random.Random(1)
        pts = [(r.uniform(-17, 17), r.uniform(-10, 24), r.uniform(0.1, 3)) for _ in range(n)]
        mat = material("box")
        bpy.ops.mesh.primitive_cube_add(size=0.18)
        cube = bpy.context.object
        cube.data.materials.append(mat)
        if case.endswith("objects"):
            for p in pts:
                link(bpy.data.objects.new("b", cube.data)).location = p
        elif "joined" in case:
            v = np.array([v.co[:] for v in cube.data.vertices])
            f = np.array([p.vertices[:] for p in cube.data.polygons])
            P = np.array(pts)
            me = bpy.data.meshes.new("all")
            me.from_pydata((v[None] + P[:, None]).reshape(-1, 3).tolist(), [], (f[None] + 8 * np.arange(n)[:, None, None]).reshape(-1, 4).tolist())
            me.materials.append(mat)
            link(bpy.data.objects.new("all", me))
        else:
            me = bpy.data.meshes.new("pts")
            me.from_pydata(pts, [], [])
            o = link(bpy.data.objects.new("pts", me))
            g = bpy.data.node_groups.new("inst", "GeometryNodeTree")
            g.interface.new_socket("G", in_out="INPUT", socket_type="NodeSocketGeometry")
            g.interface.new_socket("G", in_out="OUTPUT", socket_type="NodeSocketGeometry")
            i, out, ins, obj = (g.nodes.new(k) for k in ("NodeGroupInput", "NodeGroupOutput", "GeometryNodeInstanceOnPoints", "GeometryNodeObjectInfo"))
            obj.inputs["Object"].default_value, obj.inputs["As Instance"].default_value = cube, True
            g.links.new(i.outputs[0], ins.inputs["Points"])
            g.links.new(obj.outputs["Geometry"], ins.inputs["Instance"])
            g.links.new(ins.outputs[0], out.inputs[0])
            o.modifiers.new("g", "NODES").node_group = g
        run("many objects", case)


def t_subdivision():
    """A deforming object forces a rebuild at every frame: subdivision then costs time per frame."""
    for moving in (False, True):
        for level in (2, 4, 6, 7):
            base()
            bpy.ops.mesh.primitive_monkey_add(size=9, location=(0, 4, 4))
            o = bpy.context.object
            o.data.materials.append(material("m"))
            if moving:
                w = o.modifiers.new("w", "WAVE")
                w.height, w.speed = 0.1, 0.5
            m = o.modifiers.new("s", "SUBSURF")
            m.levels = m.render_levels = level
            run("subdivision", f"level {level}, {'deforming' if moving else 'rigid'}", f"{968 * 4**level} triangles")


def t_lights():
    for n in (1, 16, 128, 1024):
        for tree in (True, False):
            s = base()
            bpy.data.objects["sun"].data.energy = 0.2
            s.cycles.use_light_tree = tree
            me = monkey(2)
            for x, y, z, _a, _k in spots(100):
                link(bpy.data.objects.new("i", me)).location = (x, y, z)
            r = random.Random(2)
            for _ in range(n):
                li = bpy.data.lights.new("p", "POINT")
                li.energy, li.color, li.shadow_soft_size = 4000 / n, (1, r.random(), r.random()), 0.1
                link(bpy.data.objects.new("p", li)).location = (r.uniform(-16, 16), r.uniform(-10, 24), r.uniform(2, 4))
            run("lights", f"{n} lights, light tree {'on' if tree else 'off'}")


def t_hair():
    for shape in ("RIBBONS", "THICK"):
        for n in (50_000, 500_000):
            s = base((0, -9, 5))
            s.cycles_curves.shape = shape
            r = np.random.default_rng(1)
            u, z = r.random(n) * 6.283, r.random(n) * 2 - 1
            q = np.sqrt(1 - z * z)
            d = np.stack([q * np.cos(u), q * np.sin(u), z], 1)
            k = np.linspace(0, 1, 6)[None, :, None]
            pts = d[:, None] * (2 + 0.7 * k) + np.array([0, 0, -0.35]) * k**2 + r.normal(0, 0.05, (n, 1, 3)) * k + np.array([0, 0, 3])
            cu = bpy.data.hair_curves.new("h")
            cu.add_curves([6] * n)
            cu.attributes["position"].data.foreach_set("vector", pts.astype(np.float32).ravel())
            cu.attributes.new("radius", "FLOAT", "POINT").data.foreach_set("value", np.tile(np.linspace(0.006, 0.001, 6), n).astype(np.float32))
            cu.materials.append(material("h", (0.25, 0.1, 0.04)))
            link(bpy.data.objects.new("h", cu))
            run("hair", f"{n} strands, {shape.lower()}")


def t_textures():
    r = np.random.default_rng(1)
    os.makedirs("/tmp/tex", exist_ok=True)
    import cv2

    for i in range(8):
        cv2.imwrite(f"/tmp/tex/{i}.png", cv2.resize(r.integers(0, 255, (1024, 1024, 3), np.uint8), (8192, 8192), interpolation=cv2.INTER_CUBIC), [cv2.IMWRITE_PNG_COMPRESSION, 1])
    for limit in ("OFF", "4096", "2048", "1024"):
        s = base()
        s.render.use_simplify, s.cycles.texture_limit_render = limit != "OFF", limit
        for i in range(8):
            bpy.ops.mesh.primitive_cube_add(size=5, location=((i % 4 - 1.5) * 7, (i // 4) * 8, 2.5))
            m = material(f"t{i}")
            n = m.node_tree.nodes.new("ShaderNodeTexImage")
            n.image = bpy.data.images.load(f"/tmp/tex/{i}.png")
            m.node_tree.links.new(n.outputs[0], m.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
            bpy.context.object.data.materials.append(m)
        run("textures", f"8 textures of 8192 px, limit {limit}")


def t_leaves():
    """Leaf cards cut out by an alpha texture against real leaf outlines."""
    for case in ("alpha cards", "alpha cards, 2 transparent bounces", "real outline geometry"):
        s = base()
        s.cycles.transparent_max_bounces = 2 if "2 tr" in case else 8
        r = random.Random(3)
        m = material("leaf", (0.1, 0.35, 0.08))
        ring = [(math.cos(a) * 0.5 * (0.55 + 0.45 * abs(math.cos(a))), math.sin(a) * 0.25) for a in (i * math.tau / 12 for i in range(12))]
        if case.startswith("alpha"):
            nt = m.node_tree
            tc, gr, mp, ra = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeTexGradient"), nt.nodes.new("ShaderNodeMapping"), nt.nodes.new("ShaderNodeMath")
            gr.gradient_type, mp.inputs["Location"].default_value, mp.inputs["Scale"].default_value = "SPHERICAL", (-1, -1, 0), (2, 2, 2)
            ra.operation = "GREATER_THAN"
            nt.links.new(tc.outputs["UV"], mp.inputs[0])
            nt.links.new(mp.outputs[0], gr.inputs[0])
            nt.links.new(gr.outputs["Fac"], ra.inputs[0])
            nt.links.new(ra.outputs[0], nt.nodes["Principled BSDF"].inputs["Alpha"])
            ra.inputs[1].default_value = 0.1
            ring = [(-0.5, -0.25), (0.5, -0.25), (0.5, 0.25), (-0.5, 0.25)]
        vs, fs = [], []
        for _ in range(4000):
            a, b, c = r.random() * 6.28, r.random() * 3.14, (r.gauss(0, 1), r.gauss(0, 1), r.gauss(2.5, 0.8))
            ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
            fs.append(tuple(range(len(vs), len(vs) + len(ring))))
            vs += [(c[0] + x * ca - y * sa * cb, c[1] + x * sa + y * ca * cb, c[2] + y * sb) for x, y in ring]
        me = bpy.data.meshes.new("tree")
        me.from_pydata(vs, [], fs)
        if len(ring) == 4:
            uv = me.uv_layers.new()
            for i, corner in enumerate(uv.data):
                corner.uv = ((0, 0), (1, 0), (1, 1), (0, 1))[i % 4]
        me.materials.append(m)
        for x, y, _z, a, _k in spots(100):
            o = link(bpy.data.objects.new("t", me))
            o.location, o.rotation_euler.z = (x, y, 0), a
        run("leaves", case)


def t_empty():
    base()
    run("overhead", "ground, one sphere, 64 samples")
    base()
    bpy.context.scene.cycles.samples = 1
    run("overhead", "the same, 1 sample")


for name, fn in [(k[2:], v) for k, v in list(globals().items()) if k.startswith("t_")]:
    if only and name not in only:
        continue
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        print("OPT " + json.dumps({"test": name, "error": repr(e)[:300]}), flush=True)
