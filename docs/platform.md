# HF platform facts for hf-blender

**[M]** = measured by us on 2026-12-23 between 22:10 and 22:50 UTC, one PRO account, `huggingface_hub` 2.7.0, one sample unless a count is given.
**[D]** = documented, read the same day. **[S]** = read in the `huggingface_hub` 2.7.0 source. Raw data: `benchmarks/data/platform_*.json`.

## Decisions

| Question | Choice | Why |
|---|---|---|
| Distribute frames | HTTP dispatcher in one network group | 3-5 ms round trip, >150 MB/s per worker; re-issues frames of dead workers |
| Claim frames through a mounted bucket | **Never** | No lock across jobs: 5 jobs "won" the same 30 files with `O_CREAT\|O_EXCL` |
| Static split | Only as a fallback | Safe, but the slowest or never-scheduled job decides the end |
| Start order | All jobs at once; a worker looks up the coordinator only when its `state.json` is in the bucket | A name that is looked up too early stays unknown for 30 s; waiting for `RUNNING` before starting the workers cost 15 s |
| Workers to ask for | As many as still get 2 min of work each ([hardware.md](hardware.md#decide)); 5-10 min each when the price matters more than the wait | Each started worker costs about 1 extra minute |
| Retries | None by the platform: `hf blender` does not set `attempts` | The dispatcher re-issues the frames of a dead worker; each attempt would be billed separately |
| Tokens in jobs | None | Mounts are authorized at creation; workers exit by themselves |
| README media | GIF or animated WebP under 5 MB, plus a poster linked to the MP4 | GitHub removes `<video>` and refuses larger images |

## Billing: whole clock minutes

**A 10 s job is billed 1 full minute, or 2 if it crosses a `:00` boundary. Never 10 s.**

- Rule **[M]**: `billed_minutes = floor(end/60) - floor(start/60) + 1`: every UTC clock minute the job touches.
  Matches 566 of 566 of our jobs (all flavors tested); "round the duration up" matches 380. Example: 22:11:42 to 22:12:02 (20 s) = **2 minutes**.
- Docs **[D]** (https://huggingface.co/docs/hub/jobs-pricing): "Billing on Jobs is based on hardware usage and is computed by the minute:
  you get charged for every minute the Jobs runs on the requested hardware." and "it is only billed when the Job is Starting or Running.
  This means that there is no cost during build." The clock-minute rule is not documented.
- Source: `GET /api/settings/billing/usage/jobs` (user token): `jobId, hardwareFlavor, totalMinutes, totalCostMicroUsd, startedAt, completedAt` per job.
  A finished job can take a minute or more to appear. This is the Hub's usage record; we have not compared it with an invoice.
- **Queue: free [M]**. 91 jobs that were never scheduled have no usage row; jobs that waited over 30 s are billed from their start.
- **Image pull: free [M, 4 images]**. Two images took 40 s and 63 s from POST to command; billing started with the command.
  The docs say "Starting" is billed, so do not rely on it for long pulls.
- End: billed until a median 0.2 s after the command exits (p90 0.9 s, max 9 s); longer if a mount still has to upload.
- Attempts **[M, n=1]**: 3 attempts of 3 s inside one clock minute were billed 3 minutes.
- Cost model for an uncontrolled start second: `cost = price_per_min * (work_s/60 + N * (startup_s/60 + 1))`.
  Overhead of that extra minute: 20% at 5 min of work per worker, 10% at 10 min.

## Jobs: scheduling and capacity

Creation **[M]**: 100 POSTs in 0.7 s with 64 threads, 0.2-0.5 s each. About 1,000 jobs in 40 min and 200 GETs in 3.6 s gave no 429.
`/api/jobs` sent no rate-limit header. Documented general limit for PRO: 2,500 API calls per 5 min **[D]**.

Time from POST to the command running, `python:3.12-slim`, when a machine is free **[M]**: cpu-basic p50 2.8 s, max 3.7 s (100 jobs);
cpu-upgrade p50 3.7 s, max 8.3 s (100 jobs); GPU 2-6 s.

Peak jobs really running at once **[M]** (GPU fleets of the same size ran together, other agents shared the account):

| Flavor | asked 5 (22:16) | asked 20 (22:17) | asked 40 (22:21) | other |
|---|---|---|---|---|
| cpu-basic, cpu-upgrade | | | 40 | 100 of 100 |
| rtx-pro-6000 | 5 | 20 | 36, all 40 done within 70 s | |
| t4-small | 5 | 11 | 20 | 30 of 30 in 6 s (22:26) |
| a10g-small | 3 | 3 | 16 | |
| l40sx1 | 2 | 2 | 7 | |
| l4x1 | 5 | 5 | 3 | |

- GPU capacity changes within minutes (a10g-small 3 to 16 in 4 min). We cannot tell an account quota from a full cluster. `hf jobs hardware` said
  `available` for a10g-small and `low` for l4x1 and l40sx1: treat it as a hint, never as a count.
- Jobs beyond capacity wait, then start as others end. With `--scheduling-timeout` they end as `ERROR`, "no ... machine became available within N s", unbilled.
- So: pass `--scheduling-timeout` (2-5 min), start with the first worker, never wait for the full fleet, and mix flavors for more than about 5 GPUs.
  A worker that starts after the end of the run still costs a minute: only the scheduling timeout (or `hf blender stop`) prevents it.

## Jobs: lifecycle

- Status **[M, 566 jobs]**: `COMPLETED` a median 1.9 s after the command ends, p99 6.2 s, max 13 s. **No job stayed `RUNNING`**, not even with a background
  child still alive or 200 MB to flush. We did not reproduce the earlier report; keep `--timeout` as the guard.
- Cancel **[M]**: status `CANCELED` in 0.3 s, SIGTERM at 0.3 s, process gone about 2 s after the call. A trap has under 2 s.
- `--timeout` **[M]**: SIGTERM, then `ERROR` "Job timeout". **A timeout is not retried** by `--attempts`.
- `--attempts` **[M]**: new container, empty `/tmp`, same job ID; about 12-20 s between attempts; logs show only the last attempt. Same alias, clients were back 18 s after a crash.
- Memory: cpu-basic was killed at about 15 GB, "exit code: 137. Reason: OOMKilled" **[M]**.
- `os.cpu_count()` returned **16 on cpu-basic (2 vCPU)** with Python 3.12 **[M]**. Give Blender `-t $CPU_CORES`.
- Environment names need 2 characters or more (`N` gives HTTP 400) **[M]**. Labels: letters, digits, `-`, `_`, max 100 **[D]**.
- A job has **at most 20 volumes** **[M]** (22 gave "too many volumes"): mount a bucket once, not once per folder.
- `hf jobs wait` **[S]** polls the jobs one after the other and does not stop at the first failure. For a fleet, poll `GET /api/jobs/<user>?label=run=<id>` once
  for all (100 per page; repeated `label` = AND).
- Logs API: an endless stream. Use `fetch_job_logs(follow=False)`, or write logs to the bucket.
- Metrics API **[M]**: about one sample per second, only while running, no history: CPU %, memory, network, GPU use and memory. Sample it from inside the job if you need a record.

## Jobs: how `hf blender` uses them

- One function creates every job (`Launch.start` in `jobs.py`) and labels it `hf-blender=1`, `group` (the project), `project`, `run` and `role`: `stop`, `costs` and the studio find jobs by them.
  `HF_BLENDER_LABELS="agent=me"` adds more, and cannot replace these.
- **A GPU never assembles a video**: a `cpu-upgrade` job shares out the frames, saves each in the bucket and encodes. 1200 pictures in 1080p with sound **[M, one run each]**:
  `cpu-basic` 2m22s for $0.0005, `cpu-upgrade` 1m42s for $0.0010, `cpu-xl` 42 s for $0.0167. Against one GPU doing everything, 60 frames took 4m24s and $0.036 instead of 4m10s and $0.033.
- **Every frame stays**: a run stopped by hand had 65 of its 65 rendered frames in the bucket, one stopped by `--max-usd` 81 of 81.
- From the command to the first worker: 36 to 94 s when the files, the coordinator, the check of the scenes and the workers came one after the other, 12 to 13 s since they overlap **[M, drafts]**.
  A final whose scenes were never opened still waits for their check on the CPU (10 to 45 s): an error there costs no GPU.
- `hf blender run PROJECT --flavor t4-small --files tools -- python3 tools/farm.py` runs your own command with these labels, the project mounted at `/project` and `$OUT` saved. The data is in
  `benchmarks/data/draft_films.json`.

## Network groups

- Round trip mostly 3-9 ms (p50 per client, one at 29 ms). HTTP with Python's `http.server` **[M]**: one client 350-610 MB/s with 5 and 30 MB bodies;
  8 clients at once 160-620 MB/s each. A 30 MB PNG takes 0.05-0.2 s: the network is never the limit.
- A cpu-upgrade coordinator with one worker of each of t4-small, l4x1, a10g-small, l40sx1, rtx-pro-6000 works in one group. rtx-pro-6000 is farther (26 ms, 150-250 MB/s).
- **DNS is cached 30 s** **[M]**. All jobs created at once: 99 clients needed 24-30 s to resolve the coordinator.
  Coordinator `RUNNING` first: 99 clients resolved in 0.02 s and connected in 0.05 s.
- Dead member: its address stays in DNS for up to 30 s. A replacement coordinator with the same alias was reached 17-27 s after the cancel.
  Workers must resolve again at each retry and be patient for **at least 60 s**.
- Limit **[M]**: 100 pending or running jobs per group, so 99 workers. The 101st gets HTTP 409. Queued jobs count.
- Aliases: bare hostname (`coordinator`), several jobs may share one; one group per job **[D]**.
- **No bridge between groups** **[M]**: another group's alias does not resolve, its IP times out. The way across is an exposed port
  (`--expose`, `https://<job>--<port>.hf.jobs`, needs a token; `--expose-public`, open to all): 190-300 MB/s. Costs $0.01/h **[D]**.
  For more than 99 workers prefer several independent groups, each with its own coordinator and range of frames.

## Buckets

Mounted bucket (`hf-mount`, FUSE):

- **Writes return at once and upload later** **[M]**. Upload starts after about 2 s without writes; a steady stream of writes waits up to **30 s**.
  File every 3 s: visible after 3.1 s. File every second: nothing visible for 31 s. `fsync` does not help.
- Other jobs see the file about 0.1-0.4 s after the API does, always complete. Overwrites and deletes: about 3-4 s in total.
- Written files survive exit, crash, OOM, timeout and cancel (20 of 20 files of 5 MB each time) **[M]**. The job ends once the upload is done.
- **No exclusive create, no locks across jobs.** Last writer wins.
- **Do not rename a file 2-3 s after writing it**: 6 of 12 such renames were silently undone. Renaming immediately (10 of 10) or long after worked.
  Write under the final name: a file appears whole anyway.
- Append, `r+`, seek, directory rename, symlink work; hard links do not.
- Creating files in a folder that existed before the mount costs 50 ms each, even with 16 threads (300 files: 17 s). In a folder created by the same job: 0.3 s.

| Read, cpu-upgrade [M] | 300 files of 1 MB | 100 files of 5 MB |
|---|---|---|
| mount, 1 thread | 21 s (15 MB/s) | 6.0 s (88 MB/s) |
| mount, 16 threads | **1.3 s** (240 MB/s) | **0.9 s** (570 MB/s) |
| mount, 64 threads | 1.6 s | 0.9 s |
| `hf buckets sync` down, public bucket | 3.8 s | 2.4 s |

- 1 GB file, sequential **[M]**: 1 job 508 MB/s; 10 jobs p50 478 MB/s; 40 jobs p50 557 MB/s each (298-714). First byte 0.25-0.6 s. No need to copy scenes to the workers.
- Server-side copy (`HfApi.copy_files`) **[M]**: 1 GB in 0.7 s, 300 files to another bucket in 1.7 s. Use it to reuse shots.
- API upload of one 5 MB file: 2.1-3.5 s from a home connection, visible on return. Not measured from a job (no token there), nor `sync` upload.

## Public media and GitHub

URL: `https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/<path>` (302 to a signed CDN URL). Content type from the extension
(mp4, webm, gif, webp, jpg), `inline`, `Accept-Ranges: bytes`, 206 on ranges, no `Cache-Control` **[M]**. It plays in a browser tab and in `<video>` outside GitHub.

GitHub README **[M]**, through its rendering API and image proxy:

- `<img>` or `![]()`: works for GIF, animated WebP and JPG. **Limit about 5 MB**: 3.7 MB passed; 5.4 MB and more gave 404 "Content length exceeded" (GIF and WebP).
- The proxy answers `max-age=31536000`: **use a new file name for each version**.
- `<video>` is removed from the rendered HTML, whether the MP4 is in the bucket, in the repo by raw URL, or by relative path. A bare MP4 URL stays a link.
- Recommended: `[![title](.../preview-<hash>.webp)](.../film-<hash>.mp4)`: 640 px, 12-15 fps, 4-8 s, under 4 MB. On one synthetic clip WebP
  at 640 px/15 fps was 9 times smaller than GIF at 480 px/12 fps.

## `hf` extension

`hf extensions install Wauplin/hf-blender` needs **[S, M]**:

1. A public GitHub repo named `hf-<name>`.
2. `pyproject.toml` with the console script `hf-blender` in `[project.scripts]`, installable from GitHub's source archive.
3. **No file named `hf-blender` at the root of the repo**: it would be installed alone, as a shell extension.

- Loader: a venv in `~/.local/share/hf/extensions/hf-blender/venv`, with `uv` if present, else pip. 3.6 s with a warm cache. Works on Windows, unlike shell extensions.
- It installs the **HEAD of the default branch**: no tag, version or branch can be chosen. Keep `main` working at all times.
- `hf extensions update blender` compares commit SHAs and reinstalls; the package version is ignored. Users get a hint at most once a day.
- Arguments, `--help`, `--json`, `--`, stdin, stderr and exit code pass through unchanged. Overhead 0.25 s. `hf --format json blender` fails: `--json` goes after the command.
- Get the token with `huggingface_hub.get_token()`: the docs promise `HF_TOKEN`, the loader does not set it.
- `hf blender` is not a reserved name. The topic `hf-extension` lists the repo in `hf extensions search`.

Tested on branch `proto-extension` with the real loader, only the git ref changed; the package on `main` also installs and runs.

## Skills

One folder, `skills/hf-blender/SKILL.md` (front matter `name` = folder name, `description` up to 1,024 characters; body under 500 lines; details in `references/`) **[D]**.

| Agent | Command | Needs |
|---|---|---|
| Any (Codex, Cursor, Gemini CLI, Claude Code) | `npx skills add Wauplin/hf-blender` | the folder above **[M]** |
| Claude Code | `claude plugin marketplace add Wauplin/hf-blender`, `claude plugin install hf-blender@hf-blender` | `.claude-plugin/plugin.json` and `marketplace.json` with `"source": "./"` **[M]** |
| Codex | `codex plugin marketplace add Wauplin/hf-blender` | `.agents/plugins/marketplace.json`, plugin manifest **[D]**, not tested |
| Cursor | plugin from the repo URL | `.cursor-plugin/plugin.json` **[D]**, not tested |
| `hf skills add` | only skills of the `huggingface/skills` marketplace **[S]** | a PR there; third-party repos are refused |

`npx skills` writes `.agents/skills/` and links it into `.claude/skills/`. The CLI does not install the skill: that is a second command.

## Security

- A job has **no Hugging Face token** by default; `/api/jobs` and private buckets answer 401 from inside **[M]**. Mounts work without one.
- To list or cancel jobs, a job needs a token secret. Fine-grained permissions `job.read` and `job.write` exist but cover the whole account:
  we found no scope per job, label or group. `job.write` also allows starting paid jobs. Not tested from inside a job: the token of our machine only works there.
- Least privilege, no token at all:
  1. The local CLI creates all jobs and does all cancels (`hf blender stop`).
  2. The coordinator mounts only the project folder, read-write; workers mount it read-only and send frames over the group.
  3. Workers exit when the coordinator says "done", or when it is unreachable for 90 s.
  4. `--timeout` close to the estimate and `--scheduling-timeout` bound what an absent laptop can cost.
- Any member of the group reaches every port of the others. Treat a `.blend` as code: it runs with the job's mounts.
- Never use `--expose-public` for the dispatcher.
