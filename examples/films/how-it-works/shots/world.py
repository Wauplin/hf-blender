"""The board: one table for the whole film, with its strip, its light, its camera and the paper boat that leads the way.

A shot calls `World(ctx, "price")` and adds the places that its camera can see. Times are always seconds of the film.
"""

import math

import bpy
import craft
import frames
import timing
from craft import Sheets, rounded
from mathutils import Vector


class World:
    def __init__(self, ctx, shot):
        self.ctx, self.kit, self.palette = ctx, ctx.kit, ctx.palette
        self.start = timing.STARTS[shot]
        self.span = range(ctx.start - 4, ctx.end + 5)
        self.display, self.mono = ctx.font("display"), ctx.font("mono")
        self.ease = ctx.kit.easing.ease
        self.table()
        self.rail()
        self.light()
        self.camera()
        self.leader()

    # --- time

    def second(self, frame):
        return self.start + (frame - self.ctx.start) / self.ctx.fps

    def bake(self, target, path, value):
        self.kit.easing.bake(target, path, list(self.span), [value(self.second(f)) for f in self.span])

    def visible(self, obj, when):
        frame_list = list(self.span)
        states = [0.0 if when(self.second(f)) else 1.0 for f in frame_list]
        if len(set(states)) == 1:
            obj.hide_render = obj.hide_viewport = bool(states[0])
            return
        self.kit.easing.bake(obj, "hide_render", frame_list, states)

    def ramp(self, t, start, length, ease="smoother"):
        return self.ease(ease, (t - start) / length)

    def place(self, name, title, back=4.35, left=-5.0):
        """An empty at a place of the board, its number and name printed on the table."""
        x, y = timing.PLACES[name]
        spot = craft.empty(f"Place {name}", (x, y, 0))
        number, word = title.split(" ", 1)
        craft.Sheets().cut(craft.disc(0.36, sides=40), 0.001, 0.02, self.palette["ink"]).object("Dot", spot, (left, back, 0))
        craft.words(number, 0.48, self.display, self.palette["paper"], (left, back - 0.17, 0.024), spot)
        craft.words(word, 0.62, self.display, self.palette["ink"], (left + 0.55, back - 0.21, 0.004), spot, "LEFT")
        return spot

    # --- set

    def table(self):
        size, z = 90, 0.0
        mesh = bpy.data.meshes.new("Table")
        mesh.from_pydata([(-size, -size, z), (size, -size, z), (size, size, z), (-size, size, z)], [], [(0, 1, 2, 3)])
        craft.link(bpy.data.objects.new("Table", mesh))
        mat = bpy.data.materials.new("Table")
        if mat.node_tree is None:
            mat.use_nodes = True
        tree = mat.node_tree
        new, wire = tree.nodes.new, tree.links.new
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Roughness"].default_value = 0.75
        shader.inputs["Specular IOR Level"].default_value = 0.25
        # A grid of small printed dots: it tells the eye how fast the camera goes.
        where = new("ShaderNodeTexCoord")
        cell = new("ShaderNodeVectorMath")
        cell.operation = "FRACTION"
        wire(where.outputs["Object"], cell.inputs[0])
        middle = new("ShaderNodeVectorMath")
        middle.operation = "DISTANCE"
        middle.inputs[1].default_value = (0.5, 0.5, 0.0)
        wire(cell.outputs[0], middle.inputs[0])
        edge = new("ShaderNodeMapRange")
        edge.inputs["From Min"].default_value, edge.inputs["From Max"].default_value = 0.035, 0.055
        wire(middle.outputs["Value"], edge.inputs["Value"])
        mix = new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs[6].default_value = (*craft.rgb(self.palette["dots"]), 1)
        mix.inputs[7].default_value = (*craft.rgb(self.palette["bg"]), 1)
        wire(edge.outputs[0], mix.inputs[0])
        wire(mix.outputs[2], shader.inputs["Base Color"])
        mesh.materials.append(mat)

    def rail(self):
        """The strip of film that joins the six places in a loop."""
        top, bottom = -timing.RAIL, timing.PLACES["film"][1] - timing.RAIL
        cx, cy = (timing.LEFT + timing.RIGHT) / 2, (top + bottom) / 2
        w, h, half = timing.RIGHT - timing.LEFT, top - bottom, 0.60
        outer, inner = rounded(w + 2 * half, h + 2 * half, 2.4 + half, cx, cy, 16), rounded(w - 2 * half, h - 2 * half, 2.4 - half, cx, cy, 16)
        n = len(outer)
        vertices = [(x, y, z) for ring, z in ((outer, 0), (outer, 0.03), (inner, 0.03), (inner, 0)) for x, y in ring]
        faces = [(r * n + i, r * n + (i + 1) % n, (r + 1) * n + (i + 1) % n, (r + 1) * n + i) for r in range(3) for i in range(n)]
        s = Sheets()
        s.vertices, s.faces, s.colors = vertices, faces, [craft.rgb(self.palette["ink"])] * len(faces)
        hole = self.palette["bg"]
        for side in (-1, 1):  # perforations
            y = side * 0.51
            for i in range(int((w - 6) / 0.42)):
                x = timing.LEFT + 3 + i * 0.42
                for row in (top, bottom):
                    s.cut(rounded(0.17, 0.09, 0.03, x, row + y, 2), 0.03, 0.034, hole)
            for i in range(int((h - 6) / 0.42)):
                for column in (timing.LEFT, timing.RIGHT):
                    s.cut(rounded(0.09, 0.17, 0.03, column + y, bottom + 3 + i * 0.42, 2), 0.03, 0.034, hole)
        s.object("Rail")

    def along(self, s):
        """Point of the rail at distance `s` from the front of `write`, clockwise, and the direction there."""
        top, bottom, r = -timing.RAIL, timing.PLACES["film"][1] - timing.RAIL, 2.4
        x0, x1 = timing.LEFT, timing.RIGHT
        arc = math.pi / 2 * r
        legs = [(x1 - r, (0, top), (1, 0)), (arc, (x1 - r, top - r), 90), (top - bottom - 2 * r, (x1, top - r), (0, -1)),
                (arc, (x1 - r, bottom + r), 0), (x1 - x0 - 2 * r, (x1 - r, bottom), (-1, 0)), (arc, (x0 + r, bottom + r), -90),
                (top - bottom - 2 * r, (x0, bottom + r), (0, 1)), (arc, (x0 + r, top - r), 180), (r - x0, (x0 + r, top), (1, 0))]  # fmt: skip
        total = sum(leg[0] for leg in legs)
        s %= total
        index = 0
        while s > legs[index][0]:
            s -= legs[index][0]
            index += 1
        _, origin, way = legs[index]
        if isinstance(way, tuple):
            return Vector((origin[0] + way[0] * s, origin[1] + way[1] * s, 0)), Vector((*way, 0))
        a = math.radians(way) - s / r
        return Vector((origin[0] + r * math.cos(a), origin[1] + r * math.sin(a), 0)), Vector((math.sin(a), -math.cos(a), 0))

    def leader(self):
        boat = craft.paper_boat("Leader", self.palette["coral"], self.palette["coral_dark"])
        boat.scale = (0.62,) * 3
        where = lambda t: self.along(timing.curve(timing.BOAT, t))  # noqa: E731

        def heading(t):
            way = where(t)[1]
            return (0.05 * math.sin(t * 5.1), 0.09 * math.sin(t * 3.7), math.atan2(way.y, way.x) if way.x > -0.999 else math.pi)

        turns, previous = {}, None
        for f in self.span:
            a = heading(self.second(f))
            z = a[2]
            while previous is not None and z - previous > math.pi:
                z -= 2 * math.pi
            while previous is not None and z - previous < -math.pi:
                z += 2 * math.pi
            previous = z
            turns[f] = (a[0], a[1], z)
        self.kit.easing.bake(boat, "rotation_euler", list(self.span), list(turns.values()))
        self.bake(boat, "location", lambda t: (*where(t)[0].xy, 0.16 + 0.035 * math.sin(t * 5.1 + 1)))

    def strip(self, spacing=1.16, scale=0.60):
        """Finished frames run out of the bucket, along the rail and around the corner."""
        x, y = timing.PLACES["film"]
        spout = [Vector((x + 3.0, y - 0.9, 0.62)), Vector((x + 3.0, y - 1.55, 0.42)), Vector((x + 2.75, y - timing.RAIL, 0.06))]
        lead = [0.0, 0.7, 1.7]
        front = timing.RIGHT + timing.RAIL * 0 + 0  # distance along the rail of the point under the spout
        while (self.along(front)[0] - spout[2].xy.to_3d()).length > 0.05 and front < 80:
            front += 0.02

        def where(s):
            if s < lead[2]:
                i = 0 if s < lead[1] else 1
                u = max(s - lead[i], 0) / (lead[i + 1] - lead[i])
                return spout[i].lerp(spout[i + 1], u)
            p = self.along(front + s - lead[2])[0]
            return Vector((p.x, p.y, 0.035))

        count = int(timing.curve(timing.STRIP, self.second(self.span[-1])) / spacing) + 1
        for j in range(count):
            mesh = frames.card(self.palette, (j * 7 % 120) / 119)
            at = lambda t, j=j: timing.curve(timing.STRIP, t) - j * spacing  # noqa: E731
            if at(self.second(self.span[-1])) <= 0:
                continue
            obj = frames.place_card(f"Strip {j}", mesh, scale=scale)
            self.bake(obj, "location", lambda t, at=at: where(max(at(t), 0)))
            self.bake(obj, "rotation_euler", lambda t, at=at: (0.45 * (1 - min(max(at(t) - 0.9, 0) / 0.8, 1)), 0, 0))
            self.visible(obj, lambda t, at=at: at(t) > 0)

    def cutter(self, half, parent):
        name = f"Cutter {parent.name}"
        found = bpy.data.objects.get(name)
        if found:
            return found
        obj = self.kit.stage.box((0, 0, 1.5), (2 * half, 4, 3.2), 0, name)
        obj.parent, obj.hide_render, obj.display_type = parent, True, "WIRE"
        return obj

    # --- picture

    def light(self):
        light = self.kit.light
        light.gradient_sky(self.palette["sky_low"], self.palette["sky_high"], 0.62, 0.8)
        light.sun(47, -52, 3.1, "#FFF1E0", 9)
        self.kit.render.color("Khronos PBR Neutral", "None", 0.0)
        if self.ctx.engine == "eevee":
            self.ctx.scene.eevee.use_fast_gi = True

    def camera(self):
        data = bpy.data.cameras.new("Camera")
        data.lens, data.clip_end = 50, 300
        data.shift_y = -0.008
        camera = craft.link(bpy.data.objects.new("Camera", data))
        self.ctx.scene.camera = camera
        keys = [(t, (*target, d, az, el)) for t, target, d, az, el in timing.CAMERA]
        places, turns = [], []
        for f in self.span:
            x, y, z, d, az, el = timing.curve(keys, self.second(f))
            az, el = math.radians(az), math.radians(el)
            back = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el)))
            places.append(Vector((x, y, z)) + back * d)
            turns.append(back.to_track_quat("Z", "Y"))
        camera.rotation_mode = "QUATERNION"
        self.kit.easing.bake(camera, "location", list(self.span), places)
        self.kit.easing.bake(camera, "rotation_quaternion", list(self.span), turns)
