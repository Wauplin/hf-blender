"""Merges the per-flavor caches made by `plans.py cache_make` into runtime/warm-cache.tar.gz (not in Git: upload it to a public bucket and
give its address and sha256 to runtime/image/Dockerfile).
python3 merge_cache.py <folder with cache-<flavor>.tar and kernel_sm_80/90.cubin.zst>. Paths of NVIDIA's caches are keyed by GPU and driver, so they
live side by side; the OptiX sqlite databases are merged. Re-make it when HF Jobs change driver (a stale cache is only ignored)."""
import pathlib, shutil, sqlite3, sys, tarfile, tempfile

src = pathlib.Path(sys.argv[1]); dst = pathlib.Path(__file__).parents[1] / "warm-cache.tar.gz"
tmp = pathlib.Path(tempfile.mkdtemp()); root = tmp / "out"; home = root / "root"; home.mkdir(parents=True)
db = None
for f in sorted(src.glob("cache-*.tar")):
    x = tmp / f.stem
    with tarfile.open(f) as t: t.extractall(x, filter="data")
    shutil.rmtree(x / ".cache/blender/vk-pipeline-cache")  # one file per machine, redundant with NVIDIA's own cache
    for d in (".cache", ".nv"):
        if (x / d).exists(): shutil.copytree(x / d, home / d, dirs_exist_ok=True)
    o = x / "var/tmp/OptixCache_root/optix7cache.db"
    if db is None:
        out = root / "var/tmp/OptixCache_root/optix7cache.db"; out.parent.mkdir(parents=True); shutil.copy(o, out); db = sqlite3.connect(out); continue
    s = sqlite3.connect(o)
    db.executemany("insert into cache_data values (?,?)", s.execute("select key,value from cache_data")); db.executemany("insert into cache_info values (?,?,?,?,?)", s.execute("select * from cache_info")); db.commit()
print(db.execute("select key,driver_version from cache_info").fetchall()); db.close()
lib = root / "opt/blender/5.2/scripts/addons_core/cycles/lib"; lib.mkdir(parents=True)
for k in src.glob("kernel_sm_*.zst"): shutil.copy(k, lib)
reset = lambda i: (setattr(i, "uid", 0), setattr(i, "gid", 0), setattr(i, "uname", "root"), setattr(i, "gname", "root"), setattr(i, "mode", (i.mode | 0o644) if i.isfile() else 0o755), i)[-1]
with tarfile.open(dst, "w:gz") as t:
    for p in ("root/.cache", "root/.nv", "var/tmp/OptixCache_root", "opt/blender/5.2/scripts/addons_core/cycles/lib"): t.add(root / p, p, filter=reset)
shutil.rmtree(tmp); print(dst, dst.stat().st_size)
