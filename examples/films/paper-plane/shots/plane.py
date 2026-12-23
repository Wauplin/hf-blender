"""The hero: the folded letter, its paper, its flight and the camera that chases it. The same in every world."""

import bpy
import craft
import numpy as np
from craft import Nodes, bake, matrix3
from flight import Flight
from mathutils import Vector
from sheet import FOLDS, LENGTH, TAIL, Sheet, folding

HANDLE = 28


class Hero:
    """`Hero(ctx)` builds the plane and the camera of the shot. `flight` tells the world where they go."""

    def __init__(self, ctx, fstop=None, blades=0):
        self.ctx = ctx
        self.flight = flight = Flight(ctx.params["world"], ctx.fps, ctx.start)
        self.frames = range(ctx.start - HANDLE, ctx.end + HANDLE + 1)
        self.sheet = Sheet()
        self.object = self._mesh()
        self.object.data.materials.append(paper(ctx.color("coral"), ctx.color("navy")))
        self.object.rotation_mode = "QUATERNION"
        bake(self.object, "location", self.frames, [tuple(flight.position(f)) for f in self.frames])
        bake(self.object, "rotation_quaternion", self.frames, _quaternions(flight.rotation(f) for f in self.frames))
        self.collection = bpy.data.collections.new("Hero")
        self.collection.objects.link(self.object)
        self.camera = self._camera(fstop, blades)
        ctx.anchor("plane", self.object, 0.7)

    def _mesh(self):
        sheet, flight = self.sheet, self.flight

        def state(frame):
            flex, twist = flight.shape(frame)
            return sheet.positions(**folding(flight.beat(frame)), flex=flex, twist=twist)

        data = bpy.data.meshes.new("Paper plane")
        data.from_pydata(state(self.ctx.start).tolist(), [], sheet.faces)
        layer = data.uv_layers.new(name="UVMap")
        corners = np.concatenate([sheet.points[f] for f in sheet.faces]) * (1, 1 / LENGTH) + (0.5, 0)
        layer.uv.foreach_set("vector", corners.astype(np.float32).ravel())
        data.shade_smooth()
        obj = craft.link("Paper plane", data)
        # creases stay sharp, the wings bend smoothly
        kind, owners = [], {}
        for face, (_, _, moved) in zip(sheet.faces, sheet.pieces):
            p = sheet.positions((1, 1, 1, 1), 0, 0)[face].mean(0)
            edge = 0.022 + (LENGTH - TAIL - p[1]) * (0.125 - 0.022) / LENGTH
            kind.append((moved, p[0] > 0, abs(p[0]) > edge))
            for a, b in zip(face, face[1:] + face[:1]):
                owners.setdefault((min(a, b), max(a, b)), []).append(len(kind) - 1)
        for edge in data.edges:
            both = owners.get(tuple(sorted(edge.vertices)), [])
            edge.use_edge_sharp = len({kind[i] for i in both}) > 1
        # one shape per frame: folds, flex and flutter are exact, and motion blur sees them
        obj.shape_key_add(name="Basis", from_mix=False)
        for frame in self.frames:
            key = obj.shape_key_add(name=f"f{frame}", from_mix=False)
            key.data.foreach_set("co", state(frame).astype(np.float32).ravel())
        keys = data.shape_keys
        keys.animation_data_create().action = bpy.data.actions.new("Folds")
        for frame in self.frames:
            curve = keys.animation_data.action.fcurve_ensure_for_datablock(keys, f'key_blocks["f{frame}"].value')
            curve.keyframe_points.add(3)
            curve.keyframe_points.foreach_set("co", [frame - 1, 0, frame, 1, frame + 1, 0])
            curve.keyframe_points.foreach_set("interpolation", [1, 1, 1])
            curve.update()
        return obj

    def _camera(self, fstop, blades):
        data = bpy.data.cameras.new("Chase")
        data.clip_start, data.clip_end = 0.02, 5000
        obj = craft.link("Chase", data)
        obj.rotation_mode = "QUATERNION"
        poses = [self.flight.camera(f) for f in self.frames]
        bake(obj, "location", self.frames, [tuple(p[0]) for p in poses])
        bake(obj, "rotation_quaternion", self.frames, _quaternions(p[1] for p in poses))
        bake(data, "lens", self.frames, [(p[2],) for p in poses])
        if fstop:
            data.dof.use_dof, data.dof.aperture_fstop, data.dof.aperture_blades = True, fstop, blades
            gaps = [((p[0] - self.flight.position(f)) @ p[1][:, 2],) for f, p in zip(self.frames, poses)]
            bake(data, "dof.focus_distance", self.frames, gaps)
        bpy.context.scene.camera = obj
        return obj

    def light(self, name, offset, power, color="#FFFFFF", size=1.5, only=True):
        """A soft light that travels with the plane. `offset` is seen from the camera: right, up, towards the camera."""
        obj = craft.light("AREA", name, (0, 0, 0), power, color, size=size)
        obj.rotation_mode = "QUATERNION"
        turn = Vector([-x for x in offset]).to_track_quat("-Z", "Y").to_matrix()
        places, turns = [], []
        for f in self.frames:
            m = self.flight.camera(f)[1]
            places.append(tuple(self.flight.position(f) + m @ np.array(offset)))
            turns.append(m @ np.array(turn))
        bake(obj, "location", self.frames, places)
        bake(obj, "rotation_quaternion", self.frames, _quaternions(turns))
        obj.visible_camera = obj.visible_glossy = obj.visible_transmission = False
        if only:
            obj.light_linking.receiver_collection = self.collection
        return obj


def _quaternions(matrices):
    out = []
    for m in matrices:
        q = matrix3(m).to_quaternion()
        out.append(-q if out and q.dot(out[-1]) < 0 else q)
    return out


def _segment(u, v, a, b):
    """Distance of the points to a segment."""
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    t = np.clip(((u - ax) * dx + (v - ay) * dy) / (dx * dx + dy * dy), 0, 1)
    return np.hypot(u - ax - t * dx, v - ay - t * dy)


def _picture(name, coral, navy):
    """The print: airmail border, a small stamp, creases. Two pictures: colour, and height for the bump."""
    from sheet import WING, _reflection

    height, width = 2048, 1448
    v, u = np.mgrid[0:height, 0:width].astype(np.float32)
    u, v = (u + 0.5) / width - 0.5, (v + 0.5) / height * LENGTH
    paper_ = np.array([0.93, 0.905, 0.85])
    fibre = craft.fbm(u * 420, v * 60, octaves=3, seed=3) * 0.5 + craft.fbm(u * 50, v * 420, octaves=3, seed=5) * 0.5
    cloud = craft.fbm(u * 9, v * 9, octaves=4, seed=8)
    tone = 1 + 0.07 * (fibre - 0.5) + 0.05 * (cloud - 0.5)
    image = paper_[None, None] * tone[..., None]
    inset = np.minimum(np.minimum(u + 0.5, 0.5 - u), np.minimum(v, LENGTH - v))
    band = (inset > 0.012) & (inset < 0.046)
    stripe = ((u + v) * 9.0) % 1.0
    dry = 0.9 + 0.1 * (craft.noise(u * 300, v * 300, seed=2) > 0.12)
    encode = lambda c: np.array([12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055 for x in c])  # noqa: E731
    for lo, color in ((0.0, encode(coral)), (0.5, encode(navy))):
        where = band & (stripe > lo) & (stripe < lo + 0.27)
        image[where] = (image * 0 + color)[where] * dry[where][:, None] + image[where] * (1 - dry[where][:, None])
    # stamp: a sun over two hills, with a perforated edge; it ends up on the right wing like the badge of an aircraft
    su, sv = u - 0.31, v - 0.185
    hole = np.hypot((su + 0.5 * 0.018) % 0.018 - 0.009, (sv + 0.009) % 0.018 - 0.009)
    inside = (np.abs(su) < 0.066) & (np.abs(sv) < 0.08)
    edge = (np.abs(su) > 0.0605) | (np.abs(sv) > 0.0745)
    stamp = inside & ~(edge & (hole < 0.005))
    image[stamp] = (0.97, 0.95, 0.9)
    field = (np.abs(su) < 0.054) & (np.abs(sv) < 0.068)
    image[field] = encode(coral)
    image[field & (np.hypot(su - 0.012, sv - 0.02) < 0.021)] = (0.98, 0.9, 0.72)
    image[field & (sv < -0.012 + 0.018 * np.sin(su * 60))] = encode(navy)
    image[field & (sv < -0.036 + 0.014 * np.sin(su * 45 + 2))] = encode(navy) * 0.6
    mark = np.hypot(su + 0.075, sv - 0.055)
    ink = (np.abs(mark - 0.055) < 0.0016) | (np.abs(mark - 0.043) < 0.001)
    for k in range(5):
        ink |= (np.abs(sv - 0.024 - 0.0145 * k - 0.003 * np.sin(su * 110)) < 0.0012) & (su > -0.02) & (su < 0.1)
    image[ink] = image[ink] * 0.35 + encode(navy) * 0.65 * 0.6
    # creases, drawn where the sheet was folded
    lines = [((0, 0), (0, LENGTH))]
    for x in (1, -1):
        lines.append(((x * 0.022, LENGTH), (x * 0.125, 0.0)))
    for _, (a, b), _side, _ in FOLDS:
        lines.append((a, b))
    height_map = 0.5 + 0.10 * (fibre - 0.5)
    for a, b in lines:
        a, b = np.array(a, float), np.array(b, float)
        d = _segment(u, v, a, a + (b - a) * 3)
        wear = np.exp(-((d / 0.0016) ** 2))
        soft = np.exp(-((d / 0.007) ** 2))
        image *= (1 - 0.13 * wear - 0.05 * soft)[..., None]
        height_map -= 0.3 * wear
    images = []
    for suffix, values in (("colour", image), ("height", np.repeat(height_map[..., None], 3, 2))):
        picture = bpy.data.images.new(f"{name} {suffix}", width, height, alpha=False, float_buffer=False)
        if suffix == "height":
            picture.colorspace_settings.name = "Non-Color"
        flat = np.concatenate([np.clip(values, 0, 1), np.ones((height, width, 1))], 2).astype(np.float32)
        picture.pixels.foreach_set(flat.ravel())
        picture.pack()
        images.append(picture)
    return images


def paper(coral, navy):
    """Thin paper: light goes through, and shows where it is folded double."""
    material, tree, shader = craft.principled("Paper", "#F0EADC", roughness=0.62, specular_ior_level=0.32)
    n = Nodes(tree)
    colour, height = _picture("Letter", coral, navy)
    textures = []
    for picture in (colour, height):
        node = n.new("ShaderNodeTexImage", interpolation="Cubic", extension="EXTEND")
        node.image = picture
        textures.append(node.outputs["Color"])
    n.put(shader.inputs["Base Color"], textures[0])
    bump = n.bump(textures[1], 0.35, 0.004)
    n.put(shader.inputs["Normal"], bump)
    through = n.new("ShaderNodeBsdfTranslucent")
    n.put(through.inputs["Color"], n.mix(0.35, textures[0], "#FFE2B8", "MULTIPLY"))
    n.put(through.inputs["Normal"], bump)
    output = next(x for x in tree.nodes if x.type == "OUTPUT_MATERIAL")
    tree.links.new(n.mix_shader(0.34, shader.outputs[0], through.outputs[0]), output.inputs["Surface"])
    return material
