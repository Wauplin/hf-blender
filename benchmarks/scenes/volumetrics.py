"""Volumetrics: a lighthouse sweeping two beams through sea fog at blue hour.

Cost driver: heterogeneous volume scattering lit by narrow moving spots and small lamps. Needs samples more than memory.
"""

import math

import _common as C
import numpy as np

SAMPLES = 512
LX, LY, LAMP = 9.0, 6.0, 31.2  # lighthouse position, height of the light above the sea


def island(x, y):
    """Height of the rock above the sea, metres."""
    d = np.sqrt(((x - 13) / 30) ** 2 + ((y - 9) / 19) ** 2)
    rough = C.fbm(x * 0.07, y * 0.07, 7, 11, ridged=True) * 0.65 + C.fbm(x * 0.3, y * 0.3, 5, 5) * 0.25
    plateau = np.clip(1.25 - d, -1, 0.55) / 0.55
    h = 9.5 * plateau * (0.72 + 0.6 * rough * (1.0 - 0.62 * np.clip(plateau, 0, 1) ** 2)) + 1.6 * rough
    flat = np.exp(-(((x - LX) / 7.0) ** 2 + ((y - LY) / 7.0) ** 2) ** 2)
    flat = np.maximum(flat, np.exp(-(((x - 21) / 8.0) ** 2 + ((y - 5) / 7.5) ** 2) ** 2))
    return h * (1 - flat) + 9.2 * flat


def fog(ctx):
    m, nt, out = C.new_mat("Sea fog")
    co = C.node(nt, "TexCoord").outputs["Object"]
    mp = C.node(nt, "Mapping", {"Vector": co, "Scale": (0.030, 0.030, 0.075)})
    C.key(mp.inputs["Location"], "default_value", 1, (0, 0, 0), "LINEAR")
    C.key(mp.inputs["Location"], "default_value", ctx.frames, (0.055 * ctx.frames / ctx.fps, 0.02 * ctx.frames / ctx.fps, 0.0), "LINEAR")
    n = C.node(nt, "TexNoise", {"Vector": mp.outputs[0], "Scale": 1.0, "Detail": 5, "Roughness": 0.58, "Distortion": 0.35})
    z = C.math_(nt, "ADD", C.node(nt, "SeparateXYZ", {0: co}).outputs[2], 28.5)  # metres above the sea
    low = C.math_(nt, "EXPONENT", C.math_(nt, "MULTIPLY", z, -0.16))  # a bank lying on the water
    wisps = C.node(nt, "MapRange", {0: n.outputs[0], 1: 0.42, 2: 0.72}, interpolation_type="SMOOTHSTEP").outputs[0]
    high = C.math_(nt, "MULTIPLY_ADD", wisps, 0.0105, 0.0022)
    dens = C.math_(nt, "MULTIPLY_ADD", C.math_(nt, "MULTIPLY", low, C.math_(nt, "MULTIPLY_ADD", wisps, 1.0, 0.06)), 0.034, high)
    v = C.node(nt, "VolumePrincipled", {"Color": "#E9F0FA", "Density": dens, "Anisotropy": 0.45, "Absorption Color": (0, 0, 0, 1)})
    nt.links.new(v.outputs[0], out.inputs["Volume"])
    return m


def sea():
    m = C.mat("Sea", "#0B2A38", 0.08, specular_ior_level=0.5, ior=1.333)
    nt, p = m.node_tree, C.principled(m)
    co = C.node(nt, "NewGeometry").outputs["Position"]
    s = C.node(nt, "SeparateXYZ", {0: co})
    ex = C.math_(nt, "DIVIDE", C.math_(nt, "SUBTRACT", s.outputs[0], 13.0), 30.0)
    ey = C.math_(nt, "DIVIDE", C.math_(nt, "SUBTRACT", s.outputs[1], 9.0), 19.0)
    d = C.math_(nt, "SQRT", C.math_(nt, "ADD", C.math_(nt, "MULTIPLY", ex, ex), C.math_(nt, "MULTIPLY", ey, ey)))
    near = C.node(nt, "MapRange", {0: d, 1: 1.62, 2: 1.22}, interpolation_type="SMOOTHSTEP").outputs[0]
    n = C.node(nt, "TexNoise", {"Vector": co, "Scale": 0.55, "Detail": 9, "Roughness": 0.68, "Distortion": 1.2})
    f = C.node(nt, "MapRange", {0: C.math_(nt, "ADD", n.outputs[0], C.math_(nt, "MULTIPLY", near, 0.3)), 1: 0.68, 2: 0.84}, interpolation_type="SMOOTHSTEP").outputs[0]
    f = C.math_(nt, "MULTIPLY", f, near)
    nt.links.new(C.mix(nt, f, "#0B2A38", "#C9DCE2"), p.inputs["Base Color"])
    nt.links.new(C.math_(nt, "MULTIPLY_ADD", f, 0.7, 0.07), p.inputs["Roughness"])
    b = C.node(nt, "Bump", {"Height": C.node(nt, "TexNoise", {"Vector": co, "Scale": 2.2, "Detail": 6}).outputs[0], "Strength": 0.25, "Distance": 0.06})
    nt.links.new(b.outputs[0], p.inputs["Normal"])
    return m


def build(ctx):
    F = ctx.frames
    C.setup(ctx, look_="AgX - High Contrast", exposure=1.0, max_bounces=8, diffuse_bounces=3, glossy_bounces=4, transmission_bounces=6, volume_bounces=2, transparent_max_bounces=16,
            caustics_reflective=False, caustics_refractive=False, sample_clamp_indirect=8.0)  # fmt: skip

    # ---- sky: afterglow at the horizon, stars and a hazy moon
    w, nt, bg = C.world()
    co = C.node(nt, "TexCoord").outputs["Generated"]
    z = C.node(nt, "SeparateXYZ", {0: co}).outputs[2]
    sky = C.ramp(nt, C.math_(nt, "ADD", z, 0.02), [(0.0, "#C98573"), (0.07, "#8F7A92"), (0.2, "#4A6191"), (0.45, "#22386A"), (1.0, "#0D1836")])
    vo = C.node(nt, "TexVoronoi", {"Vector": co, "Scale": 130.0})
    star = C.node(nt, "MapRange", {0: vo.outputs["Distance"], 1: 0.085, 2: 0.02}).outputs[0]
    star = C.math_(nt, "MULTIPLY", star, C.math_(nt, "POWER", C.node(nt, "SeparateColor", {0: vo.outputs["Color"]}).outputs[0], 6.0))
    star = C.math_(nt, "MULTIPLY", star, C.node(nt, "MapRange", {0: z, 1: 0.12, 2: 0.4}).outputs[0])
    md = C.look((0, 0, 0), (-0.33, 1.0, 0.30)).to_matrix() @ C.Vector((0, 0, -1))
    dm = C.node(nt, "VectorMath", {0: co, 1: tuple(md)}, operation="DOT_PRODUCT").outputs["Value"]
    disc = C.node(nt, "MapRange", {0: dm, 1: 0.99962, 2: 0.99973}).outputs[0]
    halo = C.math_(nt, "POWER", C.math_(nt, "MAXIMUM", dm, 0.0), 90.0)
    clouds = C.node(nt, "TexNoise", {"Vector": C.node(nt, "Mapping", {"Vector": co, "Scale": (2.2, 2.2, 9.0)}).outputs[0], "Scale": 1.6, "Detail": 9, "Roughness": 0.6})
    cf = C.node(nt, "MapRange", {0: clouds.outputs[0], 1: 0.47, 2: 0.7}, interpolation_type="SMOOTHSTEP").outputs[0]
    sky = C.mix(nt, C.math_(nt, "MULTIPLY", cf, 0.75), sky, C.ramp(nt, z, [(0.0, "#D9917A"), (0.18, "#6F6C93"), (0.5, "#26365F")]))
    clear = C.math_(nt, "SUBTRACT", 1.0, cf)
    lum = C.math_(nt, "MULTIPLY", C.math_(nt, "ADD", C.math_(nt, "MULTIPLY", disc, 5.0), C.math_(nt, "MULTIPLY", star, 2.5)), clear)
    lum = C.math_(nt, "MULTIPLY_ADD", halo, 0.35, lum)
    sky = C.mix(nt, 1.0, sky, C.node(nt, "CombineColor", {0: lum, 1: lum, 2: lum}).outputs[0], "ADD")
    nt.links.new(sky, bg.inputs[0])
    bg.inputs[1].default_value = 0.34
    moon = C.light("SUN", (0, 0, 0), 1.1, "#BFD2FF", math.radians(1.0), name="Moon")
    moon.rotation_euler = C.look(tuple(md), (0, 0, 0))
    C.light("SUN", (0, 0, 0), 0.4, "#8FB0F0", 1.2, rot=C.look((-0.75, -0.55, 0.6), (0, 0, 0)), name="Sky glow")

    # ---- sea
    me = C.Geo().add([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [(0, 1, 2, 3)], sea())
    o = me.obj("Sea", (-224, -112, 0))
    oc = o.modifiers.new("Ocean", "OCEAN")
    oc.geometry_mode, oc.spatial_size, oc.resolution, oc.viewport_resolution = "GENERATE", 64, 11, 11
    oc.repeat_x, oc.repeat_y = 7, 8
    oc.wave_scale, oc.wind_velocity, oc.choppiness, oc.wave_alignment, oc.random_seed = 0.85, 9.0, 1.05, 0.35, 4
    C.key(oc, "time", 1, 2.0, "LINEAR")
    C.key(oc, "time", F, 2.0 + 0.8 * F / ctx.fps, "LINEAR")

    # ---- rock
    N = 620
    X, Y = np.meshgrid(np.linspace(-34, 60, N), np.linspace(-26, 44, N))
    Z = island(X, Y)
    dx = 1.1 * C.fbm(X * 0.25 + 9, Y * 0.25 + Z * 0.2, 4, 21)
    v = np.stack([X + dx, Y + dx[::-1] * 0.6, Z], -1).reshape(-1, 3)
    i = np.arange(N * N).reshape(N, N)
    f = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    f = f[(Z[:-1, :-1].reshape(-1) > -4)]
    rock = C.mat("Rock", "#3A3733", 0.8)
    rt, p = rock.node_tree, C.principled(rock)
    g = C.node(rt, "NewGeometry")
    nz = C.node(rt, "SeparateXYZ", {0: g.outputs["Normal"]}).outputs[2]
    pz = C.node(rt, "SeparateXYZ", {0: g.outputs["Position"]}).outputs[2]
    nn = C.node(rt, "TexNoise", {"Vector": g.outputs["Position"], "Scale": 0.9, "Detail": 12, "Roughness": 0.7})
    c = C.ramp(rt, nn.outputs[0], [(0.3, "#23211F"), (0.55, "#4B4640"), (0.75, "#6E665C")])
    gr = C.math_(rt, "MULTIPLY", C.node(rt, "MapRange", {0: nz, 1: 0.72, 2: 0.9}).outputs[0], C.node(rt, "MapRange", {0: C.math_(rt, "MULTIPLY_ADD", nn.outputs[0], 3.0, pz), 1: 5.6, 2: 7.2}).outputs[0])
    c = C.mix(rt, gr, c, "#4A5A2C")
    wet = C.node(rt, "MapRange", {0: C.math_(rt, "MULTIPLY_ADD", nn.outputs[0], 1.6, pz), 1: 3.0, 2: 1.8}).outputs[0]
    rt.links.new(C.mix(rt, wet, c, "#0E0F10"), p.inputs["Base Color"])
    rt.links.new(C.math_(rt, "MULTIPLY_ADD", wet, -0.55, 0.85), p.inputs["Roughness"])
    b = C.node(rt, "Bump", {"Height": nn.outputs[0], "Strength": 0.9, "Distance": 0.35})
    rt.links.new(b.outputs[0], p.inputs["Normal"])
    C.add_obj("Rock", C.np_mesh("Rock", v, f, rock))

    # ---- lighthouse
    white = C.mat("Whitewash", "#ECE7DC", 0.7, bump=(1.6, 0.35))
    red = C.mat("Red paint", "#B2281F", 0.42, bump=(2.0, 0.2))
    iron = C.mat("Black iron", "#15171B", 0.4, 0.6)
    copper = C.mat("Copper roof", "#4E8C7A", 0.5, 0.4, bump=(3, 0.3))
    lens = C.emit("Lens", "#FFE3AE", 90)
    win = C.emit("Lit window", "#FFB45A", 9)
    T = C.add_obj("Lighthouse", None, (LX, LY, 9.0))

    def rad(z):
        return 3.5 - 1.35 * (z / 20.5) ** 0.72

    g = C.Geo().lathe([(0, 0), (4.3, 0), (4.3, 0.7), (4.0, 0.8), (0, 0.8)], white, 72)
    bands = 5
    for k in range(bands):
        a, e = 0.8 + 19.7 * k / bands, 0.8 + 19.7 * (k + 1) / bands
        g.lathe([(rad(a + (e - a) * j / 5), a + (e - a) * j / 5) for j in range(6)], red if k % 2 else white, 96)
    g.lathe([(rad(20.5), 20.5), (2.35, 20.8), (3.1, 21.4), (3.25, 21.45), (3.25, 21.75), (0, 21.75)], white, 96)
    g.lathe([(0, 21.75), (1.75, 21.75), (1.75, 22.7), (1.85, 22.7), (1.85, 22.85), (0, 22.85)], red, 64)
    g.lathe([(1.95, 25.7), (2.05, 25.75), (2.05, 25.95), (1.7, 26.35), (0.9, 26.95), (0.28, 27.3), (0.24, 27.6), (0, 27.65)], copper, 64).lathe([(0, 25.72), (1.95, 25.7)], iron, 64)
    g.ball(0.3, copper, (0, 0, 27.8)).cyl(0.035, 1.9, iron, (0, 0, 28.0), seg=8)
    g.obj("Tower", parent=T)
    g = C.Geo()
    for k in range(12):  # lantern bars cut the glow into rays
        a = C.TAU * k / 12
        g.box((0.07, 0.07, 2.9), iron, (1.72 * math.cos(a), 1.72 * math.sin(a), 24.28), (0, 0, a))
    for zz in (23.8, 24.75):
        g.tube([(1.72 * math.cos(a), 1.72 * math.sin(a), zz) for a in (C.TAU * k / 48 for k in range(48))], 0.03, iron, 6, closed=True)
    for zz, r in ((22.35, 0.03), (22.8, 0.045)):
        g.tube([(3.15 * math.cos(a), 3.15 * math.sin(a), zz) for a in (C.TAU * k / 64 for k in range(64))], r, iron, 6, closed=True)
    for k in range(28):
        a = C.TAU * k / 28
        g.cyl(0.028, 1.05, iron, (3.15 * math.cos(a), 3.15 * math.sin(a), 21.75), seg=6)
    g.obj("Lantern ironwork", parent=T)
    g = C.Geo()
    for k, (zz, a) in enumerate(((5.2, -1.95), (10.2, -1.35), (15.2, -1.95), (18.7, -1.35))):
        r = rad(zz)
        g.box((0.75, 0.35, 1.25), white, (r * math.cos(a), r * math.sin(a), zz), (0, 0, a + math.pi / 2)).box((0.5, 0.37, 0.98), win, ((r + 0.02) * math.cos(a), (r + 0.02) * math.sin(a), zz), (0, 0, a + math.pi / 2))
    a = -1.65
    g.box((1.5, 0.6, 2.6), white, (3.55 * math.cos(a), 3.55 * math.sin(a), 2.0), (0, 0, a + math.pi / 2)).box((1.0, 0.64, 2.1), red, (3.56 * math.cos(a), 3.56 * math.sin(a), 1.85), (0, 0, a + math.pi / 2))
    g.obj("Openings", parent=T, bevel=0.03)
    # rotating optic: two opposed spots and a bright lens
    opt = C.add_obj("Optic", None, (0, 0, LAMP - 7.0), parent=T)
    C.Geo().lathe([(0, -0.75), (0.45, -0.7), (0.62, 0), (0.45, 0.7), (0, 0.75)], lens, 24).obj("Lens", parent=opt)
    for s in (0, 1):
        l = C.light("SPOT", (0.8 * (1 - 2 * s), 0, 0), 2.2e6, "#FFE6B8", 0.35, rot=(math.pi / 2 - 0.012, 0, -math.pi / 2 + math.pi * s), name="Beam", spot_size=math.radians(7.5), spot_blend=0.55)
        l.parent = opt
    C.key(opt, "rotation_euler", 1, (0, 0, math.radians(262)), "LINEAR")
    C.key(opt, "rotation_euler", F, (0, 0, math.radians(262 - 150)), "LINEAR")
    gl = C.light("POINT", (0, 0, LAMP - 7.0), 1.1e4, "#FFD08A", 0.5, name="Lantern glow")
    gl.parent = T

    # ---- keeper's cottage, wall, lamps, steps
    slate = C.mat("Slate", "#2B3038", 0.55, bump=(3.0, 0.4))
    H = C.add_obj("Cottage", None, (21.0, 6.0, 9.0), (0, 0, 0.12))
    g = C.Geo().box((9, 5.2, 3.2), white, (0, 0, 1.6))
    g.add([(-4.5, -2.6, 3.2), (-4.5, 2.6, 3.2), (-4.5, 0, 5.6), (4.5, -2.6, 3.2), (4.5, 2.6, 3.2), (4.5, 0, 5.6)], [(0, 2, 1), (3, 4, 5)], white)
    for s in (-1, 1):
        g.box((9.6, 3.9, 0.16), slate, (0, s * 1.45, 4.32), (-s * math.atan2(2.4, 2.6), 0, 0))
    for x in (-3.6, 3.6):
        g.box((0.9, 0.7, 1.6), white, (x, 0, 6.0)).box((1.05, 0.85, 0.15), slate, (x, 0, 6.8))
    g.box((1.0, 0.1, 2.05), red, (0.4, -2.62, 1.05))
    for x in (-3.2, -1.5, 2.2, 3.6):
        g.box((1.1, 0.1, 1.2), slate, (x, -2.6, 1.75)).box((0.92, 0.14, 1.02), win, (x, -2.6, 1.75)).box((0.06, 0.18, 1.02), white, (x, -2.6, 1.75)).box((0.92, 0.18, 0.06), white, (x, -2.6, 1.75))
    g.obj("Cottage body", parent=H, bevel=0.03)
    l = C.light("AREA", (0.2, -2.9, 1.8), 900, "#FFAE55", 7, rot=(math.pi / 2, 0, 0), size_y=1.0, name="Window light")
    l.parent = H
    g = C.Geo()
    for k, (x, y) in enumerate(((15.4, 1.0), (4.2, 0.4), (27.6, 2.6), (-6.0, -3.0), (0.5, -7.0), (10.5, -9.0))):
        zz = float(island(np.array(x), np.array(y)))
        g.cyl(0.05, 2.9, iron, (x, y, zz - 0.3), seg=10).ball(0.17, win, (x, y, zz + 2.65)).lathe([(0.3, 0), (0, 0.22)], iron, 16, (x, y, zz + 2.8))
        C.light("POINT", (x, y, zz + 2.4), 420, "#FFB25C", 0.15, name="Lamp")
    g.obj("Lamp posts")

    # ---- a small boat coming home
    hull, wood = C.mat("Hull", "#C9402B", 0.35), C.mat("Deck", "#B98A55", 0.6)
    B = C.add_obj("Boat", None)
    g, L = C.Geo(), 7.6
    secs, rings = 18, []
    v = []
    for k in range(secs + 1):
        t = k / secs
        w_ = 1.25 * (1 - max(0, (t - 0.45) / 0.55) ** 2.2) ** 0.8 * (0.82 + 0.18 * min(1, t * 4))
        top = 0.95 + 0.75 * max(0, t - 0.4) ** 1.7
        for a in (-1, -0.86, -0.45, 0, 0.45, 0.86, 1):
            q = abs(a)
            v.append((-L / 2 + L * t + 0.35 * t * (1 - q) * 0, math.copysign(w_ * q**0.6, a) if a else 0, top - (top + 0.45) * (1 - q**2.4)))
        rings.append(k)
    ff = [(7 * k + j, 7 * k + j + 1, 7 * k + 8 + j, 7 * k + 7 + j) for k in range(secs) for j in range(6)]
    g.add(v, ff + [tuple(range(6, -1, -1))], hull)
    g.add([(x, y * 0.97, z - 0.22) for j in range(secs + 1) for x, y, z in (v[7 * j], v[7 * j + 6])], [(2 * j, 2 * j + 2, 2 * j + 3, 2 * j + 1) for j in range(secs)], wood)
    g.tube([v[7 * j] for j in range(secs + 1)], 0.05, white, 8).tube([v[7 * j + 6] for j in range(secs + 1)], 0.05, white, 8)
    g.box((2.0, 1.5, 1.5), white, (-0.5, 0, 1.45)).box((2.4, 1.8, 0.1), hull, (-0.45, 0, 2.25)).box((0.05, 1.2, 0.55), win, (0.52, 0, 1.75))
    for s in (-1, 1):
        g.box((0.6, 0.05, 0.5), win, (-0.1, s * 0.76, 1.75)).box((0.5, 0.05, 0.5), win, (-0.95, s * 0.76, 1.75))
    g.cyl(0.05, 3.0, wood, (-1.6, 0, 1.2), seg=10).ball(0.13, win, (-1.6, 0, 4.25))
    g.tube([(-1.6, 0, 4.1), (3.6, 0, 1.55)], 0.012, iron, 5).tube([(-1.6, 0, 4.1), (-3.7, 0, 0.95)], 0.012, iron, 5)
    g.obj("Boat body", parent=B)
    l = C.light("POINT", (-1.6, 0, 4.5), 700, "#FFB765", 0.13, name="Mast light")
    l.parent = B
    l = C.light("POINT", (1.4, 0, 1.9), 160, "#FFB765", 0.2, name="Cabin light")
    l.parent = B
    p0, p1 = (-18.0, -29.0), (-11.5, -26.0)
    yaw = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    C.bake(B, "location", lambda t: (C.lerp(p0[0], p1[0], t), C.lerp(p0[1], p1[1], t), 0.12 + 0.22 * math.sin(C.TAU * 1.6 * t)), ctx, 3)
    C.bake(B, "rotation_euler", lambda t: (0.075 * math.sin(C.TAU * 1.3 * t + 0.6), 0.05 * math.sin(C.TAU * 1.6 * t + 1.5), yaw), ctx, 3)

    # ---- the fog itself: one big box, camera inside
    fg = C.Geo().box((440, 330, 62), fog(ctx)).obj("Fog", (0, 45, 28.5), sharp=0)
    fg.display_type = "WIRE"
    s = C.bpy.context.scene
    s.eevee.volumetric_end, s.eevee.volumetric_samples, s.eevee.volumetric_tile_size = 260, 128, "4"
    s.eevee.use_volumetric_shadows = True

    cam = C.camera(30, clip=(0.1, 900))
    C.cam_path(cam, lambda t: C.lerp((-12.0, -64.0, 3.4), (-9.0, -59.0, 4.2), C.smooth(t)), lambda t: C.lerp((0.5, 0, 14.0), (1.0, 0, 13.6), C.smooth(t)), ctx)
