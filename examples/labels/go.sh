#!/bin/bash
# go.sh "name real synth seed" ... : all at the same time on one GPU
set -e
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; nproc
mkdir -p /d/synth /d/tless/test /w; cd /k/data/synth; ls | xargs -P 64 -n 8 cp -t /d/synth; cp /k/tless/gt.json /d/tless/; cd /k/tless/test; ls | xargs -P 64 -n 8 cp -t /d/tless/test; cp /k/code/*.py /w/; cd /w; echo copied $(ls /d/synth | wc -l) $(ls /d/tless/test | wc -l); date
uv venv -q -p 3.12 v; uv pip install -q -p v torch torchvision "transformers>=5" pillow numpy scipy pycocotools albumentations; export DATA=/d
STEPS=8 OUT=/tmp/smoke v/bin/python train.py smoke 20 200 0
export OUT=/k/results CPUS=16 OMP_NUM_THREADS=2 STEPS=${STEPS:-1500}
for c in "$@"; do set -- $c; v/bin/python train.py $c > /tmp/$1.log 2>&1 & done
( while sleep 60; do for f in /tmp/*.log; do tail -n 1 $f | cut -c1-200; done; done ) & L=$!
wait $(jobs -p | grep -v $L); kill $L; mkdir -p /k/results/logs; cp /tmp/*.log /k/results/logs/; grep -h '"step"' /tmp/*.log
