"""What the jobs of this study cost, read back from the Hub's usage record (jobs of the label agent=optimize)."""

import json
import urllib.request

from huggingface_hub import HfApi, get_token

ids = {j.id for j in HfApi().list_jobs(labels={"agent": "optimize"})}
request = urllib.request.Request("https://huggingface.co/api/settings/billing/usage/jobs", headers={"Authorization": f"Bearer {get_token()}"})
data = json.load(urllib.request.urlopen(request))
mine = [r for r in data["usage"]["jobDetails"] if r["jobId"] in ids]
print(f"{len(ids)} jobs, {len(mine)} billed, ${sum(r['totalCostMicroUsd'] for r in mine) / 1e6:.2f}")
