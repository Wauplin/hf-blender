#!/bin/sh
# make_raw on odd scenes, in a CPU job. Sends check_raw.py and raw.py first.
cd "$(dirname "$0")" || exit 1
B=hf://buckets/Wauplin/blender-projects/_bench/draft/code
hf buckets cp check_raw.py $B/check_raw.py > /dev/null 2>&1
hf buckets cp ../../src/hf_blender/remote/raw.py $B/src/hf_blender/remote/raw.py > /dev/null 2>&1
hf jobs run --flavor cpu-upgrade --timeout 10m --label hf-blender=1 --label group=draft-benchmark --label agent=bench \
  -v hf://buckets/Wauplin/blender-projects/_bench/draft:/keep:ro -v hf://buckets/Wauplin/blender-projects/_bench/scenes/blend:/blend:ro \
  cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1 blender -b -t 8 --factory-startup --gpu-backend vulkan --python-exit-code 1 -P /keep/code/check_raw.py 2>&1 | grep -E "HFB|Error|error|line "
