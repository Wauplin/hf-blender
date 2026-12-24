"""The experiments. python benchmarks/optimize/plans.py refs|samples|denoise|paths|eevee|pixels|... [scene,scene]"""

import sys

import fleet

SCENES = ["product", "isometric_room", "interior", "volumetrics", "forest_or_city", "glass_caustics"]
SLOW = {"interior", "volumetrics", "forest_or_city"}
F = [49, 60]  # 12 consecutive frames


def cy(name, samples, thr=0.0, _pct=100, _frames=None, _step=1, _keep=True, _pre=None, **sets):
    v = {"name": name, "engine": "cycles", "pct": _pct, "step": _step, "keep": _keep,
         "set": {"cycles.samples": samples, "cycles.use_adaptive_sampling": thr > 0, "cycles.adaptive_threshold": thr or 0.01, **{k.replace("__", "."): x for k, x in sets.items()}}}  # fmt: skip
    if _frames:
        v["frames"] = _frames
    if _pre:
        v["pre"] = _pre
    return v


def ee(name, samples=64, _pct=100, _frames=None, _step=1, _pre=None, **sets):
    v = {"name": name, "engine": "eevee", "pct": _pct, "step": _step, "set": {"eevee.taa_render_samples": samples, **{k.replace("__", "."): x for k, x in sets.items()}}}
    if _frames:
        v["frames"] = _frames
    if _pre:
        v["pre"] = _pre
    return v


def refs(scene):
    """4096 samples, no adaptive sampling, OIDN on top. `floor` is the same with other seeds: what the metrics say of two perfect renders."""
    parts = [(49, 52), (53, 56), (57, 60)] if scene in SLOW else [(49, 60)]
    yield from ([cy("ref", 4096, _frames=list(p))] for p in parts)
    yield [cy("floor", 4096, _frames=[49, 51], cycles__seed=5000)]


def samples(scene):
    yield [cy(f"n{n}", n) for n in (8, 16, 32, 64, 128)] + [cy("a1024_t0.2", 1024, 0.2), cy("a1024_t0.1", 1024, 0.1), cy("a1024_t0.05", 1024, 0.05)]
    yield [cy("n256", 256), cy("a1024_t0.02", 1024, 0.02), cy("a128_t0.05", 128, 0.05)]
    yield [cy("n512", 512), cy("a1024_t0.01", 1024, 0.01)]


def denoise(scene):
    out = []
    for n in (32, 128):
        out += [
            cy(f"n{n}_raw", n, cycles__use_denoising=False),
            cy(f"n{n}_optix", n, cycles__denoiser="OPTIX"),
            cy(f"n{n}_fixedseed", n, cycles__use_animated_seed=False),
            cy(f"n{n}_preNONE", n, cycles__denoising_prefilter="NONE"),
            cy(f"n{n}_preFAST", n, cycles__denoising_prefilter="FAST"),
            cy(f"n{n}_qBALANCED", n, cycles__denoising_quality="BALANCED"),
            cy(f"n{n}_qFAST", n, cycles__denoising_quality="FAST"),
            cy(f"n{n}_RGB", n, cycles__denoising_input_passes="RGB"),
            cy(f"n{n}_ALBEDO", n, cycles__denoising_input_passes="RGB_ALBEDO"),
        ]
    out.append(cy("n32_oidncpu", 32, _frames=[49, 52], cycles__denoising_use_gpu=False))
    yield out[:9] + out[-1:]
    yield out[9:-1]


def paths(scene):
    """Everything at 128 fixed samples, so only the paths change. Compare with n128."""
    n = 128
    yield [
        cy("p_b2", n, cycles__max_bounces=2, cycles__diffuse_bounces=2, cycles__glossy_bounces=2, cycles__transmission_bounces=2),
        cy("p_b4", n, cycles__max_bounces=4),
        cy("p_b6", n, cycles__max_bounces=6),
        cy("p_diff1", n, cycles__diffuse_bounces=1),
        cy("p_diff2", n, cycles__diffuse_bounces=2),
        cy("p_fastgi1", n, cycles__use_fast_gi=True, cycles__ao_bounces_render=1),
        cy("p_fastgi2", n, cycles__use_fast_gi=True, cycles__ao_bounces_render=2),
        cy("p_transp2", n, cycles__transparent_max_bounces=2),
    ]
    yield [
        cy("p_clamp0", n, cycles__sample_clamp_indirect=0.0),
        cy("p_clamp3", n, cycles__sample_clamp_indirect=3.0),
        cy("p_clamp1", n, cycles__sample_clamp_indirect=1.0),
        cy("p_notree", n, cycles__use_light_tree=False),
        cy("p_caustics", n, cycles__caustics_reflective=True, cycles__caustics_refractive=True),
        cy("p_nocaustics", n, cycles__caustics_reflective=False, cycles__caustics_refractive=False),
        cy("p_blur1", n, cycles__blur_glossy=1.0),
        cy("p_lightthr", n, cycles__light_sampling_threshold=0.05),
        cy("p_guiding", n, cycles__use_guiding=True),
    ]
    yield [
        cy("p_sobol", n, cycles__sampling_pattern="TABULATED_SOBOL"),
        cy("p_blue", n, cycles__sampling_pattern="BLUE_NOISE"),
        cy("p_scramble", n, cycles__sampling_pattern="TABULATED_SOBOL", cycles__auto_scrambling_distance=True),
        cy("p_blue16", 16, cycles__sampling_pattern="BLUE_NOISE"),
        cy("p_sobol16", 16, cycles__sampling_pattern="TABULATED_SOBOL"),
        cy("p_nopersist", n, _frames=[49, 52], render__use_persistent_data=False),
        cy("p_tile512", n, _frames=[49, 52], cycles__tile_size=512),
        cy("p_notile", n, _frames=[49, 52], cycles__use_auto_tile=False),
        cy("p_static", n, _frames=[49, 52], cycles__debug_bvh_type="STATIC_BVH"),
        cy("p_splits", n, _frames=[49, 52], cycles__debug_use_spatial_splits=True),
        cy("p_compact", n, _frames=[49, 52], cycles__debug_use_compact_bvh=True),
        cy("p_mblur", n, _frames=[49, 52], render__use_motion_blur=True),
        cy("p_cull", n, _frames=[49, 52], render__use_simplify=True, cycles__use_camera_cull=True, _pre="for o in bpy.data.objects: o.cycles.use_camera_cull = True"),
    ]
    if scene == "volumetrics":
        yield [cy("v_biased", n, cycles__volume_biased=True)] + [cy(f"v_biased_step{k}", n, cycles__volume_biased=True, cycles__volume_step_rate=float(k)) for k in (2, 5, 10)] + [cy("v_vb0", n, cycles__volume_bounces=0), cy("v_step4", n, cycles__volume_step_rate=4.0)]


REFR = "for m in bpy.data.materials: m.use_raytrace_refraction = True"


RT = "eevee__ray_tracing_options__"
ALL_ROUGH = {RT + "trace_max_roughness": 1.0}
# Light probe volume around the scene's meshes, baked once: EEVEE then knows that walls block the sky.
PROBE = """
import mathutils
bpy.ops.object.lightprobe_add(type="VOLUME", location=(0, 12, 4.2))
o = bpy.context.object
o.scale = (5.3, 13.0, 4.5)
o.data.resolution_x, o.data.resolution_y, o.data.resolution_z = 16, 32, 12
o.data.bake_samples = 2048
o.data.surfel_density = 12
bpy.context.view_layer.update()
bpy.ops.object.lightprobe_cache_bake(subset="ALL")
"""


def eevee(scene):
    yield [
        *[ee(f"e{n}", n) for n in (8, 16, 32, 64, 128, 256)],
        ee("e64_nort", eevee__use_raytracing=False),
        ee("e64_rtfull", **{RT + "resolution_scale": "1"}),
        ee("e64_rough", **ALL_ROUGH),
        ee("e64_probe", eevee__ray_tracing_method="PROBE"),
        ee("e64_shadow4", eevee__shadow_ray_count=4, eevee__shadow_step_count=16),
        ee("e64_noshadow", eevee__use_shadows=False),
        ee("e64_nogi", eevee__use_fast_gi=False),
        ee("e64_giHQ", eevee__fast_gi_quality=0.75, eevee__fast_gi_ray_count=4, eevee__fast_gi_step_count=16, eevee__fast_gi_resolution="1"),
    ]
    yield [
        ee("e128_HQ", 128, **ALL_ROUGH, **{RT + "resolution_scale": "1", RT + "screen_trace_quality": 0.75}, eevee__shadow_ray_count=3),
        ee("e64_mblur", render__use_motion_blur=True, eevee__motion_blur_steps=4),
        ee("e64_refraction", _pre=REFR),
        ee("e64_refraction_rough", _pre=REFR, **ALL_ROUGH),
        ee("e128_refraction_HQ", 128, _pre=REFR, **ALL_ROUGH, **{RT + "resolution_scale": "1", RT + "screen_trace_quality": 0.75}, eevee__shadow_ray_count=3),
    ]
    if scene == "volumetrics":
        yield [ee("ev_fast", eevee__volumetric_tile_size="16", eevee__volumetric_samples=64, eevee__use_volumetric_shadows=False), ee("ev_noshadow", eevee__use_volumetric_shadows=False), ee("ev_tile2", eevee__volumetric_tile_size="2", eevee__volumetric_samples=256)]
    if scene == "interior":
        probed = [ee("ei_probes", _pre=PROBE), ee("ei_probes_rough", **ALL_ROUGH), ee("ei_probes_HQ", 128, **ALL_ROUGH, **{RT + "resolution_scale": "1", RT + "screen_trace_quality": 0.75}, eevee__shadow_ray_count=3)]
        for v in probed:
            v["bare"] = True
        yield probed


def pixels(scene):
    yield [cy(f"r{p}_n{n}", n, _pct=p) for p in (67, 50) for n in (64, 128, 256)] + [cy("r67_a", 1024, 0.02, _pct=67), cy("r50_a", 1024, 0.02, _pct=50), cy("r67_a05", 1024, 0.05, _pct=67), cy("r50_a01", 1024, 0.01, _pct=50)]


def more(scene):
    """Second round: thresholds that stop only finished pixels, few bounces for indirect noise, glass."""
    yield [cy("a128_t0.01", 128, 0.01), cy("a128_t0.02", 128, 0.02), cy("a256_t0.01", 256, 0.01), cy("a256_t0.005", 256, 0.005), cy("a128_t0.01_min32", 128, 0.01, cycles__adaptive_min_samples=32)]
    if scene == "glass_caustics":
        yield [cy("g_blur0.5", 128, cycles__blur_glossy=0.5), cy("g_blur1_clamp10", 128, cycles__blur_glossy=1.0, cycles__sample_clamp_indirect=10.0), cy("g_blur1_n512", 512, cycles__blur_glossy=1.0),
               cy("g_clamp10", 128, cycles__sample_clamp_indirect=10.0), cy("g_blur1_n256_nodenoise", 256, cycles__blur_glossy=1.0, cycles__use_denoising=False), cy("g_transp8", 128, cycles__transparent_max_bounces=8),
               cy("g_b12", 128, cycles__max_bounces=12, cycles__transmission_bounces=12)]  # fmt: skip


LOCK = "cam = scene.camera; scene.frame_set(54); m = cam.matrix_world.copy(); cam.animation_data_clear(); cam.data.animation_data_clear(); cam.constraints.clear(); cam.parent = None; cam.matrix_world = m"


def locked(scene):
    """The camera stands still: any change in the walls is noise."""
    vs = [cy("ref", 2048), cy("n32", 32), cy("n32_fixedseed", 32, cycles__use_animated_seed=False), cy("n128", 128), cy("n128_fixedseed", 128, cycles__use_animated_seed=False), cy("a128_t0.05", 128, 0.05), ee("e64")]
    vs[0]["pre"] = LOCK
    yield vs


SPHERE = """
o = None
bpy.ops.object.lightprobe_add(type="SPHERE", location={loc})
o = bpy.context.object
o.data.influence_distance = {r}
o.data.clip_start = {near}
scene.eevee.gi_cubemap_resolution = "1024"
"""


def reflections(scene):
    """EEVEE with a reflection probe: metal and glass see what is off screen."""
    at = {"product": ((0, -1.2, 1.2), 12.0, 0.05), "glass_caustics": ((0, -2.0, 1.5), 12.0, 0.05), "isometric_room": ((0, 0, 1.5), 8.0, 0.05)}[scene]
    pre = SPHERE.format(loc=at[0], r=at[1], near=at[2])
    yield [ee("es_sphere", _pre=pre, **ALL_ROUGH), ee("es_sphere_HQ", 128, **ALL_ROUGH, **{RT + "resolution_scale": "1", RT + "screen_trace_quality": 0.75}, eevee__shadow_ray_count=3)]


KIT = """
import importlib.util, os
spec = importlib.util.spec_from_file_location("kit_render", os.path.join(os.path.dirname(C.__file__), "..", "kit", "render.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
"""


def presets(scene):
    """The presets of hf_blender.kit.render, exactly as films use them."""
    glass = ", caustics=True" if scene == "glass_caustics" else ""
    yield [cy(f"kit_{q}", 1, _pre=KIT + f'kit.quality("{q}"{glass})') for q in ("draft", "social", "standard", "high")] + [
        ee(f"kit_eevee_{q}", _pre=KIT + f'kit.eevee_quality("{q}")') for q in ("draft", "social", "standard", "high")]  # fmt: skip


def before(scene):
    """The presets of 2026-12-23, before this study."""
    old = {"draft": (32, 0.1, 4, 2, 4, 4.0), "social": (96, 0.03, 6, 4, 8, 8.0), "standard": (192, 0.015, 8, 4, 10, 10.0), "high": (768, 0.006, 12, 8, 16, 0.0)}
    yield [cy(f"old_{q}", n, t, cycles__max_bounces=b, cycles__diffuse_bounces=min(b, 4), cycles__glossy_bounces=g, cycles__transmission_bounces=tr, cycles__transparent_max_bounces=8, cycles__sample_clamp_indirect=c,
              cycles__blur_glossy=1.0, cycles__caustics_reflective=q == "high", cycles__caustics_refractive=q == "high") for q, (n, t, b, g, tr, c) in old.items()]  # fmt: skip


def fast(scene):
    """Fast motion (motion_graphics): what interpolation and motion blur do to it."""
    mb = {"render__use_motion_blur": True}
    yield [cy("ref", 256), cy("refmb", 1024, **mb), cy("n16", 16), cy("n64", 64), cy("mb16", 16, **mb), cy("mb64", 64, **mb), cy("mb64_raw", 64, cycles__use_denoising=False, **mb), ee("e64"), ee("e16", 16)] + [
        ee(f"emb{k}", 64, eevee__motion_blur_steps=k, **mb) for k in (1, 4, 8)]  # fmt: skip


def uhd(scene):
    """3840x2160 against 1920x1080 enlarged, and 16-bit clips as sources for the codec tests."""
    yield [cy("ref", 1024, _frames=[49, 52])]
    yield [cy("n16", 16, _frames=[49, 52]), cy("n32", 32, _frames=[49, 52]), cy("hd_n64", 64, _pct=50, _frames=[49, 52]), cy("hd_n128", 128, _pct=50, _frames=[49, 52]), cy("hd_n256", 256, _pct=50, _frames=[49, 52]), cy("n64", 64, _frames=[49, 52])]
    yield [cy("clip16", 64, _frames=[25, 48], render__image_settings__color_depth="16")]
    yield [cy("clip16", 64, _frames=[49, 72], render__image_settings__color_depth="16")]


HEIGHTS = {1080: [1920, 1080], 720: [1280, 720], 480: [854, 480]}


def heights():
    """The light of our presets with other sample counts, at 480p, 720p and 1080p: compared by sizes.py. BENCH_AGENT=lowres: its own folder."""
    code, jobs = fleet.push_code(), {}

    def kit(name, n, noise=0.0, **options):
        return cy(name, 1, _pre=KIT + f'kit.quality("standard"); scene.cycles.samples = {n}; scene.cycles.use_adaptive_sampling = {noise > 0}; scene.cycles.adaptive_threshold = {noise or 0.01}', **options)

    for scene in ("product", "isometric_room", "interior", "volumetrics", "forest_or_city"):
        for height, res in HEIGHTS.items():
            counts = (64, 128, 256) if height == 1080 else (32, 64, 128, 256, 512)
            plan = {"scene": scene, "res": res, "frames": F, "variants": [kit(f"s{height}_n{n}", n) for n in counts]}
            jobs[f"heights-{scene}-{height}"] = plan
            if height < 1080:  # the reference at 1080p is the one of `refs`
                ref = kit(f"s{height}_ref", 2048)
                ref["pre"] += "; scene.cycles.use_animated_seed = True"
                jobs[f"heights-{scene}-{height}-ref"] = {**plan, "variants": [ref]}
    for scene in ("motion_graphics", "isometric_room", "product"):
        for height, res in HEIGHTS.items():
            variants = [ee(f"s{height}_e{n}", _pre=KIT + f"kit.eevee({n})") for n in (16, 32, 64, 128, 512)]
            jobs[f"heights-{scene}-{height}-eevee"] = {"scene": scene, "res": res, "frames": F, "variants": variants}
    fleet.wait({name: fleet.sweep(code, name, plan, timeout="40m") for name, plan in jobs.items()})


def main():
    if sys.argv[1] == "heights":
        return heights()
    group = globals()[sys.argv[1]]
    scenes = sys.argv[2].split(",") if len(sys.argv) > 2 else SCENES
    code = fleet.push_code()
    jobs = {}
    flavor = sys.argv[3] if len(sys.argv) > 3 else "rtx-pro-6000"
    for s in scenes:
        for k, variants in enumerate(group(s)):
            name = f"{sys.argv[1]}-{s}-{k}"
            plan = {"scene": s, "frames": F, "variants": variants}
            if flavor != "rtx-pro-6000":
                name += "-" + flavor
                plan.update(out=f"/b/frames/{s}_{flavor}", tag=f"{s}_{flavor}", frames=[49, 53])
            if sys.argv[1] == "locked":
                plan.update(out=f"/b/frames/{s}_lock", tag=f"{s}_lock")
            if sys.argv[1] == "uhd":
                plan.update(out=f"/b/frames/{s}_4k", tag=f"{s}_4k", res=[3840, 2160])
            jobs[name] = fleet.sweep(code, name, plan, flavor, timeout="35m")
    fleet.wait(jobs)


if __name__ == "__main__":
    main()
