"""Mountain valley at sunrise: a red train on a stone viaduct above an autumn forest.

Cost driver: geometry. About 100k instanced trees (billions of triangles) over a 5 M triangle terrain, seen across 6 km.
Aerial haze is a shader trick (distance and height), so volume sampling does not blur the measurement.
"""

import math

import _common as C
import numpy as np

SAMPLES = 128
DECK, VY = 64.0, 430.0  # rail height and position of the viaduct across the valley
SUN_EL, SUN_AZ = math.radians(29), math.radians(122)  # where the sun is, azimuth from +X
SPAN = 23.0


def river(y):
    return 55 * np.sin(y / 260.0 + 0.6) - 20


def height(x, y):
    d = np.abs(x - river(y))
    lake = 16 + 95 * np.exp(-(((y - 860) / 260) ** 2))
    q = np.maximum(d - lake, 0)
    rid = C.fbm(x / 900, y / 900, 7, 3, ridged=True)
    soft = C.fbm(x / 210, y / 210, 6, 8)
    h = 300 * (1 - np.exp(-((q / 400) ** 1.45))) + 520 * np.clip((q - 260) / 1100, 0, 1.2) ** 1.15 * (0.55 + 0.75 * rid)
    h += soft * (3 + 46 * np.clip(q / 260, 0, 1.6)) + 3 * np.clip(q / 25, 0, 1)
    far = np.clip((y - 2300) / 2600, 0, 1)
    peaks = C.fbm(x / 1500 + 4.2, y / 1500, 9, 17, ridged=True)
    h += far**1.2 * (350 + 1250 * np.clip(peaks, 0, 1) ** 1.3) * np.clip(0.35 + d / 1100, 0, 1)
    return np.where(d < lake, -5 * (1 - (d / lake) ** 4), h)


def haze(nt, shader):
    """Aerial perspective: mix the surface with sky-coloured light by distance, denser near the valley floor."""
    g = C.node(nt, "NewGeometry")
    dist = C.node(nt, "CameraData").outputs["View Distance"]
    z = C.node(nt, "SeparateXYZ", {0: g.outputs["Position"]}).outputs[2]
    k = C.math_(nt, "MULTIPLY_ADD", C.math_(nt, "EXPONENT", C.math_(nt, "MULTIPLY", z, -0.017)), 0.00075, 0.00012)
    f = C.math_(nt, "SUBTRACT", 1.0, C.math_(nt, "EXPONENT", C.math_(nt, "MULTIPLY", C.math_(nt, "MAXIMUM", C.math_(nt, "SUBTRACT", dist, 120.0), 0.0), C.math_(nt, "MULTIPLY", k, -1.0))))
    sun = (math.cos(SUN_AZ) * math.cos(SUN_EL), math.sin(SUN_AZ) * math.cos(SUN_EL), math.sin(SUN_EL))
    dt = C.node(nt, "VectorMath", {0: g.outputs["Incoming"], 1: tuple(-c for c in sun)}, operation="DOT_PRODUCT").outputs["Value"]
    warm = C.math_(nt, "POWER", C.math_(nt, "MAXIMUM", dt, 0.0), 5.0)
    e = C.node(nt, "Emission", {"Color": C.mix(nt, warm, "#9DBCE8", "#FFC888"), "Strength": C.math_(nt, "MULTIPLY_ADD", warm, 0.75, 0.62)})
    f = C.math_(nt, "MULTIPLY", f, C.node(nt, "LightPath").outputs["Is Camera Ray"])
    return C.node(nt, "MixShader", {0: f, 1: shader, 2: e.outputs[0]}).outputs[0]


def hazed(m):
    nt = m.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    nt.links.new(haze(nt, out.inputs[0].links[0].from_socket), out.inputs[0])
    return m


def foliage(name, stops, trans=0.25):
    """Leaf shader: colour picked per tree from a ramp, darker inside the crown, slightly translucent."""
    m, nt, out = C.new_mat(name)
    r = C.node(nt, "ObjectInfo").outputs["Random"]
    c = C.ramp(nt, r, stops)
    d = C.node(nt, "BsdfPrincipled", {"Base Color": c, "Roughness": 0.75, "Specular IOR Level": 0.12})
    t = C.node(nt, "BsdfTranslucent", {"Color": c})
    mx = C.node(nt, "MixShader", {0: trans, 1: d.outputs[0], 2: t.outputs[0]})
    nt.links.new(mx.outputs[0], out.inputs[0])
    return hazed(m)


def cards(c, d, s, ln, w):
    """Quads from centres c, directions d, side vectors s (all (N,3)), lengths and widths (N,)."""
    a, b = s * (w[:, None] / 2), d * ln[:, None]
    v = np.stack([c - a * 0.5, c + a * 0.5, c + b * 0.55 + a, c + b, c + b * 0.55 - a], 1).reshape(-1, 3)
    i = np.arange(len(c))[:, None] * 5
    return v, np.concatenate([i + [[0, 1, 2]], i + [[0, 2, 4]], i + [[4, 2, 3]]])


def conifer(coll, name, r, needles, bark, H, spread):
    P, D, S, L, W = [], [], [], [], []
    whorls = 34
    for k in range(whorls):
        t = (k + 0.5) / whorls
        z0 = H * (0.07 + 0.92 * t)
        R = spread * H * (1 - t) ** 0.85 * r.uniform(0.85, 1.1) + 0.12
        nb = int(11 - 5 * t)
        for b in range(nb):
            a = C.TAU * (b / nb) + k * 1.1 + r.uniform(-0.2, 0.2)
            rr = R * r.uniform(0.72, 1.08)
            m = max(5, int(26 * rr / (spread * H)))
            u = np.linspace(0.08, 1, m)
            droop = 0.30 + 0.25 * (1 - t)
            x = rr * u
            zz = z0 + rr * (0.12 * u - droop * u**2 + 0.12 * u**4)
            c = np.stack([x * math.cos(a), x * math.sin(a), zz], 1)
            f, sd = np.array([math.cos(a), math.sin(a), 0]), np.array([-math.sin(a), math.cos(a), 0])
            for side in (-1, 1):
                for lay in (0.0, -0.35):
                    an = r.uniform(0.75, 1.05, m)[:, None]
                    d = f * np.cos(an) + side * sd * np.sin(an) + np.array([0, 0, 1]) * (lay + r.uniform(-0.25, 0.1, m))[:, None]
                    d /= np.linalg.norm(d, axis=1)[:, None]
                    P.append(c), D.append(d)
                    q = np.cross(d, [0, 0, 1.0])
                    S.append(q / np.linalg.norm(q, axis=1)[:, None])
                    L.append(rr * 0.42 * (1.12 - u) * r.uniform(0.8, 1.2, m) + 0.18), W.append(np.full(m, 0.16) + 0.02 * H / 20)
    v, f = cards(*(np.concatenate(q) for q in (P, D, S, L, W)))
    me = C.np_mesh(name, v, f, needles)
    o = C.add_obj(name, me, coll=coll)
    g = C.Geo().cyl(0.017 * H, H * 0.97, bark, seg=7, r2=0.02)
    join(o, g, bark)
    return o


def join(o, g, bark):
    """Append the trunk made with Geo to a numpy mesh."""
    me = o.data
    nv, nf = len(me.vertices), len(me.polygons)
    v = np.empty(nv * 3, np.float32)
    me.vertices.foreach_get("co", v)
    f = np.empty(nf * 3, np.int32)
    me.polygons.foreach_get("vertices", f)
    tri = [(p[0], p[i], p[i + 1]) for p in g.f for i in range(1, len(p) - 1)]
    m2 = C.np_mesh(me.name, np.concatenate([v.reshape(-1, 3), np.array(g.v, np.float32)]), np.concatenate([f.reshape(-1, 3), np.array(tri) + nv]), me.materials[0])
    m2.materials.append(bark)
    mi = np.zeros(nf + len(tri), np.int32)
    mi[nf:] = 1
    m2.polygons.foreach_set("material_index", mi)
    o.data = m2


def broadleaf(coll, name, r, leaves, bark, H, slim):
    clumps = 46
    cc = r.normal(size=(clumps, 3))
    cc /= np.linalg.norm(cc, axis=1)[:, None]
    cc *= (r.random(clumps) ** 0.45)[:, None] * np.array([slim, slim, 0.33]) * H
    cc[:, 2] += 0.62 * H
    n = 210
    d = r.normal(size=(clumps, n, 3))
    d /= np.linalg.norm(d, axis=2)[..., None]
    c = cc[:, None] + d * (r.uniform(0.6, 1.0, (clumps, n)) * 0.115 * H)[..., None]
    c, d = c.reshape(-1, 3), d.reshape(-1, 3) + r.normal(scale=0.5, size=(clumps * n, 3))
    d /= np.linalg.norm(d, axis=1)[:, None]
    s = np.cross(d, r.normal(size=d.shape))
    s /= np.linalg.norm(s, axis=1)[:, None]
    v, f = cards(c, d, s, r.uniform(0.32, 0.55, len(c)), r.uniform(0.22, 0.36, len(c)))
    o = C.add_obj(name, C.np_mesh(name, v, f, leaves), coll=coll)
    g = C.Geo().cyl(0.016 * H, 0.75 * H, bark, seg=7, r2=0.03)
    for k in range(0, clumps, 4):
        g.tube([(0, 0, 0.3 * H), tuple(cc[k] * [0.5, 0.5, 0.85]), tuple(cc[k])], 0.007 * H, bark, 5, r_end=0.02)
    join(o, g, bark)
    return o


def viaduct(stone, dark, steel):
    """Arched stone viaduct along X at y=VY; returns the x range of the deck."""
    xs = np.arange(-1200, 1200, 2.0)
    hh = height(xs, np.full_like(xs, VY))
    mid = float(river(VY))
    left = xs[(xs < mid) & (hh > DECK - 4)].max()
    right = xs[(xs > mid) & (hh > DECK - 4)].min()
    n = int(math.ceil((right - left) / SPAN))
    x0 = (left + right) / 2 - n * SPAN / 2
    g, hw, ra = C.Geo(), 3.3, SPAN / 2 - 2.1
    spring, seg = DECK - 2.6 - ra, 24
    for i in range(n):
        c = x0 + SPAN * (i + 0.5)
        arc = [(-ra * math.cos(math.pi * k / seg), spring + ra * math.sin(math.pi * k / seg)) for k in range(seg + 1)]
        for y, fl in ((-hw, 0), (hw, 1)):
            strips = list(zip(arc, arc[1:])) + [((-SPAN / 2, spring), (-ra, spring)), ((ra, spring), (SPAN / 2, spring))]
            for a, b in strips:
                q = [(c + a[0], VY + y, a[1]), (c + b[0], VY + y, b[1]), (c + b[0], VY + y, DECK - 0.6), (c + a[0], VY + y, DECK - 0.6)]
                g.add(q, [(3, 2, 1, 0) if fl else (0, 1, 2, 3)], stone)
            # voussoir ring, proud of the wall
            ring = [(c + a * (1 + k / ra), VY + y * 1.05, spring + (b - spring) * (1 + k / ra)) for a, b in arc for k in (0, 1.1)]
            ring += [(p[0], VY + y * 0.98, p[2]) for p in ring]
            m = 2 * (seg + 1)
            fs = [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(seg)] + [(2 * k + 1, 2 * k + 3, m + 2 * k + 3, m + 2 * k + 1) for k in range(seg)]
            g.add(ring, fs, stone)
        g.add([(c + a, VY + s * hw, b) for a, b in arc for s in (-1, 1)], [(2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2) for k in range(seg)], stone)
    for i in range(n + 1):
        x = x0 + SPAN * i
        base = float(min(height(np.array(x + a), np.array(VY + b)) for a in (-4, 4) for b in (-5, 5))) - 6
        hgt = spring - base
        if hgt > 0:
            tw, td = 2.1, hw
            bw, bd = tw + hgt * 0.022, td + hgt * 0.03
            v = [(x + sx * w, VY + sy * d, z) for z, w, d in ((base, bw, bd), (spring, tw, td)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            g.add(v, [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)], stone)
            g.box((2 * tw + 0.9, 2 * td + 0.9, 0.7), stone, (x, VY, spring))
    a, b = x0 - 60, x0 + n * SPAN + 60
    g.box((b - a, 2 * hw + 1.0, 0.7), stone, ((a + b) / 2, VY, DECK - 0.3))
    for s in (-1, 1):
        g.box((b - a, 0.35, 1.0), stone, ((a + b) / 2, VY + s * (hw + 0.3), DECK + 0.5))
        g.box((b - a, 0.09, 0.16), steel, ((a + b) / 2, VY + s * 0.72, DECK + 0.33))
    g.box((b - a, 3.2, 0.25), dark, ((a + b) / 2, VY, DECK + 0.14))
    k = a + 10
    while k < b:
        g.cyl(0.11, 6.6, dark, (k, VY + hw, DECK), seg=8).box((0.08, 3.4, 0.08), dark, (k, VY + 1.65, DECK + 6.2))
        k += 34.5
    for z in (5.6, 6.3):
        g.box((b - a, 0.035, 0.035), dark, ((a + b) / 2, VY, DECK + z))
    g.obj("Viaduct", sharp=30)
    return a, b


def train(red, cream, dark, glow, steel):
    T = C.add_obj("Train", None)
    ln, n = 19.0, 5
    g = C.Geo()
    for i in range(n):
        c = -i * (ln + 0.6)
        prof = C.rounded_rect(2.9, 3.0, 0.45, 5)
        g.prism(prof, ln, red, (c - ln / 2, 0, 2.35), (math.pi / 2, 0, math.pi / 2))
        for s in (-1, 1):
            g.box((ln - 1.2, 0.05, 1.0), dark, (c, s * 1.45, 2.85))
            for k in range(8):
                g.box((1.55, 0.05, 0.75), glow, (c - ln / 2 + 1.95 + k * 2.16, s * 1.475, 2.87))
            g.box((ln - 0.4, 0.05, 0.22), cream, (c, s * 1.455, 1.75))
        g.box((ln - 3, 1.6, 0.35), dark, (c, 0, 4.0)).box((ln - 1.5, 2.2, 0.5), dark, (c, 0, 0.75))
        for k in (-6.6, -4.6, 4.6, 6.6):
            for s in (-1, 1):
                g.cyl(0.45, 0.14, steel, (c + k, s * 0.75, 0.46), (math.pi / 2, 0, 0), 20)
    for e, x in ((1, ln / 2), (-1, -(n - 1) * (ln + 0.6) - ln / 2)):
        g.box((0.12, 2.2, 0.95), dark, (x + e * 0.02, 0, 3.0))
        for s in (-1, 1):
            g.ball(0.16, glow, (x + e * 0.03, s * 0.95, 1.5), seg=12, rings=6)
    g.tube([(-3, 0, 4.1), (-2, 0, 4.8), (-3, 0, 5.45)], 0.05, dark, 6).box((0.2, 1.4, 0.06), dark, (-3, 0, 5.48))
    g.obj("Train body", parent=T, bevel=0.04)
    return T


def build(ctx):
    r = np.random.default_rng(getattr(ctx, "seed", 0) + 5)
    C.setup(ctx, look_="AgX - High Contrast", exposure=0.7, max_bounces=6, diffuse_bounces=3, glossy_bounces=2, transmission_bounces=3, transparent_max_bounces=4,
            caustics_reflective=False, caustics_refractive=False, sample_clamp_indirect=6.0)  # fmt: skip
    sd = (math.cos(SUN_AZ) * math.cos(SUN_EL), math.sin(SUN_AZ) * math.cos(SUN_EL), math.sin(SUN_EL))
    sun = C.light("SUN", (0, 0, 0), 9.0, "#FFC890", math.radians(0.9), name="Sun")
    sun.rotation_euler = C.look(sd, (0, 0, 0))
    w, nt, bg = C.world()
    co = C.node(nt, "TexCoord").outputs["Generated"]
    z = C.node(nt, "SeparateXYZ", {0: co}).outputs[2]
    sky = C.ramp(nt, z, [(0.0, "#C6CBD6"), (0.06, "#BCCBE0"), (0.25, "#86A9D6"), (0.8, "#4573B8")])
    dt = C.math_(nt, "MAXIMUM", C.node(nt, "VectorMath", {0: co, 1: sd}, operation="DOT_PRODUCT").outputs["Value"], 0.0)
    sky = C.mix(nt, C.math_(nt, "POWER", dt, 6.0), sky, "#FFD7A6")
    cl = C.node(nt, "TexNoise", {"Vector": C.node(nt, "Mapping", {"Vector": co, "Scale": (1.6, 1.6, 8.0)}).outputs[0], "Scale": 2.2, "Detail": 10, "Roughness": 0.6, "Distortion": 0.4})
    cf = C.node(nt, "MapRange", {0: cl.outputs[0], 1: 0.5, 2: 0.72}, interpolation_type="SMOOTHSTEP").outputs[0]
    sky = C.mix(nt, C.math_(nt, "MULTIPLY", cf, 0.8), sky, C.mix(nt, C.math_(nt, "POWER", dt, 3.0), "#E3DDE6", "#FFE3BF"))
    nt.links.new(sky, bg.inputs[0])
    bg.inputs[1].default_value = 1.0

    # ---- terrain, 5 M triangles
    nx, ny = 1500, 1700
    xs = np.sign(np.linspace(-1, 1, nx)) * np.abs(np.linspace(-1, 1, nx)) ** 1.35 * 3400
    ys = -350 + np.linspace(0, 1, ny) ** 1.5 * 6900
    X, Y = np.meshgrid(xs, ys)
    Z = height(X, Y)
    i = np.arange(nx * ny, dtype=np.int32).reshape(ny, nx)
    f = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    m, gt, out = C.new_mat("Ground")
    g = C.node(gt, "NewGeometry")
    nz = C.node(gt, "SeparateXYZ", {0: g.outputs["Normal"]}).outputs[2]
    pz = C.node(gt, "SeparateXYZ", {0: g.outputs["Position"]}).outputs[2]
    n1 = C.node(gt, "TexNoise", {"Vector": g.outputs["Position"], "Scale": 0.02, "Detail": 12, "Roughness": 0.68}).outputs[0]
    n2 = C.node(gt, "TexNoise", {"Vector": g.outputs["Position"], "Scale": 0.35, "Detail": 6}).outputs[0]
    grass = C.mix(gt, n2, C.ramp(gt, n1, [(0.35, "#5C6B2C"), (0.55, "#8A8A3E"), (0.7, "#A8893F")]), "#4B5A28")
    rockc = C.ramp(gt, n1, [(0.35, "#4F4A48"), (0.6, "#857D77")])
    c = C.mix(gt, C.node(gt, "MapRange", {0: C.math_(gt, "MULTIPLY_ADD", n1, 0.3, nz), 1: 0.98, 2: 0.86}).outputs[0], grass, rockc)
    c = C.mix(gt, C.node(gt, "MapRange", {0: C.math_(gt, "MULTIPLY_ADD", n1, 200.0, pz), 1: 560, 2: 700}).outputs[0], c, rockc)
    sn = C.math_(gt, "MULTIPLY", C.node(gt, "MapRange", {0: C.math_(gt, "MULTIPLY_ADD", n1, 420.0, pz), 1: 880, 2: 1010}).outputs[0], C.node(gt, "MapRange", {0: nz, 1: 0.5, 2: 0.68}).outputs[0])
    c = C.mix(gt, sn, c, "#F4F6FB")
    p = C.node(gt, "BsdfPrincipled", {"Base Color": c, "Roughness": 0.9})
    b = C.node(gt, "Bump", {"Height": C.math_(gt, "ADD", n1, C.math_(gt, "MULTIPLY", n2, 0.06)), "Strength": 0.8, "Distance": 12.0})
    gt.links.new(b.outputs[0], p.inputs["Normal"])
    gt.links.new(p.outputs[0], out.inputs[0])
    C.add_obj("Terrain", C.np_mesh("Terrain", np.stack([X, Y, Z], -1).reshape(-1, 3), f, hazed(m)))
    wm = C.mat("Lake", "#0C2B33", 0.03, ior=1.333)
    wt = wm.node_tree
    wn = C.node(wt, "TexNoise", {"Vector": C.node(wt, "NewGeometry").outputs["Position"], "Scale": 0.35, "Detail": 5, "W": 0.0}, noise_dimensions="4D")
    C.key(wn.inputs["W"], "default_value", 1, 0.0, "LINEAR")
    C.key(wn.inputs["W"], "default_value", ctx.frames, 0.35 * ctx.frames / ctx.fps, "LINEAR")
    bp = C.node(wt, "Bump", {"Height": wn.outputs[0], "Strength": 0.12, "Distance": 0.25})
    wt.links.new(bp.outputs[0], C.principled(wm).inputs["Normal"])
    C.Geo().box((900, 3600, 0.1), hazed(wm), (0, 1400, 0.4)).obj("Water")

    # ---- viaduct and train
    st = C.mat("Granite", "#A39A8C", 0.85)
    t_, p = st.node_tree, C.principled(st)
    co = C.node(t_, "SeparateXYZ", {0: C.node(t_, "NewGeometry").outputs["Position"]})
    uv = C.node(t_, "CombineXYZ", {0: C.math_(t_, "ADD", co.outputs[0], co.outputs[1]), 1: co.outputs[2]}).outputs[0]
    br = C.node(t_, "TexBrick", {"Vector": uv, "Color1": "#B5AA99", "Color2": "#8C8375", "Mortar": "#5F584E", "Scale": 1.0, "Mortar Size": 0.035, "Brick Width": 1.5, "Row Height": 0.62})
    no = C.node(t_, "TexNoise", {"Vector": C.node(t_, "NewGeometry").outputs["Position"], "Scale": 0.12, "Detail": 9, "Roughness": 0.7}).outputs[0]
    t_.links.new(C.mix(t_, 0.8, br.outputs[0], C.ramp(t_, no, [(0.3, "#6E675C"), (0.65, "#FFFFFF")]), "MULTIPLY"), p.inputs["Base Color"])
    hazed(st)
    dark, steel = hazed(C.mat("Dark metal", "#1C1E22", 0.5, 0.3)), hazed(C.mat("Rail", "#8E8A86", 0.3, 1.0))
    red, cream = hazed(C.mat("Train red", "#D01F1A", 0.25, coat_weight=0.6)), hazed(C.mat("Train cream", "#F3EAD8", 0.3))
    glow = C.emit("Cabin light", "#FFCF87", 4.5)
    a, b = viaduct(st, dark, steel)
    T = train(red, cream, dark, glow, steel)
    mid = float(river(VY))
    travel = 17.0 * ctx.frames / ctx.fps
    C.key(T, "location", 1, (mid + 48 - travel / 2, VY, DECK + 0.4), "LINEAR")
    C.key(T, "location", ctx.frames, (mid + 48 + travel / 2, VY, DECK + 0.4), "LINEAR")

    # ---- a hamlet by the lake
    walls, roof, wd = hazed(C.mat("Chalk wall", "#EFE6D6", 0.8)), hazed(C.mat("Roof", "#8C3B28", 0.7)), hazed(C.mat("Chalet wood", "#6B4327", 0.7))
    houses = []
    for k in range(400):
        if len(houses) >= 26:
            break
        y = r.uniform(600, 1250)
        s = 1 if r.random() < 0.6 else -1
        lk = 16 + 95 * math.exp(-(((y - 860) / 260) ** 2))
        x = float(river(y)) + s * (lk + r.uniform(16, 85))
        if any(math.hypot(x - q[0], y - q[1]) < 21 for q in houses):
            continue
        houses.append((x, y))
        h0 = float(height(np.array(x), np.array(y)))
        W, D, H = r.uniform(7, 9), r.uniform(9, 13), r.uniform(4.5, 6)
        g = C.Geo().box((W, D, H * 0.55 + 4), walls, (0, 0, H * 0.275 - 2)).box((W + 0.3, D + 0.3, H * 0.45), wd, (0, 0, H * 0.775))
        q = W * 0.42
        g.add([(-W / 2, sy * D / 2, H) for sy in (-1, 1)] + [(W / 2, sy * D / 2, H) for sy in (-1, 1)] + [(0, sy * D / 2, H + q) for sy in (-1, 1)], [(0, 2, 4), (3, 1, 5)], wd)
        for sx in (-1, 1):
            g.box((math.hypot(W / 2, q) + 1.4, D + 2.2, 0.3), roof, (sx * W * 0.28, 0, H + q * 0.46), (0, sx * math.atan2(q, W / 2), 0))
            for yy in (-0.28, 0.0, 0.28):
                g.box((0.1, 1.1, 1.2), glow, (sx * W / 2, yy * D, H * 0.3))
        for xx in (-0.25, 0.25):
            g.box((1.1, 0.1, 1.2), glow if r.random() < 0.6 else dark, (xx * W, -D / 2 - 0.02, H * 0.3)).box((1.0, 0.1, 1.0), glow if r.random() < 0.5 else dark, (xx * W, -D / 2 - 0.18, H * 0.75))
        g.obj("Chalet", (x, y, h0), (0, 0, r.uniform(-0.5, 0.5)), sharp=20)

    # ---- trees
    coll = C.hidden_collection("Trees")
    bark = hazed(C.mat("Bark", "#5A4636", 0.9))
    spruce = foliage("Spruce", [(0.0, "#1F3A24"), (0.5, "#2F4F2C"), (1.0, "#45602F")], 0.15)
    larch = foliage("Larch", [(0.0, "#C98A22"), (0.5, "#E0A62E"), (1.0, "#B9701E")], 0.35)
    beech = foliage("Beech", [(0.0, "#A8431E"), (0.25, "#C9702A"), (0.55, "#DDA236"), (0.8, "#B9A23C"), (1.0, "#6F8436")], 0.4)
    for k in range(5):
        conifer(coll, f"a{k} spruce", r, spruce, bark, 17 + 2.6 * k, 0.17 + 0.012 * (k % 3))
    for k in range(3):
        conifer(coll, f"b{k} larch", r, larch, bark, 15 + 3 * k, 0.16)
    for k in range(4):
        broadleaf(coll, f"c{k} beech", r, beech, bark, 11 + 1.8 * k, 0.24 + 0.02 * (k % 2))
    cx, cy = -70.0, -160.0  # roughly where the camera flies
    pts = []
    for y0, y1, gap in ((-150, 900, 6.2), (900, 2000, 7.6), (2000, 3600, 10.5)):
        gx, gy = np.meshgrid(np.arange(-2100, 2100, gap), np.arange(y0, y1, gap))
        gx, gy = gx.ravel() + r.uniform(-0.48, 0.48, gx.size) * gap, gy.ravel() + r.uniform(-0.48, 0.48, gx.size) * gap
        k = np.abs(gx - cx) < 90 + 0.86 * (gy - cy)
        pts.append(np.stack([gx[k], gy[k]], 1))
    P = np.concatenate(pts)
    x, y = P[:, 0], P[:, 1]
    h = height(x, y)
    e = 3.0
    slope = np.hypot(height(x + e, y) - h, height(x, y + e) - h) / e
    clear = C.fbm(x / 230 + 7, y / 230, 4, 31)
    dens = np.clip((clear + 0.28) * 4, 0, 1) * np.clip((560 + 120 * C.fbm(x / 90, y / 90, 3, 77) - h) / 120, 0, 1) * np.clip((1.35 - slope) * 3, 0, 1)
    near = np.abs(x - river(y))
    lake = 16 + 95 * np.exp(-(((y - 860) / 260) ** 2))
    dens *= np.clip((near - lake - 5) / 14, 0, 1)
    dens *= np.where((np.abs(y - VY) < 9.5) & (h > -2), 0, 1)
    k = (r.random(len(x)) < dens) & (h > 1.0)
    H_ = np.array(houses)
    for hx, hy in H_:
        k &= np.hypot(x - hx, y - hy) > 11
    x, y, h = x[k], y[k], h[k]
    # species: beech low and near water, larch in drifts, spruce everywhere
    mixn = C.fbm(x / 160, y / 160, 4, 55)
    u = r.random(len(x))
    pb = np.clip(0.75 - h / 260 + 0.7 * mixn, 0.03, 0.85)
    pl = np.clip(0.18 + 0.9 * C.fbm(x / 120 + 3, y / 120, 4, 66) + h / 1800, 0.03, 0.8)
    kind = np.where(u < pb, 2, np.where(r.random(len(x)) < pl, 1, 0))
    idx = np.where(kind == 0, r.integers(0, 5, len(x)), np.where(kind == 1, 5 + r.integers(0, 3, len(x)), 8 + r.integers(0, 4, len(x))))
    rot = np.stack([r.normal(0, 0.025, len(x)), r.normal(0, 0.025, len(x)), r.uniform(0, C.TAU, len(x))], 1)
    C.scatter("Forest", np.stack([x, y, h - 0.4], 1), rot, r.uniform(0.62, 1.12, len(x)) * np.clip(1.1 - h / 1500, 0.6, 1), idx, coll)

    cam = C.camera(40, clip=(1, 12000))
    C.cam_path(cam, lambda t: C.lerp((-105, -95, 118), (-55, 20, 108), C.smooth(t)), lambda t: C.lerp((mid + 25, VY, 74), (mid + 35, VY + 60, 72), C.smooth(t)), ctx)
