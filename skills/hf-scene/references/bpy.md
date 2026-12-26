# Writing bpy for Blender 5.2

Checked in the runtime image (Blender 5.2.6 LTS, Python 3.13) on 2026-12-24. If your memory disagrees with this page, trust the page; for anything else, print and see: what `build` prints
comes back to your terminal, and a still costs about a cent.

## What older code gets wrong

| Old habit | In 5.2 |
|---|---|
| `action.fcurves` | gone (layers and slots). `action.fcurve_ensure_for_datablock(obj, "location", index=0)`, or `action.layers[0].strips[0].channelbag(obj.animation_data.action_slot).fcurves` |
| engine `BLENDER_EEVEE_NEXT` | `BLENDER_EEVEE` |
| `eevee.use_bloom`, `use_ssr`, `use_gtao`, `use_motion_blur` | gone. Bloom: `[grade] bloom` in film.toml. Reflections: `scene.eevee.use_raytracing = True` (off by default). Motion blur: `scene.render.use_motion_blur` |
| `material.use_nodes = True` first | nodes are always there: `material.node_tree.nodes["Principled BSDF"]` |
| inputs `Specular`, `Transmission`, `Clearcoat`, `Sheen`, `Emission`, `Subsurface` | `Specular IOR Level`, `Transmission Weight`, `Coat Weight`, `Sheen Weight`, `Emission Color` + `Emission Strength`, `Subsurface Weight` |
| `mesh.use_auto_smooth` | `bpy.ops.object.shade_smooth_by_angle(angle=0.5)` |
| `scene.node_tree` (compositor) | `scene.compositing_node_group`. You rarely need it: grade in film.toml |
| `ShaderNodeTexMusgrave` | gone: Noise texture |
| `ShaderNodeMix` with `data_type="RGBA"`: `inputs["A"]` | that is the float one. Colours: `inputs[6]`, `inputs[7]`, `outputs[2]` |
| sky type `NISHITA` | `MULTIPLE_SCATTERING` or `SINGLE_SCATTERING` |
| boolean solver `FAST` | `FLOAT`, `EXACT` or `MANIFOLD` |
| `group.inputs.new(...)` | `group.interface.new_socket(name, in_out="INPUT", socket_type="NodeSocketFloat")` |
| look `"Medium High Contrast"` | `"AgX - Medium High Contrast"` |
| operators with a context dictionary | `with bpy.context.temp_override(object=obj):` |
| `file_format = "FFMPEG"` | not needed: render pictures, `hf scene` makes the video |

## The kit

`build(ctx)` gets it as `ctx.kit`: `kit.stage`, `kit.light`, `kit.camera`. In a helper file: `from hf_scene.kit import easing, stage` (not `from hf_scene import`).

## Traps

- **`bpy.data` rather than `bpy.ops`**: operators depend on what is selected and get slow with many objects.
- **Stale matrices**: after `obj.location = ...`, call `bpy.context.view_layer.update()` before you read `obj.matrix_world`.
- **Colours**: node and light colours are linear. A `#RRGGBB` must be converted: `kit.rgb("#D4532F")`, or `ctx.color("accent")` in a film.
- **New keyframes are Bezier**: each key is a slow stop. For a constant move, set the points to `LINEAR`. In a loop, frame `end + 1` equals frame 1.
- **Animate node values on the node tree**: `socket.keyframe_insert("default_value", frame=f)` works; drivers and handlers that count frames do not, since frames are rendered in any order.
- **The first visible frame of a film shot is 101**: use `ctx.start`, `ctx.end`, `ctx.frame(seconds)`, never `1`. Let motion run on before and after, transitions show those frames.
- **Instances, not copies**: `bpy.data.objects.new(name, same_mesh)`; thousands: `kit.scatter.instances`.
- **Glass in EEVEE** is opaque until `material.use_raytrace_refraction = True`, and is never as good as in Cycles. **Glass in Cycles** has a black shadow without caustics:
  `kit.render.quality("standard", caustics=True)`.
- **Meshes with new points in each frame** (liquids, remesh, volume to mesh): `obj.cycles.use_deform_motion = False`, or motion blur draws spikes on some frames. Stills in EEVEE do not show it.
- **Something that travels back to its start** must be hidden for those frames, or motion blur draws the trip.
- **EEVEE does not stop sky light at walls** and does not reflect what is off screen: interiors go grey.
- **No path of your disk**: files go through `assets/` and `ctx.asset("name.png")` in a film, `--assets` elsewhere.

## The kit saves you most of this

`ctx.kit` in a film, `from hf_scene import kit` elsewhere. Pure bpy, [readable](https://github.com/Wauplin/hf-scene/tree/main/src/hf_scene/kit); each function has a docstring.

| | |
|---|---|
| `stage` | `cyclorama floor box sphere cylinder torus`, bevelled as real things are |
| `light` | `studio softbox golden_hour night_neon sun sky background gradient_sky area` |
| `material` | `plastic ceramic metal glass wood fabric concrete paper glow water`, `assign` |
| `camera.Rig` | `orbit dolly follow look_at push_in handheld focus`, `distance_for(width, height)` to frame, `bake()` last |
| `reveal` | `grow assemble drop draw dissolve` |
| `scatter` | `grid disc shell spaced copies instances` |
| `easing` | `animate(target, path, keys, ease)`, `bake(target, path, frames, values)` for your own motion |
| `text` | 3D words, letters |
| `solid` | `box slab`: walls, floors, mirrors by the numbers of a plan, sharp and flat |
| `record`, `measure`, `sunlight` | for a picture that must be right: what was given, measured again in the scene; distances, free circle, what is seen, shade; the sun of a place and an hour. [Read this](https://github.com/Wauplin/hf-scene/blob/main/docs/measure.md) |
| `render` | `quality eevee_quality color motion_blur` |

It has no liquid, condensation, plants or characters. [`examples/films/social-ad/shots`](https://github.com/Wauplin/hf-scene/tree/main/examples/films/social-ad/shots) has a can, a liquid, fruit and painted softboxes to borrow.
