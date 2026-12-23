"""Glass still life in hard back light: refraction, dispersion and coloured caustics on a pastel table.

Cost driver: long specular paths and transparent bounces, caustics found by brute-force path tracing (hard to denoise).
"""

import math

import _common as C
import bmesh
import bpy

SAMPLES = 1024
BANDS = (  # RGB weight, relative refraction: six bands that add up to white
    ((0.50, 0.00, 0.00), -1.0),
    ((0.42, 0.14, 0.00), -0.6),
    ((0.08, 0.40, 0.00), -0.2),
    ((0.00, 0.40, 0.14), 0.2),
    ((0.00, 0.06, 0.44), 0.6),
    ((0.00, 0.00, 0.42), 1.0),
)


def dispersive(name, tint="#FFFFFF", ior=1.5, spread=0.045, rough=0.0):
    """Cycles has no spectral dispersion: add one glass lobe per colour band, each with its own IOR."""
    m, nt, out = C.new_mat(name)
    m.use_raytrace_refraction = True  # EEVEE only
    t, last = C.rgba(tint), None
    for (r, g, b), k in BANDS:
        n = C.node(nt, "BsdfGlass", {"Color": (r * t[0], g * t[1], b * t[2], 1), "Roughness": rough, "IOR": ior + spread * k})
        last = n if last is None else C.node(nt, "AddShader", {0: last.outputs[0], 1: n.outputs[0]})
    nt.links.new(last.outputs[0], out.inputs[0])
    return m


def gem(name, m, r, subdiv=1, bevel=0.03, squash=1.0):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=r)
    for v in bm.verts:
        v.co.z *= squash
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    o = C.add_obj(name, me)
    if bevel:
        C.add_bevel(o, bevel, 3, 5)
    return o


def build(ctx):
    F = ctx.frames
    C.setup(ctx, exposure=0.0, max_bounces=24, diffuse_bounces=3, glossy_bounces=8, transmission_bounces=24, transparent_max_bounces=24,
            caustics_reflective=True, caustics_refractive=True, blur_glossy=0.0, sample_clamp_indirect=0.0)  # fmt: skip
    C.world("#CFE0FF", 0.22)

    # table: one sheet that fades from peach to lilac
    m, nt, out = C.new_mat("Table")
    co = C.node(nt, "SeparateXYZ", {0: C.node(nt, "TexCoord").outputs["Object"]})
    col = C.ramp(nt, C.math_(nt, "MULTIPLY_ADD", co.outputs[1], 0.1, 0.45), [(0.0, "#D98F6E"), (0.42, "#DDA595"), (0.75, "#A98DB8"), (1.0, "#6E66A6")])
    p = C.node(nt, "BsdfPrincipled", {"Base Color": col, "Roughness": 0.6})
    nt.links.new(p.outputs[0], out.inputs[0])
    n, prof = 24, [(-12, 0.0)]
    prof += [(5 + 3 * math.sin(a), 3 - 3 * math.cos(a)) for a in (math.pi / 2 * i / n for i in range(n + 1))]
    prof += [(8, 12)]
    v = [(x, y, z) for y, z in prof for x in (-18, 18)]
    C.Geo().add(v, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(prof) - 1)], m).obj("Table", sharp=0)

    clear = dispersive("Crystal", ior=1.52, spread=0.075)
    rose = dispersive("Rose glass", "#FF9FB4", 1.5, 0.06)
    aqua = dispersive("Aqua glass", "#8FE3E8", 1.5, 0.06)
    amber = dispersive("Amber glass", "#FFC061", 1.5, 0.04)
    violet = dispersive("Violet glass", "#B9A2FF", 1.52, 0.065)
    gold = C.mat("Gold", "#F2B661", 0.12, 1.0)

    def spin(o, a0, a1):
        x, y, _ = o.rotation_euler
        C.key(o, "rotation_euler", 1, (x, y, a0), "LINEAR")
        C.key(o, "rotation_euler", F, (x, y, a1), "LINEAR")

    # fluted column
    seg = 160
    g = C.Geo().lathe([(0, 0), (0.42, 0), (0.42, 2.05), (0, 2.05)], aqua, seg, wob=lambda a: 1 + 0.055 * math.cos(a * 16))
    o = g.obj("Fluted column", (-1.35, 0.75, 0.002), bevel=0.03, segments=3, sharp=50)
    spin(o, 0, 1.2)
    # crystal ball on a gold ring
    C.Geo().tube([(0.34 * math.cos(a), 0.34 * math.sin(a), 0.05) for a in (C.TAU * i / 96 for i in range(96))], 0.05, gold, 20, closed=True).obj("Gold ring", (0.15, 0.1, 0), sharp=0)
    C.Geo().ball(0.78, clear, seg=128, rings=64).obj("Crystal ball", (0.15, 0.1, 0.835), sharp=0)
    # faceted gem balanced on a rose cylinder
    C.Geo().cyl(0.55, 0.62, rose, seg=128).obj("Rose drum", (1.75, 0.55, 0.002), bevel=0.06, segments=5)
    o = gem("Gem", violet, 0.56, 1, 0.012, 1.12)
    o.location = (1.75, 0.55, 1.18)
    o.rotation_euler = (0.32, 0.2, 0)
    spin(o, 0, math.pi)
    # leaning prism, ribbed disc, torus and marbles
    tri = [(0.42 * math.cos(a), 0.42 * math.sin(a)) for a in (math.radians(90 + 120 * i) for i in range(3))]
    o = C.Geo().prism(tri, 1.9, clear, (0, 0.95, 0), (math.pi / 2, 0, 0)).obj("Prism", (-1.1, -1.5, 0.225), (0, 0, 1.2), bevel=0.015, segments=2)
    spin(o, 1.0, 1.35)
    C.Geo().tube([(0.36 * math.cos(a), 0.36 * math.sin(a), 0) for a in (C.TAU * i / 96 for i in range(96))], 0.15, amber, 40, closed=True).obj("Amber torus", (1.35, -1.15, 0.152), sharp=0)
    disc = C.add_obj("Disc", None, (-2.4, -0.2, 0.86))
    disc.rotation_euler = (math.pi / 2, 0, 0.5)
    prof = [(0, -0.07)] + [(0.84 * i / 48, -0.07 - 0.028 * math.cos(i * math.pi / 3)) for i in range(1, 48)] + [(0.86, 0)]
    prof += [(0.84 * i / 48, 0.07 + 0.028 * math.cos(i * math.pi / 3)) for i in range(47, 0, -1)] + [(0, 0.07)]
    d = C.Geo().lathe(prof, rose, 160).obj("Ripple disc", parent=disc, sharp=0)
    del d
    C.key(disc, "rotation_euler", 1, (math.pi / 2, 0, 0.75))
    C.key(disc, "rotation_euler", F, (math.pi / 2, 0, 0.15))
    marbles = ((2.35, -0.75, 0.2, aqua, 0.5), (0.3, -1.8, 0.13, violet, 0.45), (2.75, -1.35, 0.12, clear, 0.5), (-2.9, -1.7, 0.2, amber, 0.4), (-2.2, 1.6, 0.3, violet, 0.2), (3.1, 0.9, 0.34, clear, -0.2))
    for x, y, r, mm, dx in marbles:
        o = C.Geo().ball(r, mm, seg=64, rings=32).obj("Marble", (x, y, r + 0.002), sharp=0)
        C.key(o, "location", 1, (x, y, r + 0.002))
        C.key(o, "location", F, (x + dx, y - abs(dx) * 0.3, r + 0.002))

    # hard, low back light: small enough for crisp shapes, big enough for path tracing to find it
    sun = C.light("AREA", (-3.4, 4.9, 6.6), 2400, "#FFF0DC", 0.6, (0, 0, 0.4), shape="DISK", name="Back light")
    C.key(sun, "location", 1, (-3.9, 4.6, 6.6))
    C.key(sun, "location", F, (-2.2, 5.4, 6.6))
    C.light("AREA", (6, -2, 6), 60, "#D9E4FF", 4, (0, 0, 0.5), name="Fill")

    focus = C.add_obj("Focus", None, (0.1, -0.45, 0.8))
    cam = C.camera(57, 4.0, focus)

    def pos(t):
        a = math.radians(C.lerp(-103, -80, C.smooth(t)))
        return (9.9 * math.cos(a), 9.9 * math.sin(a), C.lerp(5.6, 4.8, C.smooth(t)))

    C.cam_path(cam, pos, lambda t: (0.1, -0.1, 0.78), ctx)
