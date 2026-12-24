"""In Blender: make_raw on scenes that are odd on purpose. Prints one line per case, and fails when a promise is broken.
    blender -b --python-exit-code 1 -P check_raw.py      (check.py runs it in a job)"""

import struct
import sys

import bpy

sys.path[:0] = ["/tmp/hw", "/keep/code/src/hf_blender/remote"]
import raw  # noqa: E402

PNG = "/tmp/odd.png"


def odd(toon=False, world=True, exposure=0.0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    s.collection.objects.link(s.camera)
    s.camera.location, s.camera.data.dof.use_dof = (0, 0, 12), True
    s.world = bpy.data.worlds.new("w") if world else None
    s.view_settings.exposure = exposure
    s.render.resolution_x, s.render.resolution_y = 160, 90

    def cube(name, x, material):
        bpy.ops.mesh.primitive_cube_add(location=(x, 0, 0))
        item = bpy.context.object
        item.name = name
        if material:
            item.data.materials.append(material)
        return item

    def material(name, *types):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.node_tree.nodes.clear()
        out = m.node_tree.nodes.new("ShaderNodeOutputMaterial")
        nodes = [m.node_tree.nodes.new(t) for t in types]
        return m, out, nodes

    m, out, (volume,) = material("fog", "ShaderNodeVolumePrincipled")
    m.node_tree.links.new(volume.outputs[0], out.inputs["Volume"])
    cube("fog", 0, m).scale = (9, 9, 9)
    cube("no material", -6, None)
    cube("empty slot", -4, None).data.materials.append(None)
    m, _, _ = material("nothing linked")
    cube("nothing", -2, m)
    group = bpy.data.node_groups.new("g", "ShaderNodeTree")
    group.interface.new_socket("Shader", in_out="OUTPUT", socket_type="NodeSocketShader")
    inside, end = group.nodes.new("ShaderNodeBsdfGlass"), group.nodes.new("NodeGroupOutput")
    group.links.new(inside.outputs[0], end.inputs[0])
    m, out, (g,) = material("group", "ShaderNodeGroup")
    g.node_tree = group
    m.node_tree.links.new(g.outputs[0], out.inputs["Surface"])
    cube("group", 0, m)
    m, out, (glass, ramp, add) = material("glass", "ShaderNodeBsdfGlass", "ShaderNodeValToRGB", "ShaderNodeAddShader")
    m.node_tree.links.new(ramp.outputs[0], glass.inputs["Color"])
    m.node_tree.links.new(glass.outputs[0], add.inputs[0])
    m.node_tree.links.new(add.outputs[0], out.inputs["Surface"])
    cube("glass", 2, m)
    white, out, (diffuse,) = material("white", "ShaderNodeBsdfDiffuse")
    white.node_tree.links.new(diffuse.outputs[0], out.inputs["Surface"])
    cube("in the dark", 4, white)
    if toon:
        m, out, (d, rgb, e) = material("toon", "ShaderNodeBsdfDiffuse", "ShaderNodeShaderToRGB", "ShaderNodeEmission")
        m.node_tree.links.new(d.outputs[0], rgb.inputs[0])
        m.node_tree.links.new(rgb.outputs[0], e.inputs[0])
        m.node_tree.links.new(e.outputs[0], out.inputs["Surface"])
        cube("toon", 6, m)
    s.collection.objects.link(bpy.data.objects.new("vdb", bpy.data.volumes.new("vdb")))
    s.render.use_stamp, s.render.use_stamp_note, s.render.stamp_note_text = False, True, "anchors:a=0.5,0.5,0,1"
    return s


def note():
    data, at = open(PNG, "rb").read(), 8
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at : at + 8])
        if kind == b"tEXt" and b"anchors:" in data[at + 8 : at + 8 + size]:
            return True
        at += 12 + size
    return False


def brightness():
    """Of the white cube, that no light reaches."""
    image = bpy.data.images.load(PNG, check_existing=False)
    w, h = image.size
    pixels = image.pixels[:]  # the cube spans 3 to 5, 11 m from the camera that sees 0.72 m per metre
    x, y = round(w * (0.5 + 3.6 / 11 / 0.72)), h // 2
    return round(pixels[(y * w + x) * 4], 2)


bad = []
for look in raw.LOOKS:
    for case in ({}, {"toon": True}, {"world": False}, {"exposure": 3.0}, {"exposure": -3.0}):
        s = odd(**case)
        report = raw.make_raw(s, look)
        s.render.filepath, s.render.image_settings.file_format = PNG, "PNG"
        bpy.ops.render.render(write_still=True)
        light = brightness()
        print("HFB", look, case, report["look"], report["samples"], "anchors", note(), "white cube in the dark", light, report["notes"], flush=True)
        if not note() or s.render.engine != report["engine"] or any("skipped" in n for n in report["notes"]) or light < 0.25:
            bad.append((look, case))
        if not bpy.data.objects["fog"].hide_render or s.camera.data.dof.use_dof:
            bad.append((look, case, "not stripped"))

bpy.ops.wm.open_mainfile(filepath="/blend/motion_graphics.blend", load_ui=False)
print("HFB fonts", [(f.name, f.filepath, bool(f.packed_file)) for f in bpy.data.fonts], flush=True)
print("HFB", "FAILED" if bad else "all good", bad, flush=True)
