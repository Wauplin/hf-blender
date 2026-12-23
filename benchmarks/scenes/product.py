"""Product shot: a pocket radio on a turntable, tone-on-tone studio, softboxes and shallow depth of field.

Cost driver: soft area lights and glossy reflections, few triangles. An easy, very common job.
"""

import math

import _common as C

SAMPLES = 128


def perforated(g, m, w, h, r, pitch, y, cx, cz, corner):
    """A metal grille with real round holes, in the XZ plane, facing -Y."""
    nx, nz, seg, t = int(w / pitch), int(h / pitch), 16, 0.012
    for i in range(nx):
        for j in range(nz):
            x, z = (i - nx / 2 + 0.5) * pitch, (j - nz / 2 + 0.5) * pitch
            ex, ez = abs(x) - (w / 2 - corner), abs(z) - (h / 2 - corner)
            if ex > 0 and ez > 0 and math.hypot(ex, ez) > corner - pitch * 0.4:
                continue
            v, f = [], []
            for k in range(seg):
                a = C.TAU * (k + 0.5) / seg
                c, s = math.cos(a), math.sin(a)
                q = pitch / 2 / max(abs(c), abs(s))
                v += [(cx + x + c * q, y, cz + z + s * q), (cx + x + c * r, y, cz + z + s * r), (cx + x + c * r, y + t, cz + z + s * r)]
            for k in range(seg):
                a, b = 3 * k, 3 * ((k + 1) % seg)
                f += [(a, b, b + 1, a + 1), (a + 1, b + 1, b + 2, a + 2)]
            g.add(v, f, m)


def brushed(name, color, rough=0.24):
    """Turned aluminium: concentric micro-grooves as bump, anisotropic highlight."""
    m = C.mat(name, color, rough, 1.0, anisotropic=0.6)
    nt = m.node_tree
    co = C.node(nt, "TexCoord").outputs["Object"]
    s = C.node(nt, "SeparateXYZ", {0: co})
    rad = C.math_(nt, "SQRT", C.math_(nt, "ADD", C.math_(nt, "MULTIPLY", s.outputs[0], s.outputs[0]), C.math_(nt, "MULTIPLY", s.outputs[1], s.outputs[1])))
    n = C.node(nt, "TexNoise", {"W": C.math_(nt, "MULTIPLY", rad, 900.0), "Detail": 2}, noise_dimensions="1D")
    b = C.node(nt, "Bump", {"Height": n.outputs[0], "Strength": 0.08, "Distance": 0.01})
    nt.links.new(b.outputs[0], C.principled(m).inputs["Normal"])
    t = C.node(nt, "Tangent", direction_type="RADIAL", axis="Z")
    nt.links.new(t.outputs[0], C.principled(m).inputs["Tangent"])
    return m


def knob(parent, name, r, h, loc, alu, mark, teeth):
    """Knurled knob along local Z; the parent frame points it at the viewer."""
    g = C.Geo()
    g.lathe([(0, 0), (r * 1.1, 0), (r * 1.1, h * 0.12), (r * 0.9, h * 0.12)], alu, 96)
    g.lathe([(r, h * 0.12), (r, h * 0.88)], alu, teeth * 6, wob=lambda a: 1 + 0.016 * max(-0.6, min(0.6, math.sin(a * teeth))))
    g.lathe([(r * 1.02, h * 0.86), (r * 1.02, h * 0.89), (r * 0.95, h), (r * 0.86, h), (r * 0.84, h * 0.97), (0, h * 0.95)], alu, 128)
    o = g.obj(name, loc, (math.pi / 2, 0, 0), parent=parent, sharp=28)
    C.Geo().box((r * 0.07, r * 0.36, 0.006), mark, (0, r * 0.6, h * 0.965)).obj(name + " mark", parent=o, bevel=0.001)
    return o


def build(ctx):
    F = ctx.frames
    C.setup(ctx, exposure=0.15, max_bounces=8, diffuse_bounces=4, glossy_bounces=4, transmission_bounces=6, caustics_reflective=False, caustics_refractive=False)
    C.world("#FFD9C7", 0.22)

    red = C.mat("Coral shell", "#DB3A22", 0.32, coat_weight=0.35, coat_roughness=0.12, bump=(420, 0.03))
    cream = C.mat("Cream plastic", "#F1E3CC", 0.42, bump=(500, 0.025))
    dark = C.mat("Dark rubber", "#17130F", 0.62)
    alu = brushed("Turned aluminium", "#D9D6D0")
    plate = C.mat("Satin aluminium", "#CFCBC4", 0.27, 1.0, bump=(260, 0.03))
    chrome = C.mat("Chrome", "#E9E8E6", 0.05, 1.0)
    leather = C.mat("Leather", "#7A3E1D", 0.5, bump=(70, 0.35), coat_weight=0.15, coat_roughness=0.4)
    thread = C.mat("Thread", "#E9D2A6", 0.8)
    ink = C.mat("Print", "#2A211C", 0.5)
    orange = C.mat("Needle", "#FF4A12", 0.3, emission_color="#FF4A12", emission_strength=1.2)
    glow = C.mat("Dial paper", "#FFC46B", 0.6, emission_color="#FFA63D", emission_strength=1.15)
    glass = C.mat("Dial glass", "#FFFFFF", 0.02, transmission_weight=1.0, ior=1.45)
    glass.thickness_mode = "SLAB"  # EEVEE only: a thin pane, not a solid lens
    cloth = C.mat("Speaker cloth", "#1B1614", 0.9, bump=(300, 0.4))
    set_ = C.mat("Backdrop", "#E58C72", 0.75, bump=(60, 0.02))
    podium = C.mat("Podium", "#EFA58C", 0.55, bump=(180, 0.03))

    # seamless backdrop
    n, prof = 24, [(-9, 0.0)]
    prof += [(3.2 + 2.4 * math.sin(a), 2.4 - 2.4 * math.cos(a)) for a in (math.pi / 2 * i / n for i in range(n + 1))]
    prof += [(5.6, 10)]
    v = [(x, y, z) for y, z in prof for x in (-14, 14)]
    C.Geo().add(v, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(prof) - 1)], set_).obj("Backdrop", sharp=0)
    ps = [(0, 0), (1.6, 0), (1.6, 0.3), (0, 0.3)]
    C.Geo().lathe(ps, podium, 160).obj("Podium", (0, 0, 0), bevel=0.03, segments=4)
    C.Geo().cyl(1.36, 0.035, chrome, seg=128).obj("Turntable gap", (0, 0, 0.298))
    # soft shapes behind, to give the blur something to do
    C.Geo().ball(0.62, C.mat("Ball", "#F2D6BE", 0.4), seg=64, rings=32).obj("Ball", (-2.25, 2.0, 0.62))
    arch = [(-0.95, 0)] + [(0.95 * math.cos(a), 1.3 + 0.95 * math.sin(a)) for a in (math.pi - math.pi * i / 40 for i in range(41))] + [(0.95, 0)]
    arch += [(0.5, 0)] + [(0.5 * math.cos(a), 1.3 + 0.5 * math.sin(a)) for a in (math.pi * i / 40 for i in range(41))] + [(-0.5, 0)]
    C.Geo().prism(arch[::-1], 0.6, podium, rot=(math.pi / 2, 0, 0)).obj("Arch", (2.3, 2.6, 0), (0, 0, -0.35), bevel=0.02)

    turn = C.add_obj("Turntable", None, (0, 0, 0.333))
    C.Geo().cyl(1.33, 0.06, podium, seg=160).obj("Plate", parent=turn, bevel=0.012, segments=3)
    radio = C.add_obj("Radio", None, (0, 0, 0.06), parent=turn)

    W, H, D = 1.75, 1.08, 0.46
    zc = 0.05 + H / 2
    up = (math.pi / 2, 0, 0)  # local XY -> XZ, extrusion towards -Y
    C.Geo().prism(C.rounded_rect(W, H, 0.17, 16), D, red).obj("Shell", (0, D / 2, zc), up, parent=radio, bevel=0.035, segments=5, sharp=30)
    C.Geo().prism(C.rounded_rect(W + 0.006, H + 0.006, 0.172, 16), 0.012, chrome).obj("Seam", (0, 0.05, zc), up, parent=radio, sharp=30)
    fy = -D / 2
    C.Geo().prism(C.rounded_rect(W - 0.13, H - 0.13, 0.115, 12), 0.03, cream).obj("Face", (0, fy + 0.012, zc), up, parent=radio, bevel=0.008, segments=3, sharp=30)
    ff = fy - 0.018
    # speaker
    gx, gw, gh = -0.33, 0.82, 0.72
    C.Geo().prism(C.rounded_rect(gw + 0.05, gh + 0.05, 0.085, 10), 0.014, chrome).obj("Grille rim", (gx, ff + 0.004, zc), up, parent=radio, bevel=0.005, sharp=30)
    C.Geo().prism(C.rounded_rect(gw, gh, 0.06, 10), 0.004, cloth).obj("Cloth", (gx, ff - 0.0085, zc), up, parent=radio)
    g = C.Geo()
    perforated(g, plate, gw - 0.01, gh - 0.01, 0.0088, 0.0268, ff - 0.022, gx, zc, 0.06)
    g.obj("Grille", parent=radio, smooth=False)
    # dial window
    dx, dz, dw, dh = 0.46, zc + 0.27, 0.6, 0.17
    C.Geo().prism(C.rounded_rect(dw + 0.04, dh + 0.04, 0.04, 8), 0.012, chrome).obj("Dial rim", (dx, ff + 0.003, dz), up, parent=radio, bevel=0.004, sharp=30)
    C.Geo().prism(C.rounded_rect(dw, dh, 0.026, 8), 0.003, glow).obj("Dial", (dx, ff - 0.008, dz), up, parent=radio)
    g = C.Geo()
    for i in range(41):
        big = i % 5 == 0
        g.box((0.0028, 0.002, 0.045 if big else 0.024), ink, (dx - 0.27 + 0.54 * i / 40, ff - 0.012, dz + 0.012 + (0 if big else 0.0105)))
    g.box((0.55, 0.002, 0.003), ink, (dx, ff - 0.012, dz + 0.035))
    g.obj("Scale", parent=radio, smooth=False)
    for i, t in enumerate(("88", "92", "96", "100", "104", "108")):
        C.text("Num", t, 0.036, ink, extrude=0.001, bold=0.0006, loc=(dx - 0.25 + 0.1 * i, ff - 0.012, dz - 0.04), rot=up, parent=radio)
    needle = C.Geo().box((0.006, 0.004, 0.14), orange).obj("Needle", (dx - 0.2, ff - 0.016, dz), parent=radio)
    C.Geo().prism(C.rounded_rect(dw, dh, 0.026, 8), 0.004, glass).obj("Dial glass", (dx, ff - 0.022, dz), up, parent=radio)
    # knobs
    big = knob(radio, "Tuning", 0.185, 0.13, (dx + 0.075, ff, zc - 0.09), alu, orange, 72)
    vol = knob(radio, "Volume", 0.062, 0.085, (dx - 0.235, ff, zc + 0.03), alu, orange, 30)
    knob(radio, "Tone", 0.062, 0.085, (dx - 0.235, ff, zc - 0.2), alu, orange, 30)
    g = C.Geo()
    for i in range(33):
        a = math.radians(210 - 240 * i / 32)
        rr = 0.228 if i % 4 == 0 else 0.223
        g.box((0.016 if i % 4 == 0 else 0.008, 0.002, 0.0035), ink, (dx + 0.075 + rr * math.cos(a), ff - 0.001, zc - 0.09 + rr * math.sin(a)), (0, -a, 0))
    g.obj("Knob ticks", parent=radio, smooth=False)
    C.text("Brand", "mira", 0.075, ink, extrude=0.001, bold=0.0012, loc=(dx + 0.21, ff - 0.001, zc - 0.385), rot=up, parent=radio)
    C.text("Model", "FM / 07", 0.03, ink, extrude=0.001, loc=(dx - 0.215, ff - 0.001, zc - 0.388), rot=up, parent=radio)
    # top: piano keys, antenna, leather handle
    top = 0.05 + H
    for i in range(4):
        C.Geo().box((0.12, 0.13, 0.05), cream if i else C.mat("Red key", "#FF5A2C", 0.35)).obj("Key", (-0.2 + 0.135 * i, 0, top + (0.012 if i else 0.0)), parent=radio, bevel=0.012, segments=3)
    ant = C.add_obj("Antenna", None, (0.68, 0.13, top + 0.015), (0, math.radians(24), 0), parent=radio)
    g = C.Geo().ball(0.03, chrome)
    z = 0.0
    for i, rr in enumerate((0.0135, 0.011, 0.0085, 0.006, 0.004)):
        g.cyl(rr, 0.3, chrome, (0, 0, z), seg=20)
        z += 0.3 - 0.01
    g.cyl(0.0095, 0.035, chrome, (0, 0, z), seg=20)
    g.obj("Antenna rods", parent=ant)
    for sx in (-1, 1):
        g = C.Geo().cyl(0.062, 0.045, alu, rot=(0, sx * math.pi / 2, 0), seg=48)
        g.obj("Strap stud", (sx * W / 2, 0, zc + 0.3), parent=radio, bevel=0.008)
    pts, wid = [], 0.075
    for i in range(61):
        a = math.pi * i / 60
        pts.append(((W / 2 + 0.028) * math.copysign(abs(math.cos(a)) ** 0.42, math.cos(a)), zc + 0.24 + 0.63 * math.sin(a) ** 0.62))
    g, st = C.Geo(), C.Geo()
    v = []
    for i, (x, z) in enumerate(pts):
        x0, z0 = pts[max(i - 1, 0)]
        x1, z1 = pts[min(i + 1, 60)]
        l = math.hypot(x1 - x0, z1 - z0)
        nx, nz = (z1 - z0) / l, -(x1 - x0) / l
        for yy, k in ((-wid, 0.0), (wid, 0.0), (wid, 0.026), (-wid, 0.026)):
            v.append((x + nx * k, yy, z + nz * k))
        if i % 2 == 0 and 0 < i < 60:
            for yy in (-wid + 0.014, wid - 0.014):
                st.box((0.006, 0.006, 0.026), thread, (x + nx * 0.027, yy, z + nz * 0.027), (0, math.atan2(x1 - x0, z1 - z0), 0))
    f = [(4 * i + k, 4 * i + (k + 1) % 4, 4 * i + 4 + (k + 1) % 4, 4 * i + 4 + k) for i in range(60) for k in range(4)]
    g.add(v, f + [(3, 2, 1, 0), (240, 241, 242, 243)], leather)
    g.obj("Strap", parent=radio, bevel=0.007, segments=3)
    st.obj("Stitches", parent=radio)
    g = C.Geo()
    for sx in (-0.6, 0.6):
        g.box((0.3, 0.3, 0.05), dark, (sx, 0, 0.026))
    g.obj("Feet", parent=radio, bevel=0.01)

    # softboxes
    C.light("AREA", (-2.6, -3.2, 5.2), 330, "#FFF4EA", 3.0, (0, 0, 0.8), size_y=2.0, name="Key")
    C.light("AREA", (4.6, 0.4, 2.6), 190, "#FFE2CC", 0.7, (0, 0, 0.9), size_y=3.4, name="Rim strip")
    C.light("AREA", (-4.4, 1.6, 2.4), 90, "#FFD2C2", 0.6, (0, 0, 0.9), size_y=3.0, name="Left strip")
    C.light("AREA", (0.6, -6.5, 1.0), 28, "#FFFFFF", 4.0, (0, 0, 0.8), size_y=1.2, name="Front fill")

    C.key(turn, "rotation_euler", 1, (0, 0, math.radians(-34)))
    C.key(turn, "rotation_euler", F, (0, 0, math.radians(26)))
    for f, a, x in ((1, 0.6, -0.2), (F * 0.25, 0.6, -0.2), (F * 0.55, -1.7, 0.14), (F * 0.7, -1.7, 0.14), (F * 0.95, -0.9, 0.03)):
        C.key(big, "rotation_euler", f, (math.pi / 2, a, 0))
        C.key(needle, "location", f, (dx + x, ff - 0.016, dz))
    vol.rotation_euler = (math.pi / 2, 0.9, 0)

    focus = C.add_obj("Focus", None, (0.05, -0.33, 1.0))
    cam = C.camera(80, 1.6, focus)
    C.cam_path(cam, lambda t: C.lerp((-1.0, -7.6, 2.4), (0.75, -6.9, 1.75), C.smooth(t)), lambda t: (0.04, 0, C.lerp(1.17, 1.14, t)), ctx)
