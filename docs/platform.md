# HF platform facts for hf-blender

Tags: **[M]** measured by us (raw data: `benchmarks/data/platform_*.json`), **[D]** documented, date = when read or run.

## Billing: whole clock minutes (settled 2026-12-23)

**A 10 s job is billed 1 full minute, or 2 if it crosses a `:00` boundary. Never 10 s.**

- Rule **[M]**: `billed_minutes = floor(end/60) - floor(start/60) + 1`, i.e. every UTC clock minute the job touches.
  Matches 302 of 302 of our jobs (5-40 s commands, cpu-basic/cpu-upgrade); "round the duration up" matches only 172 of 302.
  Example: 22:11:42 to 22:12:02 (20 s) = **2 minutes**.
- Docs **[D]** (https://huggingface.co/docs/hub/jobs-pricing): "Billing on Jobs is based on hardware usage and is computed by the minute:
  you get charged for every minute the Jobs runs on the requested hardware." and "it is only billed when the Job is Starting or Running.
  This means that there is no cost during build." The docs do not mention the clock-minute rule.
- Source of the measurement: `GET https://huggingface.co/api/settings/billing/usage/jobs` (user token) returns per job
  `jobId, hardwareFlavor, totalMinutes, totalCostMicroUsd, startedAt, completedAt`. Use it for `hf blender costs`.
  It is the Hub's own usage record; we did not compare it with an invoice (this account's credit balance did not move).
- Cost model: with an uncontrolled start second, expected minutes = `busy_seconds/60 + 1`. **Each extra worker costs about one extra minute** on average,
  on top of its startup and scene load:
  `cost = price_per_min * (total_work_s/60 + N * (startup_s/60 + 1))`; an exact job = the rule above.
- Consequences: give each worker several minutes of work, never one short frame per job. Near `:50` of a minute a worker should start another
  frame only if frames remain for a good part of the next minute. The billed end is about 2 s after the command exits.
