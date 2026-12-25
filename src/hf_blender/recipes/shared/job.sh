#!/bin/bash
# A recipe on a GPU Job: bash job.sh <recipe> <requests.json>. See job.py.
# The code is copied first: from a mounted bucket, each import costs three questions to the network. The weights come while uv installs torch.
set -e
code=/tmp/hf-blender-code
package=$(dirname "$(readlink -f "$0")")/../..
mkdir -p $code/hf_blender/recipes
for part in __init__.py audio recipes/shared "recipes/$1"; do
  (cd "$package" && cp -r --parents "$part" $code/hf_blender/) &
done
wait
recipes=$code/hf_blender/recipes
export PYTHONPATH=$code:$recipes/shared:$recipes/$1 PYTHONUNBUFFERED=1
cd /tmp
if [ -f "$recipes/$1/weights.py" ]; then
  uv run --quiet --no-project --with huggingface_hub --with hf_xet python "$recipes/shared/fetch.py" "$2" &
fi
exec uv run --no-project --with-requirements "$recipes/$1/requirements.txt" python "$recipes/shared/job.py" "$2"
