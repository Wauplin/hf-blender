"""A flower that never stops opening: 24,000 petals placed by geometry nodes, each one born in the middle.

hf blender render examples/loops/bloom.py --frames 1-150 --fps 30 --size 1080x1080

Petal number i sits at the angle i x 137.5 degrees and at a distance that grows with i, like the seeds of a sunflower.
Growth is i -> i + SHIFT over the loop. The picture then repeats if the whole flower turns by SHIFT x 137.5 degrees,
and for a Fibonacci number that is almost a whole number of turns: 987 gives 0.2 degrees. No crossfade, no cache.
"""

import math

import bpy

from hf_blender import kit

COUNT = 24000
ARMS = 21  # divides SHIFT, so that the arms of the spiral also find themselves again
SHIFT = 987
GOLDEN = math.pi * (3 - math.sqrt(5))
REACH = math.radians(128)  # how far down the ball the petals go
POWER = 1.1  # 0.5: petals of the same size everywhere; above: they grow on their way out
FLAT = 0.5  # height of the flower against its width


class Nodes:
    """Geometry nodes written like formulas."""

    def __init__(self, name):
        self.tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
        self.tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    def add(self, kind, inputs=None, **settings):
        node = self.tree.nodes.new(kind)
        for key, value in settings.items():
            setattr(node, key, value)
        for key, value in (inputs or {}).items():
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, node.inputs[key])
            else:
                node.inputs[key].default_value = value
        return node

    def math(self, operation, a, b=0.0, c=0.0):
        return self.add("ShaderNodeMath", {0: a, 1: b, 2: c}, operation=operation).outputs[0]

    def range(self, value, low, high, start=0.0, end=1.0):
        inputs = {"Value": value, "From Min": low, "From Max": high, "To Min": start, "To Max": end}
        return self.add("ShaderNodeMapRange", inputs, interpolation_type="SMOOTHSTEP").outputs[0]


def petal():
    """A spoon: 1 long, narrow at the root, hollow, with a tip that curls back."""
    rows, columns = 12, 6
    points, faces = [], []
    for r in range(rows + 1):
        v = r / rows
        half = 0.30 * math.sin(math.pi * min(1, v * 0.93 + 0.055)) ** 0.62 * (0.42 + 0.58 * v**0.7)
        for c in range(columns + 1):
            u = 2 * c / columns - 1
            lift = 0.16 * u * u * (1 - 0.4 * v) + 0.20 * v * v - 0.02 * math.cos(3 * math.pi * u) * v
            points.append((u * half, v, lift))
    for r in range(rows):
        for c in range(columns):
            i = r * (columns + 1) + c
            faces.append((i, i + 1, i + columns + 2, i + columns + 1))
    mesh = bpy.data.meshes.new("Petal")
    mesh.from_pydata(points, [], faces)
    mesh.shade_smooth()
    layer = mesh.attributes.new("along", "FLOAT", "POINT")
    layer.data.foreach_set("value", [p[1] for p in points])
    return bpy.data.objects.new("Petal", mesh)


def petal_material():
    material = bpy.data.materials.new("Petal")
    tree = material.node_tree
    shader = tree.nodes["Principled BSDF"]
    age = tree.nodes.new("ShaderNodeAttribute")
    age.attribute_type, age.attribute_name = "INSTANCER", "age"
    along = tree.nodes.new("ShaderNodeAttribute")
    along.attribute_name = "along"

    def ramp(value, stops):
        node = tree.nodes.new("ShaderNodeValToRGB")
        node.color_ramp.interpolation = "EASE"
        while len(node.color_ramp.elements) < len(stops):
            node.color_ramp.elements.new(0.5)
        for element, (place, color) in zip(node.color_ramp.elements, stops):
            element.position, element.color = place, (*kit.rgb(color), 1)
        tree.links.new(value, node.inputs[0])
        return node.outputs[0]

    crest = [
        (0.0, "#F6FBC8"),
        (0.08, "#FFE27A"),
        (0.2, "#FF9F4F"),
        (0.33, "#FF5F6B"),
        (0.47, "#E657B4"),
        (0.62, "#7C6CFF"),
    ]
    valley = [
        (0.0, "#7FAF3A"),
        (0.08, "#C9581F"),
        (0.2, "#A81E3F"),
        (0.33, "#6E1261"),
        (0.47, "#341277"),
        (0.62, "#101A66"),
    ]
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    arm = tree.nodes.new("ShaderNodeAttribute")
    arm.attribute_type, arm.attribute_name = "INSTANCER", "arm"
    share = tree.nodes.new("ShaderNodeMath")  # crests of the arms, and the tips of all petals a little
    share.operation, share.use_clamp = "MULTIPLY_ADD", True
    share.inputs[1].default_value = 0.35
    tree.links.new(along.outputs["Fac"], share.inputs[0])
    tree.links.new(arm.outputs["Fac"], share.inputs[2])
    tree.links.new(share.outputs[0], mix.inputs["Factor"])
    tree.links.new(ramp(age.outputs["Fac"], valley), mix.inputs[6])
    tree.links.new(ramp(age.outputs["Fac"], crest), mix.inputs[7])
    tree.links.new(mix.outputs[2], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.42
    shader.inputs["Sheen Weight"].default_value = 0.25
    # light through the petals
    leaf = tree.nodes.new("ShaderNodeBsdfTranslucent")
    tree.links.new(mix.outputs[2], leaf.inputs["Color"])
    blend = tree.nodes.new("ShaderNodeMixShader")
    blend.inputs[0].default_value = 0.3
    tree.links.new(shader.outputs[0], blend.inputs[1])
    tree.links.new(leaf.outputs[0], blend.inputs[2])
    tree.links.new(blend.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
    return material


def flower(ctx, count):
    n = Nodes("Bloom")
    petal_object = petal()
    kit.material.assign(petal_object, petal_material())

    clock = n.add("ShaderNodeValue", label="Clock").outputs[0]  # 0 to 1 over the loop
    clock_path = f'nodes["{clock.node.name}"].outputs[0].default_value'
    frames = [ctx.frame_start - 1, ctx.frame_end + 2]
    kit.bake.keyframes(n.tree, clock_path, 0, frames, [(f - ctx.frame_start) / ctx.frames for f in frames])

    line = n.add("GeometryNodeMeshLine", {"Count": count + SHIFT})
    index = n.math("SUBTRACT", n.add("GeometryNodeInputIndex").outputs[0], SHIFT)  # the first ones are not born yet
    order = n.math("MULTIPLY_ADD", clock, SHIFT, index)
    share = n.math("MAXIMUM", n.math("DIVIDE", order, count), 1e-9)

    residue = (SHIFT * GOLDEN + math.pi) % math.tau - math.pi
    # nodes count in 32 bits: 24000 x 137.5 degrees would be off by a pixel, and the loop would flicker at its seam.
    # So count in blocks of 144, which are 0.0031 turns away from whole turns
    block = n.math("FLOOR", n.math("DIVIDE", index, 144.0))
    rest = n.math("SUBTRACT", index, n.math("MULTIPLY", block, 144.0))
    offset = (144 * GOLDEN + math.pi) % math.tau - math.pi
    around = n.math("ADD", n.math("MULTIPLY", block, offset), n.math("MULTIPLY", rest, GOLDEN))
    around = n.math("ADD", around, n.math("MULTIPLY", clock, residue))
    down = n.math("MULTIPLY", n.math("POWER", share, POWER), REACH)
    # room of one petal on the ball: its size follows
    pace = n.math("MULTIPLY", n.math("POWER", share, POWER - 1), REACH * POWER / count)
    room = n.math("SQRT", n.math("MULTIPLY", n.math("MULTIPLY", n.math("SINE", down), pace), math.tau))
    breath = n.math("SINE", n.math("SUBTRACT", n.math("MULTIPLY", down, 5.0), n.math("MULTIPLY", clock, math.tau)))
    arm = n.math("MULTIPLY_ADD", n.math("COSINE", n.math("MULTIPLY", index, math.tau / ARMS)), 0.5, 0.5)
    arm = n.math("MULTIPLY", arm, n.range(order, 100, 900))
    room = n.math("MULTIPLY", room, n.math("MULTIPLY_ADD", arm, 0.9, 0.55))
    size = n.math("MULTIPLY", room, n.math("MULTIPLY_ADD", breath, 0.8, 6.0))
    size = n.math("MULTIPLY", size, n.range(order, 0, 400))
    size = n.math("MULTIPLY", size, n.range(share, 1.0, 0.94))

    # stand on the ball, lean outwards: closed bud in the middle, open at the rim
    opening = n.math("MULTIPLY_ADD", breath, 0.2, n.range(share, 0.0, 0.35, 0.1, 0.7))
    place = n.add(
        "ShaderNodeCombineXYZ",
        {
            0: n.math("MULTIPLY", n.math("SINE", down), n.math("COSINE", around)),
            1: n.math("MULTIPLY", n.math("SINE", down), n.math("SINE", around)),
            2: n.math("MULTIPLY", n.math("COSINE", down), FLAT),
        },
    ).outputs[0]
    lean = n.math("SUBTRACT", math.pi / 2, n.math("ADD", down, opening))
    turn = n.add("ShaderNodeCombineXYZ", {0: lean, 1: 0.0, 2: n.math("SUBTRACT", around, math.pi / 2)}).outputs[0]
    turn = n.add("FunctionNodeEulerToRotation", {0: turn}).outputs[0]

    placed = n.add("GeometryNodeSetPosition", {"Geometry": line.outputs[0], "Position": place}).outputs[0]
    age = n.math("MULTIPLY_ADD", breath, 0.05, n.math("POWER", share, 0.8))
    for name, value in (("age", age), ("arm", arm)):
        inputs = {"Geometry": placed, "Name": name, "Value": value}
        placed = n.add("GeometryNodeStoreNamedAttribute", inputs, data_type="FLOAT", domain="POINT").outputs[0]
    born = n.math("GREATER_THAN", order, 0.0)
    ctx.scene.collection.objects.link(petal_object)
    petal_object.hide_render = petal_object.hide_viewport = True
    source = n.add("GeometryNodeObjectInfo", {"Object": petal_object, "As Instance": True})
    inputs = {"Points": placed, "Selection": born, "Instance": source.outputs["Geometry"]}
    grown = n.add("GeometryNodeInstanceOnPoints", {**inputs, "Rotation": turn, "Scale": size})
    output = n.add("NodeGroupOutput")
    n.tree.links.new(grown.outputs[0], output.inputs[0])

    obj = bpy.data.objects.new("Flower", bpy.data.meshes.new("Flower"))
    ctx.scene.collection.objects.link(obj)
    obj.modifiers.new("Bloom", "NODES").node_group = n.tree
    return obj


def build(ctx):
    flower(ctx, COUNT)
    ball = kit.stage.sphere((0, 0, 0), radius=0.985)
    kit.material.assign(ball, kit.material.plastic("#2A0F2E", roughness=0.8, name="Heart"))
    ball.scale.z = FLAT

    back = kit.stage.sphere((0, 0, 0), radius=30, name="Back")  # nothing but a colour behind
    kit.material.assign(back, kit.material.plastic("#120A1C", roughness=1.0, name="Back"))
    back.hide_render = True
    kit.light.background("#241433", 0.5)
    kit.light.area("Key", (-3.4, -1.6, 4.6), (0, 0, 0.2), 620, 1.2, 1.2, "#FFE4C4")
    kit.light.area("Rim", (3.6, 2.6, 1.8), (0, 0, 0.2), 520, 0.8, 2.4, "#FF9BC8")
    kit.light.area("Low", (1.2, -3.6, -2.6), (0, 0, 0), 160, 2.0, 2.0, "#7E8BFF")

    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    ctx.scene.collection.objects.link(camera)
    ctx.scene.camera = camera
    camera.data.lens = 125
    from mathutils import Vector

    camera.location = Vector((0, -2.6, 8.3))
    camera.rotation_euler = (Vector((0, -0.05, 0.2)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera.data.dof.use_dof = True
    camera.data.dof.focus_distance = camera.location.length - 0.5
    camera.data.dof.aperture_fstop = 1.2
    ctx.scene.render.use_motion_blur = False
    ctx.scene.view_settings.look = "AgX - Medium High Contrast"
