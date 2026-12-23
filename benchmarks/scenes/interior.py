"""Architectural interior: a vaulted bath house, lit only by sun and sky through tall arched windows.

Cost driver: hard global illumination. Light enters through small openings, then bounces off bright plaster and water.
"""

import math

import _common as C

SAMPLES = 384
HW, LEN, SPRING, BAY, WT = 4.6, 24.0, 3.7, 3.0, 0.55  # half width, length, vault springing, bay length, wall thickness
PW, PY0, PY1, DEEP = 2.55, 2.6, 20.0, 1.35  # pool half width, start, end, depth


def arched_panel(g, m, width, height, ow, sill, spring, depth, M, reveal=None, seg=28):
    """Wall panel in the XZ plane (centred on x=0, from z=0) with an arched opening, `depth` thick towards +Y."""
    r = ow / 2
    pts = [(-r, sill), (-r, spring)] + [(-r * math.cos(a), spring + r * math.sin(a)) for a in (math.pi * i / seg for i in range(1, seg))] + [(r, spring), (r, sill)]
    g.at(*M)
    W, H = width / 2, height
    for y, flip in ((0, 0), (depth, 1)):
        def quad(a, b, c, d):
            f = [(a[0], y, a[1]), (b[0], y, b[1]), (c[0], y, c[1]), (d[0], y, d[1])]
            g.add(f, [(3, 2, 1, 0) if flip else (0, 1, 2, 3)], m)

        quad((-W, 0), (-r, 0), (-r, H), (-W, H))
        quad((r, 0), (W, 0), (W, H), (r, H))
        if sill > 0:
            quad((-r, 0), (r, 0), (r, sill), (-r, sill))
        for a, b in zip(pts[1:-1], pts[2:-1]):
            quad(a, b, (b[0], H), (a[0], H))
    n = len(pts)
    v = [(x, y, z) for x, z in pts for y in (0, depth)]
    f = [(2 * i, 2 * ((i + 1) % n), 2 * ((i + 1) % n) + 1, 2 * i + 1) for i in range(n)]
    g.add(v, f, reveal or m)
    g.at()
    return pts


def stone(name, a, b, tile, rough=0.35, grout=0.004, bump=0.15, offset=0.5, spec=0.5, axis="XY", grout_col=None):
    """Tiles or slabs mapped in metres (box-projected on `axis`), each one a slightly different shade."""
    m = C.mat(name, a, rough)
    nt, p = m.node_tree, C.principled(m)
    co = C.node(nt, "SeparateXYZ", {0: C.node(nt, "TexCoord").outputs["Object"]})
    u, v = (co.outputs["XYZ".index(c)] for c in axis)
    uv = C.node(nt, "CombineXYZ", {0: u, 1: v}).outputs[0]
    br = C.node(nt, "TexBrick", {"Vector": uv, "Color1": (1, 1, 1, 1), "Color2": (0, 0, 0, 1), "Mortar": (0.5, 0.5, 0.5, 1), "Scale": 1.0, "Mortar Size": grout,
                                 "Mortar Smooth": 0.1, "Brick Width": tile[0], "Row Height": tile[1]}, offset=offset)  # fmt: skip
    n = C.node(nt, "TexNoise", {"Vector": C.node(nt, "TexCoord").outputs["Object"], "Scale": 1.7, "Detail": 10, "Roughness": 0.65, "Distortion": 0.8})
    f = C.math_(nt, "MULTIPLY_ADD", C.node(nt, "RGBToBW", {0: br.outputs[0]}).outputs[0], 0.6, C.math_(nt, "MULTIPLY", n.outputs[0], 0.5), clamp=True)
    base = C.mix(nt, f, a, b)
    base = C.mix(nt, br.outputs["Fac"], base, grout_col or tuple(0.55 * x for x in C.hexc(a)[:3]))
    nt.links.new(base, p.inputs["Base Color"])
    nt.links.new(C.math_(nt, "MULTIPLY_ADD", n.outputs[0], 0.25, rough - 0.1), p.inputs["Roughness"])
    h = C.math_(nt, "MULTIPLY_ADD", br.outputs["Fac"], -1.0, C.math_(nt, "MULTIPLY", n.outputs[0], 0.25))
    b_ = C.node(nt, "Bump", {"Height": h, "Strength": bump, "Distance": 0.01})
    nt.links.new(b_.outputs[0], p.inputs["Normal"])
    p.inputs["Specular IOR Level"].default_value = spec
    return m


def plaster(ctx):
    """Lime plaster, plus the dancing light that real pool water throws on the vault (a cheap, animated fake)."""
    m = C.mat("Lime plaster", "#EDE3D2", 0.85)
    nt, p = m.node_tree, C.principled(m)
    co = C.node(nt, "TexCoord").outputs["Object"]
    n = C.node(nt, "TexNoise", {"Vector": co, "Scale": 0.9, "Detail": 12, "Roughness": 0.7})
    nt.links.new(C.ramp(nt, n.outputs[0], [(0.3, "#E0D3BD"), (0.7, "#F2EADC")]), p.inputs["Base Color"])
    b = C.node(nt, "Bump", {"Height": C.node(nt, "TexNoise", {"Vector": co, "Scale": 9, "Detail": 10, "Roughness": 0.7}).outputs[0], "Strength": 0.25, "Distance": 0.02})
    nt.links.new(b.outputs[0], p.inputs["Normal"])
    warp = C.node(nt, "TexNoise", {"Vector": co, "Scale": 1.1, "Detail": 2, "W": 0.0}, noise_dimensions="4D")
    v = C.node(nt, "VectorMath", {0: warp.outputs[1], 1: (0.9, 0.9, 0.9)}, operation="MULTIPLY")
    v = C.node(nt, "VectorMath", {0: co, 1: v.outputs[0]}, operation="ADD")
    vo = C.node(nt, "TexVoronoi", {"Vector": v.outputs[0], "W": 0.0, "Scale": 1.25}, voronoi_dimensions="4D", feature="SMOOTH_F1")
    line = C.math_(nt, "POWER", C.math_(nt, "MULTIPLY", vo.outputs["Distance"], 1.25, clamp=True), 7.0)
    s = C.node(nt, "SeparateXYZ", {0: co})
    # only where sunlight bouncing off the water would land: the left wall and the lower left vault
    side = C.node(nt, "MapRange", {0: s.outputs[0], 1: -1.0, 2: -4.4}, interpolation_type="SMOOTHSTEP").outputs[0]
    high = C.node(nt, "MapRange", {0: s.outputs[2], 1: 1.6, 2: 3.8}, interpolation_type="SMOOTHSTEP").outputs[0]
    k = C.math_(nt, "MULTIPLY", C.math_(nt, "MULTIPLY", side, high), line)
    p.inputs["Emission Color"].default_value = C.hexc("#FFE9C4")
    nt.links.new(C.math_(nt, "MULTIPLY", k, 2.6), p.inputs["Emission Strength"])
    for nn, sp in ((warp, 0.5), (vo, 0.8)):
        C.key(nn.inputs["W"], "default_value", 1, 0.0, "LINEAR")
        C.key(nn.inputs["W"], "default_value", ctx.frames, sp * ctx.frames / ctx.fps / 5 * 2.0, "LINEAR")
    return m


def water(ctx):
    """Clear water; shadow rays pass straight through, so the pool floor is lit without waiting for caustics."""
    m, nt, out = C.new_mat("Water")
    co = C.node(nt, "TexCoord").outputs["Object"]
    h = 0.0
    for sc, amp, sp in ((0.9, 1.0, 0.7), (2.6, 0.45, 1.3), (7.0, 0.12, 2.0)):
        n = C.node(nt, "TexNoise", {"Vector": co, "Scale": sc, "Detail": 2, "Roughness": 0.4}, noise_dimensions="4D")
        C.key(n.inputs["W"], "default_value", 1, 0.0, "LINEAR")
        C.key(n.inputs["W"], "default_value", ctx.frames, sp * ctx.frames / ctx.fps * 0.35, "LINEAR")
        h = C.math_(nt, "MULTIPLY_ADD", n.outputs[0], amp, h)
    b = C.node(nt, "Bump", {"Height": h, "Strength": 0.32, "Distance": 0.09})
    g = C.node(nt, "BsdfGlass", {"Color": "#E2F8FC", "Roughness": 0.0, "IOR": 1.333, "Normal": b.outputs[0]})
    t = C.node(nt, "BsdfTransparent", {"Color": "#C8EEF4"})
    lp = C.node(nt, "LightPath")
    fac = C.math_(nt, "MAXIMUM", lp.outputs["Is Shadow Ray"], lp.outputs["Is Diffuse Ray"])
    mx = C.node(nt, "MixShader", {0: fac, 1: g.outputs[0], 2: t.outputs[0]})
    nt.links.new(mx.outputs[0], out.inputs[0])
    return m


def palm(rnd, leaf, bark, pot, soil, h=1.6):
    g = C.Geo().lathe([(0, 0), (0.2, 0), (0.29, 0.25), (0.3, 0.5), (0.27, 0.52), (0.25, 0.44)], pot, 48).lathe([(0.25, 0.44), (0, 0.46)], soil, 32)
    for s in range(3):
        a0 = s * 2.1
        bx, by = 0.09 * math.cos(a0), 0.09 * math.sin(a0)
        hh = h * rnd.uniform(0.7, 1.0)
        top = (bx + 0.16 * math.cos(a0), by + 0.16 * math.sin(a0), 0.45 + hh)
        g.tube([(bx + (top[0] - bx) * t * t, by + (top[1] - by) * t * t, 0.45 + hh * t) for t in (i / 8 for i in range(9))], 0.022, bark, 8, r_end=0.014)
        for i in range(8):
            a, el = i * 2.4 + s, rnd.uniform(0.45, 1.25)
            L = rnd.uniform(0.75, 1.05)
            p, d = list(top), 0.0
            for j in range(20):
                t = j / 20
                e = el - 1.9 * t * t - 0.25 * t
                p = [p[0] + math.cos(a) * math.cos(e) * L / 20, p[1] + math.sin(a) * math.cos(e) * L / 20, p[2] + math.sin(e) * L / 20]
                if j > 2:
                    for sd in (-1, 1):
                        g.leaf(0.3 * math.sin(math.pi * (0.15 + 0.8 * t)) + 0.05, 0.026, leaf, p, a + sd * (1.15 - 0.6 * t), e * 0.6 + 0.15, 0.9, 3, tip=0.5)
    return g


def eevee():
    """Called by run.py for EEVEE only, which does not block sky light with walls unless light probes are baked."""
    C.bpy.context.scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.22
    C.bpy.context.scene.eevee.use_fast_gi = True
    for m in C.bpy.data.materials:
        m.use_raytrace_refraction = m.name == "Water"


def build(ctx):
    rnd = C.rng(ctx, 4)
    C.setup(ctx, exposure=0.5, max_bounces=14, diffuse_bounces=8, glossy_bounces=5, transmission_bounces=8, transparent_max_bounces=12,
            caustics_reflective=False, caustics_refractive=False, blur_glossy=0.5, sample_clamp_indirect=12.0)  # fmt: skip
    # sky + sun: the only light sources
    sun_el, sun_az = math.radians(27), math.radians(-22)  # direction the light comes from, measured from +X
    w, nt, bg = C.world("#A9CDF2", 1.0)
    d = C.node(nt, "SeparateXYZ", {0: C.node(nt, "TexCoord").outputs["Generated"]}).outputs[2]
    nt.links.new(C.ramp(nt, d, [(0.0, "#F7E9D6"), (0.12, "#DCE9F2"), (0.6, "#7FB2E8")]), bg.inputs[0])
    bg.inputs[1].default_value = 2.6
    sun = C.light("SUN", (0, 0, 0), 26.0, "#FFDDB0", math.radians(0.6), name="Sun")
    sun.rotation_euler = C.look((math.cos(sun_az) * math.cos(sun_el), math.sin(sun_az) * math.cos(sun_el), math.sin(sun_el)), (0, 0, 0))

    wall = plaster(ctx)
    trav = stone("Travertine", "#D9C7A8", "#C4AD8A", (1.2, 0.8), 0.32, 0.004, 0.12)
    rib = C.mat("Limestone", "#D8CBB4", 0.7, bump=(12, 0.2))
    border = stone("Green marble", "#2F5B4E", "#5E8F7C", (0.6, 0.6), 0.16, 0.003, 0.05, offset=0.0)
    mos = [stone("Mosaic " + ax, "#1E9DB4", "#8FDCE0", (0.05, 0.05), 0.2, 0.0035, 0.1, offset=0.0, axis=ax, grout_col="#CFE6DF") for ax in ("XY", "YZ", "XZ")]
    dado = [stone("Zellige " + ax, "#1C7480", "#58AEB4", (0.12, 0.12), 0.14, 0.004, 0.5, offset=0.0, axis=ax, grout_col="#D8D2C2") for ax in ("YZ", "XZ")]
    teak = C.mat("Teak", "#A86B3C", 0.42, bump=(9, 0.12), vary=0.1)
    bronze = C.mat("Bronze", "#5B4630", 0.35, 1.0)
    steel = C.mat("Brushed brass", "#D2A85C", 0.2, 1.0)
    towel = C.mat("Towel", "#F6F1E8", 0.95, bump=(140, 0.7), sheen_weight=0.4)
    coral = C.mat("Coral towel", "#E9745A", 0.95, bump=(140, 0.7), sheen_weight=0.4)
    leaf = C.mat("Palm", "#4F8A3D", 0.4, vary=0.1, transmission_weight=0.0)
    bark = C.mat("Bark", "#8A6B49", 0.9, bump=(30, 0.5))
    pot = C.mat("Terracotta", "#BF6A43", 0.7, bump=(25, 0.15))
    soil = C.mat("Soil", "#2E211A", 0.95)

    # ---- floor with the pool cut out, pool basin, steps
    g = C.Geo()
    y0, y1 = -3.0, LEN
    b = 0.45
    for x0, x1, a, c in ((-HW, -PW - b, y0, y1), (PW + b, HW, y0, y1), (-PW - b, PW + b, y0, PY0 - b), (-PW - b, PW + b, PY1 + b, y1)):
        g.box((x1 - x0, c - a, 0.2), trav, ((x0 + x1) / 2, (a + c) / 2, -0.1))
    g.obj("Floor", smooth=False)
    g = C.Geo()
    for x0, x1, a, c in ((-PW - b, -PW, PY0 - b, PY1 + b), (PW, PW + b, PY0 - b, PY1 + b), (-PW, PW, PY0 - b, PY0), (-PW, PW, PY1, PY1 + b)):
        g.box((x1 - x0 - 0.006, c - a - 0.006, 0.23), border, ((x0 + x1) / 2, (a + c) / 2, -0.1))
    g.obj("Pool border", bevel=0.012)
    L = PY1 - PY0
    ym = (PY0 + PY1) / 2
    g = C.Geo().add([(-PW, PY0, -DEEP), (PW, PY0, -DEEP), (PW, PY1, -DEEP), (-PW, PY1, -DEEP)], [(0, 1, 2, 3)], mos[0])
    for x in (-PW, PW):
        g.add([(x, PY0, -DEEP), (x, PY1, -DEEP), (x, PY1, -0.2), (x, PY0, -0.2)], [(0, 1, 2, 3) if x > 0 else (3, 2, 1, 0)], mos[1])
    for y in (PY0, PY1):
        g.add([(-PW, y, -DEEP), (PW, y, -DEEP), (PW, y, -0.2), (-PW, y, -0.2)], [(0, 1, 2, 3)], mos[2])
    g.obj("Pool basin", smooth=False)
    C.Geo().add([(-PW, PY0, 0), (PW, PY0, 0), (PW, PY1, 0), (-PW, PY1, 0)], [(0, 1, 2, 3)], water(ctx)).obj("Water", (0, 0, -0.13), sharp=0)

    # ---- walls: one arched window per bay on the right, niches with windows on the left
    n = int(LEN / BAY) + 1
    g, bars = C.Geo(), C.Geo()
    ow, sill, spr = 1.75, 0.62, 2.55
    for i in range(n):
        yc = -3 + BAY * (i + 0.5)
        for sx in (1, -1):
            M = ((sx * HW, yc, 0), (0, 0, -sx * math.pi / 2))
            pts = arched_panel(g, wall, BAY, SPRING + 0.02, ow, sill, spr, WT, M, rib)
            bars.at((sx * (HW + WT * 0.72), yc, 0), (0, 0, -sx * math.pi / 2))
            for x in (-0.44, 0, 0.44):
                zt = spr + math.sqrt((ow / 2) ** 2 - x * x)
                bars.box((0.03, 0.045, zt - sill), bronze, (x, 0, (zt + sill) / 2))
            for z in (sill + 0.03, 1.27, 1.92, spr):
                bars.box((ow, 0.045, 0.03), bronze, (0, 0, z))
            bars.tube([(x, 0, z) for x, z in pts[1:-1]], 0.03, bronze, 6)
            bars.at()
    g.obj("Walls", smooth=True, sharp=40)
    bars.obj("Window bars")
    # tiled dado and stone bench along the walls
    g = C.Geo()
    for sx in (1, -1):
        for i in range(n):
            yc = -3 + BAY * (i + 0.5)
            g.box((0.035, BAY - 0.002, sill - 0.04), dado[0], (sx * (HW - 0.017), yc, (sill - 0.04) / 2))
        g.box((0.09, LEN + 3, 0.05), rib, (sx * (HW - 0.045), (LEN - 3) / 2, sill - 0.02))
    g.obj("Dado", bevel=0.006)

    # ---- barrel vault with ribs, cornice
    seg, g = 64, C.Geo()
    ys = [-3 + BAY * i for i in range(n + 1)]
    arc = [(-HW * math.cos(math.pi * i / seg), SPRING + HW * 0.94 * math.sin(math.pi * i / seg)) for i in range(seg + 1)]
    v = [(x, y, z) for y in (ys[0], ys[-1]) for x, z in arc]
    g.add(v, [(i, i + 1, seg + 2 + i, seg + 1 + i) for i in range(seg)], wall)
    v = [(x * 1.06, y, SPRING + (z - SPRING) * 1.06 + 0.1) for y in (ys[0] - 1, ys[-1] + 1) for x, z in arc]  # outer skin: no light leaks
    g.add(v, [(i, seg + 1 + i, seg + 2 + i, i + 1) for i in range(seg)], rib)
    g.obj("Vault", sharp=0)
    g = C.Geo()
    for y in ys[1:-1]:
        ring = []
        for x, z in arc:
            nx, nz = x / HW, (z - SPRING) / (HW * 0.94)
            for dy, k in ((-0.17, 0.02), (-0.17, -0.13), (0.17, -0.13), (0.17, 0.02)):
                ring.append((x + nx * k, y + dy, z + nz * k))
        g.add(ring, [(4 * i + a, 4 * i + 4 + a, 4 * i + 4 + (a + 1) % 4, 4 * i + (a + 1) % 4) for i in range(seg) for a in range(4)], rib)
        for sx in (-1, 1):
            g.box((0.13, 0.34, SPRING), rib, (sx * (HW - 0.065), y, SPRING / 2)).box((0.2, 0.44, 0.1), rib, (sx * (HW - 0.1), y, SPRING - 0.1)).box((0.2, 0.44, 0.16), rib, (sx * (HW - 0.1), y, 0.08))
    for sx in (-1, 1):
        g.box((0.16, LEN + 3, 0.12), rib, (sx * (HW - 0.08), (LEN - 3) / 2, SPRING + 0.02))
    g.obj("Ribs and pilasters", bevel=0.012)

    # ---- far wall: a great round window over a door-like niche; near wall closes the box behind the camera
    g = C.Geo()
    R0, zc = 1.75, 4.55
    sg = 72
    ring, outer = [], []
    for i in range(sg):
        a = C.TAU * i / sg
        c, s = math.cos(a), math.sin(a)
        ring.append((R0 * c, s * R0 + zc))
        q = min(6.0 / max(abs(c), 1e-6), (9.6 - zc if s > 0 else zc) / max(abs(s), 1e-6))
        outer.append((q * c, zc + q * s))
    v = [(x, LEN, z) for x, z in ring] + [(x, LEN, z) for x, z in outer] + [(x, LEN + 0.5, z) for x, z in ring]
    g.add(v, [(i, sg + i, sg + (i + 1) % sg, (i + 1) % sg) for i in range(sg)], wall)
    g.add(v, [(i, (i + 1) % sg, 2 * sg + (i + 1) % sg, 2 * sg + i) for i in range(sg)], rib)
    g.box((12, 0.3, 10), wall, (0, -3.15, 5))
    g.obj("End walls", sharp=40)
    g = C.Geo().tube([(1.0 * R0 * math.cos(a), LEN + 0.02, zc + R0 * math.sin(a)) for a in (C.TAU * i / 96 for i in range(96))], 0.11, rib, 12, closed=True)
    g.tube([(0.62 * math.cos(a), LEN + 0.3, zc + 0.62 * math.sin(a)) for a in (C.TAU * i / 48 for i in range(48))], 0.03, bronze, 8, closed=True)
    for i in range(12):
        a = C.TAU * i / 12
        g.tube([(0.62 * math.cos(a), LEN + 0.3, zc + 0.62 * math.sin(a)), (R0 * math.cos(a), LEN + 0.3, zc + R0 * math.sin(a))], 0.022, bronze, 6)
    g.obj("Rose window")
    g = C.Geo().box((2 * HW, 0.035, 2.05), dado[1], (0, LEN - 0.018, 1.025)).box((2 * HW, 0.1, 0.07), rib, (0, LEN - 0.05, 2.08))
    g.obj("End dado", bevel=0.006)

    # ---- furniture and things people leave around a pool
    def lounger(x, y, rot, tw):
        e = C.add_obj("Lounger", None, (x, y, 0), (0, 0, rot))
        g = C.Geo()
        for i in range(15):
            g.box((0.62, 0.068, 0.022), teak, (0, -0.55 + 0.085 * i, 0.31))
        for sx in (-1, 1):
            g.box((0.035, 1.95, 0.07), teak, (sx * 0.32, 0.2, 0.27))
            for yy in (-0.62, 1.05):
                g.box((0.045, 0.045, 0.27), teak, (sx * 0.32, yy, 0.135))
        g.at((0, 0.72, 0.31), (0.62, 0, 0))
        for i in range(8):
            g.box((0.62, 0.068, 0.022), teak, (0, 0.05 + 0.085 * i, 0.0))
        for sx in (-1, 1):
            g.box((0.03, 0.72, 0.05), teak, (sx * 0.29, 0.36, -0.03))
        g.at()
        g.obj("Teak lounger", parent=e, bevel=0.005)
        roll = [(0.0, 0)] + [(0.085, 0), (0.095, 0.02), (0.095, 0.44), (0.085, 0.46), (0.06, 0.45), (0.055, 0.46), (0.02, 0.45), (0, 0.455)]
        C.Geo().lathe(roll, tw, 40).obj("Rolled towel", (-0.23, 0.45, 0.42), (0, math.pi / 2, 0), parent=e)
        return e

    for i, y in enumerate((4.6, 7.6, 10.6, 13.6)):
        lounger(-3.72, y, 0.04 * (-1) ** i, towel if i % 2 else coral)
    stool = lambda x, y: C.Geo().cyl(0.21, 0.04, teak, (0, 0, 0.42), seg=40).lathe([(0.17, 0.42), (0.1, 0.2), (0.17, 0)], teak, 40).obj("Side table", (x, y, 0), bevel=0.006)  # noqa: E731
    for y in (6.35, 12.35):
        stool(-3.85, y)
        C.Geo().lathe([(0, 0), (0.05, 0), (0.055, 0.02), (0.035, 0.15), (0.018, 0.2), (0.022, 0.25)], C.mat("Bottle", "#3E7F86", 0.12, coat_weight=0.6), 32).obj("Bottle", (-3.9, y, 0.462))
    g = C.Geo()
    for i in range(4):
        g.prism(C.rounded_rect(0.42, 0.3, 0.05, 5), 0.062, coral if i == 1 else towel, (0.005 * (i % 2), 0, 0.066 * i), (0, 0, 0.05 * (-1) ** i))
    g.obj("Folded towels", (3.55, 3.55, 0.45), (0, 0, 1.45), bevel=0.022, segments=4)
    g = C.Geo()  # bench on the right
    for i in range(4):
        g.box((0.09, 1.9, 0.04), teak, (3.38 + 0.11 * i, 3.9, 0.43))
    for y in (3.2, 4.6):
        g.box((0.4, 0.06, 0.41), teak, (3.55, y, 0.205))
    g.obj("Bench", bevel=0.006)
    for i, (x, y, h) in enumerate(((-3.95, 2.2, 1.55), (3.9, 6.0, 1.35), (3.9, 12.0, 1.6), (-3.95, 15.2, 1.5), (3.9, 18.0, 1.5), (-3.9, 21.8, 1.7), (3.8, 21.9, 1.6))):
        palm(rnd, leaf, bark, pot, soil, h).obj("Palm", (x, y, 0), (0, 0, rnd.uniform(0, 6)))
    g = C.Geo()  # handrails
    for sx in (-1, 1):
        x = 1.55 + sx * 0.28
        g.tube([(x, PY0 - 0.62, 0)] + [(x, PY0 - 0.32 - 0.3 * math.cos(a), 0.62 + 0.3 * math.sin(a)) for a in (math.pi * i / 16 for i in range(17))] + [(x, PY0 - 0.02, 0.4), (x, PY0 + 0.1, 0.0), (x, PY0 + 0.1, -0.95)], 0.021, steel, 16)
        g.cyl(0.05, 0.012, steel, (x, PY0 - 0.62, 0.0), seg=24)
    for z in (-0.3, -0.58, -0.86):
        g.box((0.56, 0.09, 0.025), steel, (1.55, PY0 + 0.1, z))
    g.obj("Pool ladder", sharp=50)
    # brass lanterns hanging from the ribs
    amber = C.emit("Lantern glow", "#FFB45E", 7)
    for i, y in enumerate((3.0, 9.0, 15.0, 21.0)):
        p = C.add_obj("Lantern pivot", None, (0, y, SPRING + HW * 0.94 - 0.13))
        g = C.Geo().cyl(0.008, 2.9, bronze, (0, 0, -2.9), seg=8).lathe([(0.02, -2.9), (0.2, -3.02), (0.21, -3.05), (0.19, -3.05)], steel, 40).lathe([(0.2, -3.38), (0.21, -3.4), (0.16, -3.44), (0, -3.45)], steel, 40)
        for k in range(8):
            a = C.TAU * k / 8
            g.box((0.012, 0.012, 0.34), steel, (0.195 * math.cos(a), 0.195 * math.sin(a), -3.215))
        g.ball(0.1, amber, (0, 0, -3.22), (1, 1, 1.25))
        g.obj("Lantern", parent=p)
        C.bake(p, "rotation_euler", lambda t, i=i: (0.012 * math.sin(C.TAU * 1.5 * t + i), 0.009 * math.sin(C.TAU * 1.5 * t + 2 * i), 0), ctx, 4)
    # floating bowls with a candle, drifting
    wood = C.mat("Bowl", "#8B4A2B", 0.35, coat_weight=0.4)
    wax, flame = C.mat("Wax", "#FFF1DA", 0.5, emission_color="#FFC98A", emission_strength=0.5), C.emit("Flame", "#FFB04A", 60)
    for i, (x, y) in enumerate(((-0.9, 4.6), (0.75, 5.7), (-0.2, 7.3), (1.5, 8.6), (-1.6, 9.4), (0.4, 11.5))):
        r = 0.17 + 0.03 * (i % 3)
        g = C.Geo().lathe([(0, -0.04), (r * 0.6, -0.035), (r * 0.95, 0.03), (r, 0.075), (r * 0.93, 0.075), (r * 0.85, 0.03), (r * 0.5, -0.01), (0, -0.015)], wood, 48)
        g.cyl(0.045, 0.07, wax, (0, 0, -0.012), seg=24).lathe([(0, 0), (0.009, 0.012), (0.006, 0.03), (0, 0.05)], flame, 12, (0, 0, 0.062))
        o = g.obj("Floating bowl", (x, y, -0.13))
        C.key(o, "location", 1, (x, y, -0.13), "LINEAR")
        C.key(o, "location", ctx.frames, (x + 0.35 * math.sin(i * 2.1), y + 0.3 * math.cos(i * 1.3), -0.13), "LINEAR")
        C.bake(o, "rotation_euler", lambda t, i=i: (0.03 * math.sin(C.TAU * 2 * t + i), 0.03 * math.sin(C.TAU * 2 * t + 2 * i), 0.5 * t * (-1) ** i), ctx, 5)

    # portals: help Cycles find the sky through the windows
    for i in range(n):
        yc = -3 + BAY * (i + 0.5)
        for sx in (1, -1):
            l = C.light("AREA", (sx * (HW + WT + 0.02), yc, (sill + spr + ow / 2) / 2), 1, size=ow, size_y=spr + ow / 2 - sill, name="Portal")
            l.rotation_euler = C.look((sx, 0, 0), (0, 0, 0))
            l.data.cycles.is_portal = True

    focus = C.add_obj("Focus", None, (0, 9, 1.0))
    cam = C.camera(21, 5.6, focus, clip=(0.05, 200))
    C.cam_path(cam, lambda t: C.lerp((-0.75, -2.3, 1.62), (0.35, 0.9, 1.5), C.smooth(t)), lambda t: C.lerp((0.25, 12, 2.05), (-0.15, 14, 2.15), C.smooth(t)), ctx)
