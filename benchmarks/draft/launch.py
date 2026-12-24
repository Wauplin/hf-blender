"""`python3 launch.py <plan> [--dry]`: the jobs of a plan of plans.py, all at once, and their lines in raw/<plan>.jsonl.

Reuses ../hardware/launch.py and job.py; cell.py is ours. Pictures go to the bucket, under _bench/draft/.
"""

import base64
import gzip
import io
import os
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "hardware"))
import launch  # noqa: E402

sys.modules.pop("plans", None)
sys.path.insert(0, str(HERE))
import plans  # noqa: E402
from huggingface_hub import Volume  # noqa: E402

ROOT = HERE.parents[1]


def payload():
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t:
        t.add(HERE / "cell.py", "cell.py")
        t.add(HERE.parent / "hardware/job.py", "job.py")
        t.add(ROOT / "src/hf_blender/remote/raw.py", "raw.py")
        t.add(ROOT / "src/hf_blender/kit/render.py", "render.py")
    return base64.b64encode(gzip.compress(b.getvalue())).decode()


def with_pictures(create):
    def run_job(**k):
        k["volumes"].append(Volume(type="bucket", source="Wauplin/blender-projects", path="_bench/draft", mount_path="/keep"))
        return create(**k)

    return run_job


launch.HERE, launch.RAW, launch.plans, launch.payload = HERE, HERE / "raw", plans, payload
launch.LABELS = {"hf-blender": "1", "group": "draft-benchmark", "agent": os.environ.get("BENCH_AGENT", "bench")}
launch.api.run_job = with_pictures(launch.api.run_job)

if __name__ == "__main__":
    launch.main(sys.argv[1], "--dry" in sys.argv)
