"""Encoders on rendered clips: time, size, quality (VMAF when ffmpeg has it, PSNR, SSIM) and banding. Runs in a GPU job of the runtime image.

python3 codecs.py <clip folder of 16-bit PNG 3840x2160> <name> <first frame> <count> <WxH> <out.json>
"""

import json
import os
import re
import subprocess
import sys
import time

folder, name, first, count, size, out = sys.argv[1:7]
W, H = map(int, size.split("x"))
SRC = "/dev/shm/src.nut"  # raw frames in memory: only filters and the encoder are timed
FPS = "24"


def ff(args, **kw):
    return subprocess.run(["ffmpeg", "-hide_banner", "-y", *args], capture_output=True, text=True, **kw)


r = ff(["-framerate", FPS, "-start_number", first, "-i", f"{folder}/%04d.png", "-frames:v", count, "-vf", f"scale={W}:{H}:flags=lanczos", "-pix_fmt", "gbrp16le", "-c:v", "rawvideo", SRC])
if r.returncode:
    print("OPT", r.stderr[-500:])
    sys.exit(1)
has_vmaf = "libvmaf" in ff(["-filters"]).stdout
COLOR = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
TO709 = "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int"


def case(label, codec, pix="yuv420p", vf=""):
    path = f"/tmp/{label}.mp4"
    chain = f"{vf + ',' if vf else ''}{TO709},format={pix}"
    r = ff(["-i", SRC, "-vf", chain, *codec, *COLOR, path])
    t = time.perf_counter()
    ff(["-stream_loop", "3", "-i", SRC, "-vf", chain, *codec, *COLOR, "/tmp/timing.mp4"])
    took = (time.perf_counter() - t) / 4
    if r.returncode:
        print("OPT " + json.dumps({"case": label, "clip": name, "error": r.stderr[-300:]}), flush=True)
        return None
    row = {"clip": name, "size": size, "case": label, "encode_fps": round(int(count) / took, 1), "mbps": round(os.path.getsize(path) * 8 / (int(count) / int(FPS)) / 1e6, 2)}
    ref = f"[1:v]{TO709},format=yuv420p10le,setpts=N/24/TB[r];[0:v]format=yuv420p10le,setpts=N/24/TB[d];"
    for metric in ("psnr", "ssim"):
        log = ff(["-i", path, "-i", SRC, "-filter_complex", ref + f"[d][r]{metric}", "-f", "null", "-"]).stderr
        m = re.search(r"average:([\d.]+)" if metric == "psnr" else r"All:([\d.]+)", log)
        row[metric] = float(m[1]) if m else None
    if has_vmaf:
        log = ff(["-i", path, "-i", SRC, "-filter_complex", ref + "[d][r]libvmaf=n_threads=16", "-f", "null", "-"]).stderr
        m = re.search(r"VMAF score: ([\d.]+)", log)
        row["vmaf"] = float(m[1]) if m else None
    print("OPT " + json.dumps(row), flush=True)
    return row


def frame(label):
    os.makedirs(f"{os.path.dirname(out)}/codec_frames", exist_ok=True)
    ff(["-i", f"/tmp/{label}.mp4", "-frames:v", "1", "-vf", "select=eq(n\\,8),scale=in_color_matrix=bt709", "-pix_fmt", "rgb48be", f"{os.path.dirname(out)}/codec_frames/{name}_{H}_{label}.png"])


rows = []
x = lambda codec, preset, crf, *more: ["-c:v", codec, "-preset", str(preset), "-crf", str(crf), *more]  # noqa: E731
for preset in ("veryfast", "medium", "slow", "veryslow"):
    rows.append(case(f"x264_{preset}_18", x("libx264", preset, 18)))
for crf in (14, 16, 20, 23, 26):
    rows.append(case(f"x264_slow_{crf}", x("libx264", "slow", crf)))
rows.append(case("x264_slow_18_aq3", x("libx264", "slow", 18, "-x264-params", "aq-mode=3:deblock=-1,-1")))
rows.append(case("x264_slow_18_grain", x("libx264", "slow", 18), vf="noise=alls=2:allf=t"))
rows.append(case("x264_slow_18_dither", x("libx264", "slow", 18), vf="scale=sws_dither=ed"))
for preset, crf in (("medium", 20), ("medium", 24), ("slow", 20)):
    rows.append(case(f"x265_{preset}_{crf}_10bit", x("libx265", preset, crf, "-tag:v", "hvc1", "-x265-params", "log-level=error"), "yuv420p10le"))
for preset, crf in ((4, 28), (6, 24), (6, 32), (8, 28), (10, 28)):
    rows.append(case(f"svtav1_{preset}_{crf}_10bit", x("libsvtav1", preset, crf), "yuv420p10le"))
rows.append(case("svtav1_6_28_8bit", x("libsvtav1", 6, 28)))
nv = lambda codec, preset, cq: ["-c:v", codec, "-preset", preset, "-tune", "hq", "-rc", "vbr", "-cq", str(cq), "-b:v", "0", "-spatial-aq", "1"]  # noqa: E731
for codec, cq in (("h264_nvenc", 19), ("h264_nvenc", 24), ("hevc_nvenc", 22), ("av1_nvenc", 26)):
    for preset in ("p4", "p7"):
        rows.append(case(f"{codec}_{preset}_{cq}", nv(codec, preset, cq), "yuv420p" if codec == "h264_nvenc" else "p010le"))
os.makedirs(os.path.dirname(out), exist_ok=True)
json.dump([r for r in rows if r], open(out, "w"), indent=1)
for label in ("x264_slow_18", "x264_slow_23", "x264_slow_18_aq3", "x264_slow_18_grain", "x264_slow_18_dither", "x265_medium_20_10bit", "svtav1_6_24_10bit", "h264_nvenc_p7_19"):
    frame(label)
