#!/bin/sh
# One real draft, from launch to video: fleet.sh <film folder> <name> <flavor> <workers> <fps> [more options]. Its own project, so nothing is reused.
film=$1; name=$2; flavor=$3; workers=$4; fps=$5; shift 5
start=$(date +%s)
HF_BLENDER_LABELS="agent=bench,cell=$name" "${HF_BLENDER:-hf-blender}" film draft "$film" --project "draft-bench-$name" --look "${LOOK:-cycles}" --flavor "$flavor" --workers "$workers" --fps "$fps" \
  --max-usd 1 --timeout 15m --out "/tmp/drafts/$name" "$@" > "/tmp/drafts/$name.log" 2>&1
echo "$name exit $? wall $(( $(date +%s) - start )) s"
