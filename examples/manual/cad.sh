#!/bin/bash
# cad.sh SCRIPT ARGS...: a CAD script (OpenCASCADE) in a CPU job of your account. BUCKET (yours, private) is mounted on /b. Prints the job id.
set -e
s=$1; shift
hf buckets cp "$s" "hf://buckets/${BUCKET:?your bucket, such as me/scene-projects}/manual/src/$(basename "$s")" >/dev/null
hf jobs run -d --flavor "${FLAVOR:-cpu-upgrade}" --timeout 25m -l hf-scene=1 -l group=manual -v "hf://buckets/$BUCKET:/b" ghcr.io/astral-sh/uv:python3.12-bookworm \
  bash -c "apt-get -qq update >/dev/null; apt-get -qq install -y libgl1 libxrender1 libglib2.0-0 >/dev/null 2>&1; cp /b/manual/src/$(basename "$s") /tmp/s.py; uv run -q /tmp/s.py $*" 2>&1 | grep -o "id=[0-9a-f]*" | cut -c4-
