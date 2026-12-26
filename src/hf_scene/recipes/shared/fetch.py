"""Downloads the weights of a recipe, while uv still installs torch: see job.sh. The recipe has them in `weights.py`:
`needed(list of inputs)`, the files in the order of their use, and `download(file)`."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import weights

requests = json.loads(Path(sys.argv[1]).read_text())
requests = requests if isinstance(requests, list) else [requests]
with ThreadPoolExecutor(8) as pool:
    list(pool.map(weights.download, weights.needed([request["inputs"] for request in requests])))
