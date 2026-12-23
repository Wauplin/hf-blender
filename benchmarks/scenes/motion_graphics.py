"""Motion graphics: a rippling field of flat-shaded blocks, spinning Bauhaus tiles and a 3D frame counter.

Cost driver: none. Emission only, no light transport at all: measures engine overhead (sync, kernel start, denoise, save).
"""

import math

import _common as C

SAMPLES = 16
N = 30  # blocks per side
INK, CREAM, CORAL, TEAL, SUN, PINK, BLUE = "#191B3A", "#F6EBDA", "#FF5B45", "#12A594", "#FFB81F", "#F9A9B9", "#3457F0"


def flat(name, color, deep=False):
    """Emission whose brightness only depends on which way the face points: the graphic "three-tone" look."""
    m, nt, out = C.new_mat(name)
    n = C.node(nt, "SeparateXYZ", {0: C.node(nt, "NewGeometry").outputs["Normal"]})
    ax, ay, az = (C.math_(nt, "ABSOLUTE", n.outputs[i]) for i in range(3))
    k = C.math_(nt, "MULTIPLY_ADD", ax, 0.42, C.math_(nt, "MULTIPLY_ADD", ay, 0.66, az), clamp=True)
    # fake contact shade: the sides sink into darkness below the top of the block
    z = C.node(nt, "SeparateXYZ", {0: C.node(nt, "TexCoord").outputs["Object"]}).outputs[2]
    k = C.math_(nt, "MULTIPLY", k, C.math_(nt, "MULTIPLY_ADD", z, 0.2, 1.0, clamp=True)) if deep else k
    e = C.node(nt, "Emission", {"Color": C.rgba(color), "Strength": k})
    nt.links.new(e.outputs[0], out.inputs[0])
    return m


def sector(r, a0, a1, cx=0.0, cy=0.0, seg=20, r0=0.0):
    p = [(cx + r * math.cos(a0 + (a1 - a0) * i / seg), cy + r * math.sin(a0 + (a1 - a0) * i / seg)) for i in range(seg + 1)]
    if r0:
        p += [(cx + r0 * math.cos(a1 + (a0 - a1) * i / seg), cy + r0 * math.sin(a1 + (a0 - a1) * i / seg)) for i in range(seg + 1)]
    elif abs(a1 - a0) < C.TAU - 0.01:
        p.append((cx, cy))
    else:
        p.pop()
    return p


def patterns(mats):
    """Flat tile motifs (unit tile, a hair above the block top), as shared meshes."""
    h, q, out = 0.46, math.pi / 2, []

    def motif(name, *polys):
        g = C.Geo()
        for poly, m, z in polys:
            g.prism(poly, 0.012, mats[m], (0, 0, z))
        out.append((g.mesh(name, smooth=False), {m for _, m, _ in polys}))

    for a, b in ((CREAM, CORAL), (INK, SUN), (CREAM, BLUE), (PINK, INK), (SUN, TEAL)):
        motif("quarter", (sector(0.92, 0, q, -h, -h), a, 0), (sector(0.46, 0, q, -h, -h), b, 0.012))
        motif("petals", (sector(0.46, 0, q, -h, -h) , a, 0), (sector(0.46, 2 * q, 3 * q, h, h), a, 0), (sector(0.15, 0, 4 * q), b, 0))
        motif("half", (sector(0.44, 0, 2 * q, 0, 0.01), a, 0), (sector(0.44, 2 * q, 4 * q, 0, -0.01), b, 0))
        motif("ring", (sector(0.4, 0, 3.999 * q, r0=0.24), a, 0), (sector(0.13, 0, 4 * q), b, 0))
        motif("arcs", *[(sector(r, 0, q, -h, -h, r0=r - 0.13), c, 0) for r, c in ((0.9, a), (0.66, b), (0.42, a))])
        motif("tri", ([(-h, -h), (h, -h), (-h, h)], a, 0), ([(h, h), (0.02, h), (h, 0.02)], b, 0))
    return out


def build(ctx):
    r = C.rng(ctx, 1)
    s = C.setup(ctx, view="Standard", max_bounces=0)
    s.view_settings.look = "None"
    C.world(INK, 1.0)
    mats = {c: flat("Flat " + c, c) for c in (INK, CREAM, CORAL, TEAL, SUN, PINK, BLUE)}
    cols = [CORAL, TEAL, SUN, PINK, BLUE, CREAM, INK]
    blocks = {}
    for c in cols:
        blocks[c] = C.Geo().prism(C.rounded_rect(0.97, 0.97, 0.07, 3), 6, flat("Block " + c, c, True), (0, 0, -6)).mesh("Block", sharp=20)
    pats = patterns(mats)
    F = ctx.frames
    # the stage: a clean slab in the middle that carries the counter
    sx, sy = 13, 7
    hb = N // 2
    for i in range(N):
        for j in range(N):
            x, y = i - hb + 0.5, j - hb + 0.5
            if abs(x) < sx / 2 and abs(y) < sy / 2:
                continue
            c = r.choices(cols, (5, 4, 4, 3, 3, 3, 2))[0]
            b = C.add_obj("Block", blocks[c], (x, y, 0))
            p = C.add_obj("Tile", r.choice([p for p, used in pats if c not in used]), (0, 0, 0.001), (0, 0, r.randrange(4) * math.pi / 2), parent=b)
            d = math.hypot(x * 0.8, y)
            amp = 0.35 + 0.085 * d
            C.bake(b, "location", lambda t, x=x, y=y, d=d, amp=amp: (x, y, amp * math.sin(d * 0.62 - t * C.TAU * 2) + 0.012 * d * d), ctx, 4)
            # quarter turns that travel outwards with the wave
            z = p.rotation_euler.z
            for turn in range(3):
                f0 = 1 + F * (0.03 + 0.30 * turn + d * 0.013)
                if f0 + F * 0.09 < F:
                    C.key(p, "rotation_euler", f0, (0, 0, z))
                    C.key(p, "scale", f0, (1, 1, 1))
                    z += math.pi / 2
                    C.key(p, "scale", f0 + F * 0.045, (0.7, 0.7, 1))  # corners stay inside the block
                    C.key(p, "rotation_euler", f0 + F * 0.09, (0, 0, z))
                    C.key(p, "scale", f0 + F * 0.09, (1, 1, 1))

    g = C.Geo().prism(C.rounded_rect(sx - 0.04, sy - 0.04, 0.3, 6), 6, mats[INK], (0, 0, -6))
    g.obj("Stage", (0, 0, 1.5), sharp=20)
    top = 1.5

    # counter: ten digits per column, one visible at a time (hide_render keys survive in a saved .blend)
    def pop(o, f0, z):
        C.key(o, "scale", 1, (0.001,) * 3)
        C.key(o, "scale", f0, (0.001,) * 3)
        C.key(o, "scale", f0 + F * 0.05, (1.12,) * 3)
        C.key(o, "scale", f0 + F * 0.075, (1, 1, 1))

    for k, ch in enumerate("FRAME"):
        o = C.text("Letter " + ch, ch, 2.0, mats[CREAM], extrude=0.22, bold=0.04, loc=(-4.75 + 1.42 * k, 1.95, top + 0.22))
        pop(o, 1 + k * F * 0.008, 0)
    digits = [str(f).zfill(3) for f in range(1, F + 1)]
    for col, color in enumerate((CORAL, SUN, TEAL)):
        for d in "0123456789":
            if not any(x[col] == d for x in digits):
                continue
            o = C.text(f"Digit {col}{d}", d, 4.1, mats[color], extrude=0.45, bold=0.07, loc=(-4.1 + 2.95 * col, -0.75, top + 0.45))
            prev = None
            for f, x in enumerate(digits, 1):
                hide = x[col] != d
                if hide != prev:
                    C.key(o, "hide_render", f, hide, "CONSTANT")
                    C.key(o, "hide_viewport", f, hide, "CONSTANT")
                    prev = hide
    # progress bar and dial
    C.Geo().prism(C.rounded_rect(11.4, 0.34, 0.16), 0.05, mats[BLUE]).obj("Track", (0, -2.95, top))
    bar = C.Geo().prism([(x + 5.7, y) for x, y in C.rounded_rect(11.4, 0.34, 0.16)], 0.22, mats[CREAM]).obj("Bar", (-5.7, -2.95, top))
    C.key(bar, "scale", 1, (0.03, 1, 1), "LINEAR")
    C.key(bar, "scale", F, (1, 1, 1), "LINEAR")
    dial = C.add_obj("Dial", None, (4.75, 1.0, top))
    C.Geo().cyl(1.35, 0.3, mats[PINK], seg=64).obj("Dial plate", parent=dial)
    C.Geo().prism(sector(1.05, 0, math.pi, r0=0.62), 0.25, mats[INK], (0, 0, 0.3)).prism(sector(0.36, 0, C.TAU), 0.5, mats[CORAL], (0, 0, 0.3)).obj("Dial hand", parent=dial)
    C.key(dial, "rotation_euler", 1, (0, 0, 0), "LINEAR")
    C.key(dial, "rotation_euler", F, (0, 0, -C.TAU * 2), "LINEAR")

    cam = C.camera(ortho=17, clip=(0.1, 200))
    az0, az1, el = math.radians(-128), math.radians(-112), math.radians(48)

    def pos(t):
        a = C.lerp(az0, az1, C.smooth(t))
        return (60 * math.cos(a) * math.cos(el), 60 * math.sin(a) * math.cos(el), 60 * math.sin(el) + 1)

    C.cam_path(cam, pos, lambda t: (0, 0, 1), ctx)
    C.key(cam.data, "ortho_scale", 1, 25)
    C.key(cam.data, "ortho_scale", F, 20)
