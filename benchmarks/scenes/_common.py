"""Small helpers shared by the benchmark scenes. Pure bpy + numpy, Blender 5.2 LTS.

`Geo` accumulates primitives into ONE mesh (few objects = fast sync), `mat()` builds Principled materials,
`node()` keeps shader code short, `key()` / `bake()` write keyframes without touching F-Curves by hand
(`action.fcurves` no longer exists since Blender 5.0).
"""

import math
import os
import random
from types import SimpleNamespace

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

TAU = math.tau


def make_ctx(fps=24, frames=120, width=1920, height=1080, seed=0):
    return SimpleNamespace(fps=fps, frames=frames, width=width, height=height, seed=seed)


def rng(ctx, salt=0):
    return random.Random(getattr(ctx, "seed", 0) * 7919 + salt)


# ---------------------------------------------------------------- colour


def hexc(h, a=1.0):
    """sRGB hex -> linear RGBA."""
    h = h.lstrip("#")
    c = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (a,)


def rgba(c):
    if isinstance(c, str):
        return hexc(c)
    return tuple(c) if len(c) == 4 else (*c, 1.0)


# ---------------------------------------------------------------- shader nodes


def node(nt, kind, ins=None, **props):
    """node(nt, "TexNoise", {"Scale": 4, "Vector": other.outputs[0]}, noise_dimensions="4D")"""
    n = nt.nodes.new(kind if kind.startswith("Shader") or kind.startswith("Node") else "ShaderNode" + kind)
    for k, v in props.items():
        setattr(n, k, v)
    for k, v in (ins or {}).items():
        s = n.inputs[k]
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, s)
        else:
            if isinstance(v, str):
                v = hexc(v)
            s.default_value = v
    return n


def math_(nt, op, a, b=0.0, c=0.0, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation, n.use_clamp = op, clamp
    for i, v in enumerate((a, b, c)):
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[i])
        else:
            n.inputs[i].default_value = v
    return n.outputs[0]


def mix(nt, fac, a, b, blend="MIX"):
    n = nt.nodes.new("ShaderNodeMix")
    n.data_type, n.blend_type = "RGBA", blend
    for s, v in ((n.inputs[0], fac), (n.inputs[6], a), (n.inputs[7], b)):
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, s)
        else:
            s.default_value = v if isinstance(v, (int, float)) else rgba(v)
    return n.outputs[2]


def ramp(nt, fac, stops, interp="LINEAR"):
    n = nt.nodes.new("ShaderNodeValToRGB")
    n.color_ramp.interpolation = interp
    el = n.color_ramp.elements
    while len(el) < len(stops):
        el.new(0.5)
    for e, (p, c) in zip(el, stops):
        e.position, e.color = p, (rgba(c) if not isinstance(c, (int, float)) else (c, c, c, 1))
    nt.links.new(fac, n.inputs[0])
    return n.outputs[0]


def new_mat(name):
    """Empty node material: returns (material, tree, output node)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    return m, nt, nt.nodes.new("ShaderNodeOutputMaterial")


def mat(name, color="#808080", rough=0.5, metal=0.0, bump=None, vary=0.0, **kw):
    """Principled material. `bump=(scale, strength)` adds noise bump, `vary` a per-object brightness jitter.
    Extra keywords are Principled inputs with underscores: coat_weight=1, emission_strength=5 ..."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    p = nt.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = rgba(color)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    for k, v in kw.items():
        s = p.inputs[" ".join(w.upper() if w == "ior" else w.capitalize() for w in k.split("_"))]
        s.default_value = rgba(v) if isinstance(v, str) else v
    if bump:
        co = node(nt, "TexCoord").outputs["Object"]
        n = node(nt, "TexNoise", {"Vector": co, "Scale": bump[0], "Detail": 6})
        b = node(nt, "Bump", {"Height": n.outputs[0], "Strength": bump[1], "Distance": 0.02})
        nt.links.new(b.outputs[0], p.inputs["Normal"])
    if vary:
        r = node(nt, "ObjectInfo").outputs["Random"]
        hsv = node(nt, "HueSaturation", {"Color": rgba(color), "Value": math_(nt, "MULTIPLY_ADD", r, 2 * vary, 1 - vary)})
        nt.links.new(hsv.outputs[0], p.inputs["Base Color"])
    m.diffuse_color = rgba(color)
    if kw.get("transmission_weight"):
        m.use_raytrace_refraction = True  # EEVEE: without it, glass shows the world instead of what is behind
    return m


def principled(m):
    return m.node_tree.nodes["Principled BSDF"]


def emit(name, color, strength=1.0):
    m, nt, out = new_mat(name)
    e = node(nt, "Emission", {"Color": rgba(color), "Strength": strength})
    nt.links.new(e.outputs[0], out.inputs[0])
    return m


# ---------------------------------------------------------------- geometry


def _M(loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
    s = (scale,) * 3 if isinstance(scale, (int, float)) else scale
    return Matrix.LocRotScale(Vector(loc), Euler(rot), Vector(s))


class Geo:
    """Accumulates primitives with several materials, then makes one object."""

    def __init__(self):
        self.v, self.f, self.mi, self.mats, self.M = [], [], [], [], Matrix.Identity(4)

    def at(self, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
        """Set the local transform applied to the next primitives."""
        self.M = _M(loc, rot, scale)
        return self

    def add(self, verts, faces, material, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0):
        if material not in self.mats:
            self.mats.append(material)
        mi, base = self.mats.index(material), len(self.v)
        A = np.array(self.M @ _M(loc, rot, scale))
        vs = np.asarray(verts, float) @ A[:3, :3].T + A[:3, 3]
        self.v.extend(vs.tolist())
        self.f.extend([tuple(i + base for i in f) for f in faces])
        self.mi.extend([mi] * len(faces))
        return self

    def box(self, size, material, loc=(0, 0, 0), rot=(0, 0, 0)):
        x, y, z = (s / 2 for s in size)
        v = [(-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z), (-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)]
        f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        return self.add(v, f, material, loc, rot)

    def lathe(self, profile, material, seg=32, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0, wob=None):
        """Revolve [(radius, z), ...] around Z. Ends with radius 0 are closed. `wob(angle)` scales the radius."""
        v, f, rings = [], [], []
        for r, z in profile:
            if r <= 1e-6:
                rings.append([len(v)])
                v.append((0, 0, z))
            else:
                rings.append(list(range(len(v), len(v) + seg)))
                for i in range(seg):
                    a = TAU * i / seg
                    k = r * (wob(a) if wob else 1)
                    v.append((k * math.cos(a), k * math.sin(a), z))
        for a, b in zip(rings, rings[1:]):
            for i in range(seg):
                j = (i + 1) % seg
                if len(a) == 1 and len(b) == 1:
                    continue
                if len(a) == 1:
                    f.append((a[0], b[j], b[i]))
                elif len(b) == 1:
                    f.append((a[i], a[j], b[0]))
                else:
                    f.append((a[i], a[j], b[j], b[i]))
        return self.add(v, f, material, loc, rot, scale)

    def cyl(self, r, h, material, loc=(0, 0, 0), rot=(0, 0, 0), seg=32, r2=None, wob=None):
        """Capped cylinder standing on loc (from z=0 to z=h)."""
        return self.lathe([(0, 0), (r, 0), (r if r2 is None else r2, h), (0, h)], material, seg, loc, rot, 1.0, wob)

    def ball(self, r, material, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), seg=24, rings=12):
        prof = [(r * math.sin(math.pi * i / rings), -r * math.cos(math.pi * i / rings)) for i in range(rings + 1)]
        prof[0], prof[-1] = (0, -r), (0, r)
        return self.lathe(prof, material, seg, loc, rot, scale)

    def tube(self, pts, r, material, seg=8, r_end=None, closed=False):
        """Swept circle along points, with parallel-transport frames."""
        P = [Vector(p) for p in pts]
        n = len(P)
        v, f = [], []
        up = Vector((0, 0, 1))
        T0 = (P[1] - P[0]).normalized()
        if abs(T0.dot(up)) > 0.95:
            up = Vector((1, 0, 0))
        N = T0.cross(up).normalized()
        for i, p in enumerate(P):
            a, b = P[(i - 1) % n if closed else max(i - 1, 0)], P[(i + 1) % n if closed else min(i + 1, n - 1)]
            T = (b - a).normalized()
            N = (N - T * N.dot(T)).normalized()
            B = T.cross(N)
            rr = r if r_end is None else r + (r_end - r) * i / (n - 1)
            for k in range(seg):
                an = TAU * k / seg
                v.append(p + (N * math.cos(an) + B * math.sin(an)) * rr)
        for i in range(n if closed else n - 1):
            for k in range(seg):
                a, b = i * seg, ((i + 1) % n) * seg
                f.append((a + k, a + (k + 1) % seg, b + (k + 1) % seg, b + k))
        if not closed:
            f.append(tuple(reversed(range(seg))))
            f.append(tuple(range((n - 1) * seg, n * seg)))
        return self.add(v, f, material)

    def prism(self, poly, h, material, loc=(0, 0, 0), rot=(0, 0, 0)):
        """Extrude a counter-clockwise 2D polygon from z=0 to z=h."""
        n = len(poly)
        v = [(x, y, 0) for x, y in poly] + [(x, y, h) for x, y in poly]
        f = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
        f += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        return self.add(v, f, material, loc, rot)

    def leaf(self, length, width, material, loc=(0, 0, 0), yaw=0.0, pitch=0.6, bend=1.2, seg=6, fold=0.25, tip=0.6):
        """A curved leaf that starts at loc. pitch = start elevation, bend = total downward curl (radians)."""
        v, f = [], []
        x = z = 0.0
        d = Vector((math.cos(yaw), math.sin(yaw), 0))
        s = Vector((-math.sin(yaw), math.cos(yaw), 0))
        o = Vector(loc)
        for i in range(seg + 1):
            t = i / seg
            a = pitch - bend * t
            w = width * 0.5 * math.sin(math.pi * min(t**tip, 1.0) * 0.97 + 0.03 * math.pi) if i < seg else width * 0.01
            c = o + d * x + Vector((0, 0, z))
            up = Vector((-math.sin(a) * d.x, -math.sin(a) * d.y, math.cos(a)))
            v += [c - s * w + up * w * fold, c, c + s * w + up * w * fold]
            x += math.cos(a) * length / seg
            z += math.sin(a) * length / seg
        for i in range(seg):
            b = 3 * i
            f += [(b, b + 1, b + 4, b + 3), (b + 1, b + 2, b + 5, b + 4)]
        return self.add(v, f, material)

    def mesh(self, name, smooth=True, sharp=35):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        for m in self.mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.mi)
        me.polygons.foreach_set("use_smooth", [smooth] * len(self.f))
        me.update()
        if smooth and sharp:
            me.set_sharp_from_angle(angle=math.radians(sharp))
        return me

    def obj(self, name, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0, bevel=0.0, segments=2, parent=None, **kw):
        o = add_obj(name, self.mesh(name, **kw), loc, rot, scale, parent)
        if bevel:
            add_bevel(o, bevel, segments)
        return o


def add_obj(name, data=None, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0, parent=None, coll=None):
    o = bpy.data.objects.new(name, data)
    (coll or bpy.context.scene.collection).objects.link(o)
    o.location, o.rotation_euler = loc, rot
    o.scale = (scale,) * 3 if isinstance(scale, (int, float)) else scale
    if parent:
        o.parent = parent
    return o


def add_bevel(o, width, segments=2, angle=35):
    b = o.modifiers.new("Bevel", "BEVEL")
    b.width, b.segments, b.limit_method, b.angle_limit = width, segments, "ANGLE", math.radians(angle)
    b.harden_normals, b.use_clamp_overlap = True, True
    return b


def np_mesh(name, verts, faces, material=None, smooth=True):
    """Fast mesh from numpy arrays: verts (N,3), faces (M,3|4)."""
    verts, faces = np.asarray(verts, np.float32), np.asarray(faces, np.int32)
    me = bpy.data.meshes.new(name)
    k = faces.shape[1]
    me.vertices.add(len(verts))
    me.vertices.foreach_set("co", verts.ravel())
    me.loops.add(faces.size)
    me.loops.foreach_set("vertex_index", faces.ravel())
    me.polygons.add(len(faces))
    me.polygons.foreach_set("loop_start", np.arange(0, faces.size, k, dtype=np.int32))
    me.polygons.foreach_set("use_smooth", np.full(len(faces), smooth))
    if material:
        me.materials.append(material)
    me.update(calc_edges=True)
    return me


def rounded_rect(w, h, r, seg=8):
    pts = []
    for cx, cy, a0 in ((w / 2 - r, h / 2 - r, 0), (r - w / 2, h / 2 - r, 90), (r - w / 2, r - h / 2, 180), (w / 2 - r, r - h / 2, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def font(name="Inter.woff2"):
    """A font shipped with Blender (no download): Inter.woff2, DejaVuSansMono.woff2, Noto*."""
    path = os.path.join(bpy.utils.system_resource("DATAFILES", path="fonts"), name)
    return bpy.data.fonts.load(path, check_existing=True)


def text(name, body, size=1.0, material=None, extrude=0.05, bevel=0.0, bold=0.0, align="CENTER", loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body, cu.size, cu.extrude, cu.bevel_depth, cu.offset = body, size, extrude, bevel, bold
    cu.font = font()
    cu.align_x, cu.align_y = align, "CENTER"
    if material:
        cu.materials.append(material)
    return add_obj(name, cu, loc, rot, parent=parent)


# ---------------------------------------------------------------- animation


def key(o, path, frame, value, interp="BEZIER"):
    """Insert one key; works on any ID or bone with an animatable path."""
    ed = bpy.context.preferences.edit
    old = ed.keyframe_new_interpolation_type
    ed.keyframe_new_interpolation_type = interp
    if path.startswith("["):
        o[path[2:-2]] = value
    else:
        setattr(o, path, value)
    o.keyframe_insert(data_path=path, frame=frame)
    ed.keyframe_new_interpolation_type = old


def bake(o, path, fn, ctx, step=1):
    """Key fn(t) with t in 0..1 on every `step` frames, linearly interpolated."""
    fr = list(range(1, ctx.frames + 1, step))
    if fr[-1] != ctx.frames:
        fr.append(ctx.frames)
    for f in fr:
        key(o, path, f, fn((f - 1) / max(ctx.frames - 1, 1)), "LINEAR")


def smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * t * (t * (6 * t - 15) + 10)


def lerp(a, b, t):
    if isinstance(a, (int, float)):
        return a + (b - a) * t
    return tuple(x + (y - x) * t for x, y in zip(a, b))


# ---------------------------------------------------------------- camera, light, scene


def camera(lens=50, fstop=None, focus=None, ortho=None, clip=(0.05, 1000)):
    cd = bpy.data.cameras.new("Camera")
    cd.lens, cd.clip_start, cd.clip_end = lens, *clip
    if ortho:
        cd.type, cd.ortho_scale = "ORTHO", ortho
    if fstop:
        cd.dof.use_dof = True
        cd.dof.aperture_fstop = fstop
        if focus is not None:
            cd.dof.focus_object = focus
    o = add_obj("Camera", cd)
    bpy.context.scene.camera = o
    return o


def look(loc, target, roll=0.0):
    """Euler that makes a camera (or a light) at loc look at target."""
    q = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y")
    return (q.to_matrix().to_4x4() @ Matrix.Rotation(roll, 4, "Z")).to_euler()


def cam_path(cam, pos, target, ctx, step=2):
    """pos(t), target(t) -> baked location and rotation (Euler kept continuous)."""
    prev = None
    fr = sorted(set(range(1, ctx.frames + 1, step)) | {ctx.frames})
    for f in fr:
        t = (f - 1) / max(ctx.frames - 1, 1)
        p = pos(t)
        e = look(p, target(t))
        if prev:
            e.make_compatible(prev)
        prev = e
        key(cam, "location", f, p, "BEZIER")
        key(cam, "rotation_euler", f, e, "BEZIER")


def light(kind, loc, energy, color=(1, 1, 1), size=1.0, target=None, rot=(0, 0, 0), size_y=None, name=None, **kw):
    ld = bpy.data.lights.new(name or kind.title(), kind)
    ld.energy, ld.color = energy, rgba(color)[:3]
    if kind == "AREA":
        ld.size = size
        if size_y:
            ld.shape, ld.size_y = "RECTANGLE", size_y
    elif kind == "SUN":
        ld.angle = size
    else:
        ld.shadow_soft_size = size
    for k, v in kw.items():
        setattr(ld, k, v)
    return add_obj(ld.name, ld, loc, look(loc, target) if target is not None else rot)


def world(color="#101010", strength=1.0, camera_color=None):
    """Flat world; `camera_color` is what the camera sees (a plain backdrop) while `color` lights the scene."""
    w = bpy.data.worlds.new("World")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = node(nt, "Background", {"Color": rgba(color), "Strength": strength})
    last = bg
    if camera_color:
        bg2 = node(nt, "Background", {"Color": rgba(camera_color)})
        last = node(nt, "MixShader", {0: node(nt, "LightPath").outputs["Is Camera Ray"], 1: bg.outputs[0], 2: bg2.outputs[0]})
    nt.links.new(last.outputs[0], out.inputs[0])
    return w, nt, bg


def setup(ctx, look_="AgX - Medium High Contrast", view="AgX", exposure=0.0, **cycles):
    """Frame range, colour management and the light-path limits that belong to the scene (not the quality preset)."""
    s = bpy.context.scene
    s.frame_start, s.frame_end = 1, ctx.frames
    s.render.fps = ctx.fps
    s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = ctx.width, ctx.height, 100
    s.view_settings.view_transform = view
    if view == "AgX":
        s.view_settings.look = look_
    s.view_settings.exposure = exposure
    for k, v in cycles.items():
        setattr(s.cycles, k, v)
    return s


def fbm(x, y, octaves=6, seed=0, lac=2.0, gain=0.5, ridged=False):
    """Vectorised gradient noise (numpy), about -1..1."""
    r = np.random.default_rng(seed)
    perm = r.permutation(512)
    ang = r.random(512) * TAU
    gx, gy = np.cos(ang), np.sin(ang)

    def noise(x, y):
        xi, yi = np.floor(x).astype(int), np.floor(y).astype(int)
        xf, yf = x - xi, y - yi
        u, v = xf**3 * (xf * (xf * 6 - 15) + 10), yf**3 * (yf * (yf * 6 - 15) + 10)

        def g(ix, iy, dx, dy):
            h = perm[(perm[ix & 511] + iy) & 511]
            return gx[h] * dx + gy[h] * dy

        a, b = g(xi, yi, xf, yf), g(xi + 1, yi, xf - 1, yf)
        c, d = g(xi, yi + 1, xf, yf - 1), g(xi + 1, yi + 1, xf - 1, yf - 1)
        return ((a + (b - a) * u) * (1 - v) + (c + (d - c) * u) * v) * 1.5

    out, amp, tot = 0.0, 1.0, 0.0
    for i in range(octaves):
        n = noise(x + 17.3 * i, y - 9.1 * i)
        out = out + amp * ((1 - 2 * np.abs(n)) if ridged else n)
        tot += amp
        x, y, amp = x * lac, y * lac, amp * gain
    return out / tot


def scatter(name, points, rots, scales, index, collection, parent=None):
    """Instance the objects of `collection` on points with Geometry Nodes (cheap for 100k+ instances)."""
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(points))
    me.vertices.foreach_set("co", np.asarray(points, np.float32).ravel())
    for n, kind, data, field in (("rot", "FLOAT_VECTOR", rots, "vector"), ("scl", "FLOAT", scales, "value"), ("idx", "INT", index, "value")):
        a = me.attributes.new(n, kind, "POINT")
        a.data.foreach_set(field, np.asarray(data, np.int32 if kind == "INT" else np.float32).ravel())
    o = add_obj(name, me, parent=parent)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = ng.nodes.new, ng.links.new
    gi, go = N("NodeGroupInput"), N("NodeGroupOutput")
    ci = N("GeometryNodeCollectionInfo")
    ci.inputs["Collection"].default_value = collection
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True
    iop = N("GeometryNodeInstanceOnPoints")
    iop.inputs["Pick Instance"].default_value = True
    m2p = N("GeometryNodeMeshToPoints")
    L(gi.outputs[0], m2p.inputs[0])
    L(m2p.outputs[0], iop.inputs["Points"])
    L(ci.outputs[0], iop.inputs["Instance"])
    for n, kind, sock in (("rot", "FLOAT_VECTOR", "Rotation"), ("scl", "FLOAT", "Scale"), ("idx", "INT", "Instance Index")):
        a = N("GeometryNodeInputNamedAttribute")
        a.data_type = kind
        a.inputs["Name"].default_value = n
        out = a.outputs["Attribute"]
        if n == "rot":
            e = N("FunctionNodeEulerToRotation")
            L(out, e.inputs[0])
            out = e.outputs[0]
        L(out, iop.inputs[sock])
    L(iop.outputs[0], go.inputs[0])
    o.modifiers.new("Scatter", "NODES").node_group = ng
    return o


def hidden_collection(name):
    """Collection for instance sources: excluded from the view layer, still usable by Collection Info."""
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    bpy.context.view_layer.layer_collection.children[name].exclude = True
    return c
