# How hf-scene compares

Checked on **2026-12-23**; every price below was read that day and links to its source. Prices are list prices in USD unless noted, and they change. Raw values: [`market_prices.json`](../benchmarks/data/market_prices.json).
"n/c" means we could not confirm it from public pages. The hf-scene row says what the tool does today; its measured prices are in [costs.md](costs.md). We tested none of the other products: this is a reading of their docs, and hourly rates are not speed benchmarks.

## Comparison

| Product | Type | Input | Engine | Renders on | Agent support | Cost before render? | Parallel | Storage / versions | Pricing | Licence |
|---|---|---|---|---|---|---|---|---|---|---|
| **hf-scene** | Toolkit | `film.toml` + Python shots, `.blend` | Blender | Your HF Jobs | CLI with JSON, skill | Yes, from probe frames | Up to 99 GPU jobs per run | Your bucket, content-addressed shots | [HF Jobs](https://huggingface.co/docs/hub/jobs-pricing): L4 $0.80/h, L40S $1.80/h, RTX PRO 6000 $2.75/h, by the clock minute | Apache-2.0 |
| [JANCTION Render](https://github.com/JasmyLab-JANCTION/janction-render) | Hosted agent farm | `.blend`, bpy, GLB, FBX, USD | Cycles, EEVEE | Their RTX PRO 6000s | MCP, API, CLI, 14 skills | Yes, with a cap | 240-frame parts; concurrency n/c | Deleted after 24 h (7 days for paid keys) | [¥0.1/GPU-s](https://render.janction.jp/pricing) (≈$2.23/h) | MIT client, hosted service |
| [BlendSwap](https://blendswap.com/render-farm) | Hosted agent farm | `.blend`, zip | Cycles; others n/c | Their L40S | MCP, API | Yes, hard maximum | 10 workers | n/c | [$4.30/server-h](https://blendswap.com/render-farm), 4 min minimum per worker | Hosted |
| [Sceneplane](https://sceneplane.online/pricing) | Hosted Blender | Scene operations | Blender | Their workers | MCP | n/c | 1–4 workers | Saved versions, 2–250 GB | [Free 30 min; $19–119/month](https://sceneplane.online/pricing) | MIT connector, hosted service |
| [Fox Renderfarm](https://www.foxrenderfarm.com/cli.html) | Farm | DCC projects | Many | Their farm | CLI + skills | Calculator | Yes | n/c | [CPU node $0.73–1.22/h](https://www.foxrenderfarm.com/pricing.html); GPU n/c | Commercial |
| [GarageFarm](https://garagefarm.net/pricing) | Farm | DCC projects | Many | Their farm | None found | Calculator | 15–60 GPU nodes | n/c | [GPU $0.004–0.012/OBh](https://garagefarm.net/pricing); L40S $3.16–18.99/h | Commercial |
| [RebusFarm](https://rebusfarm.net/buy/products) | Farm | DCC projects | Many | Their farm | None found | n/c | Yes | Storage included | [GPU €0.0045/OBh, CPU €0.012/GHzh](https://rebusfarm.net/buy/products) | Commercial |
| [RenderStreet](https://render.st/pricing/) | Farm | `.blend`, Modo | Cycles, EEVEE | Their farm | [API](https://render.st/api-documentation/) | Yes | Up to hundreds of servers | n/c | [GPU from $4.49/h; CPU $59.97/month unlimited](https://render.st/pricing/) | Commercial |
| [iRender](https://irendering.net/pricing/) | GPU servers | Anything | Anything | Rented machine | [MCP for servers](https://irendering.net/mcp-render-farm/) | n/c | 1–8 GPUs per server | n/c | [RTX 4090 $8.20/h](https://irendering.net/pricing/), 1 h minimum | Commercial |
| [Deadline Cloud](https://aws.amazon.com/deadline-cloud/features/) | Managed farm | Job bundles, DCC plugins | Many | Your AWS account | [MCP](https://github.com/aws-deadline/deadline-cloud), API, CLI | Budgets with auto-pause | Large fleets | S3, deduplicated | [EC2 rates; $0.015/worker-h on your own fleet](https://aws.amazon.com/deadline-cloud/pricing/) | Apache-2.0 client |
| [SheepIt](https://www.sheepit-renderfarm.com/) | Community farm | `.blend` | Cycles, EEVEE | Volunteers | None found | Points | One frame per machine | n/c | Free, by exchange | n/c |
| [Flamenco](https://flamenco.blender.org/) | Self-hosted farm | `.blend`, custom jobs | Blender | Your machines | OpenAPI | No | Your workers | Shared storage | Free | GPL-3.0 |
| [Modal example](https://modal.com/docs/examples/blender_video) | Sample code | `.blend` | Cycles | Your Modal account | Python | No | 10 GPU containers | Yours to build | [L40S $1.99/h](https://modal.com/pricing), by the second | n/c |
| [Remotion](https://www.remotion.dev/) | Code to video | React | Browser | Local, your AWS | [Skills](https://www.remotion.dev/docs/ai/skills) | [Calculator](https://www.remotion.dev/docs/lambda/estimateprice); you supply the duration | Lambda | S3 | [Free up to 3 people; then $25/seat or $0.01/render](https://www.remotion.dev/docs/license/pricing.md), + AWS | Source-available |
| [HyperFrames](https://github.com/heygen-com/hyperframes) | Code to video | HTML, Three.js | Browser | Local, Lambda, hosted | Skills, CLI | n/c | Lambda | Project history | [Free; hosted Pro $25/month](https://hyperframes.studio/pricing) | Apache-2.0 |
| [agent-video-toolkit](https://github.com/digitalsamba/agent-video-toolkit) | Agent video kit | Brief, JSON specs | Remotion, Blender, AI models | Local, Modal, RunPod | Skills, MCP | Yes, with a cap | Cloud Blender experimental | Resumable jobs | Your GPU account | MIT |

**Others we looked at**
- **Code to video:** [Motion Canvas](https://github.com/motion-canvas/motion-canvas), [Revideo](https://github.com/midrender/revideo) and [Manim](https://github.com/ManimCommunity/manim) are MIT and suit 2D explainers. [Shotstack](https://shotstack.io/pricing/) ($0.05–0.20/min), [Creatomate](https://creatomate.com/pricing) ($45/month, billed yearly) and [Editframe](https://editframe.com/pricing) ($0.02 per render-minute at 1080p, plus $99/month) are template or cloud APIs.
- **Blender control:** Blender Lab's [official MCP server](https://projects.blender.org/lab/blender_mcp) and the community [MCP for Blender](https://github.com/ahujasid/mcp-for-blender) drive a Blender you run. [BlenderGPT](https://github.com/gd3kr/BlenderGPT) has not been updated since 2024.
- **Blender skills:** [scripting-blender-scenes](https://github.com/aaddrick/scripting-blender-scenes), [Blender101](https://github.com/YatharthJorwal/Blender101), [blender-claude-skill](https://github.com/MartinRapcan/blender-claude-skill).
- **Procedural data:** [Infinigen](https://github.com/princeton-vl/infinigen), [BlenderProc](https://github.com/DLR-RM/BlenderProc) and [Kubric](https://github.com/google-research/kubric) generate scenes or training data rather than edited films.
- **Research:** [SimWorlds](https://arxiv.org/abs/2607.01766) builds dynamic Blender scenes from text with a planner, coder and reviewer.
- **LAN rendering:** [BlendFarm](https://github.com/LogicReinc/LogicReinc.BlendFarm) (GPL-3.0; last push February 2025).
- **Not confirmed:** Concierge Render's site did not answer us; [Conductor](https://www.conductortech.com/pricing) and Vast.ai rates did not load.

## What we do differently

Individually, few of our features are new. JANCTION already offers preview, estimate, render and skills to agents, at a slightly lower list price per GPU-hour than HF Jobs for a similar GPU. What we have not found together elsewhere:

- **The film is the unit.** Shots, transitions, text, audio and encoding live in one project, and post changes do not re-render 3D.
- **Unchanged shots cost nothing.** Shots are addressed by a hash of source, assets and settings.
- **A choice of hardware.** The estimator compares flavors and fleet sizes on *your* scene, instead of quoting one GPU type.
- **Your account, your files.** Jobs and outputs stay in your Hugging Face account, and no farm deletes them on a timer.
- **Open orchestration.** You can read and change it, or use one layer alone.

Limits: we depend on HF Jobs availability, you need credits, and we have no support desk, uptime promise or fixed price. An estimate is not a guarantee.

## When to use something else

- **A plan, or a quick look at furniture:** [Sweet Home 3D](https://www.sweethome3d.com/), free, by hand, on your machine. A shop's own planner if you will buy its kitchen.
- **Structure, permits, road safety, accessibility:** the person whose job it is. Our pictures can go with the question, never replace the answer.
- **Titles, charts, captions, UI demos:** Remotion or HyperFrames. Remotion's own example renders a one-minute video for [about $0.02](https://www.remotion.dev/docs/lambda/cost-example).
- **Maths explainers:** Manim.
- **One quick render with no HF account:** JANCTION, which needs no card to start.
- **Maya, Houdini, Cinema 4D, or human support:** a commercial farm.
- **No budget, no hurry, nothing confidential:** SheepIt.
- **Long CPU renders every month:** RenderStreet's flat plan may well be cheaper.
- **Your own machines:** Flamenco. **A studio on AWS:** Deadline Cloud.
- **Interactive modelling:** a local Blender MCP server.
- **People, animals, crowds, natural scenes, or a look you can describe but not model:** a generative model.

### Generative video

| Model | 1080p list price | One minute of output |
|---|---|---|
| [LTX-2.3 Fast API](https://docs.ltx.io/pricing) | $0.06/s | $3.60 |
| [Gemini Omni 1.2 Flash](https://aistudio.google.com/docs/pricing) (upsampled, audio) | $0.104/s | $6.24 |
| [Runway Gen-4.5](https://docs.dev.runwayml.com/guides/pricing/) (resolution not listed) | $0.12/s | $7.20 |
| [Wan 3 on Runway](https://docs.dev.runwayml.com/guides/pricing/) | $0.20/s | $12.00 |
| [Kling 4.0](https://kling.ai/document-api/pricing/base/video) | $0.235/s | $14.10 |
| [Veo 3.1 on Google Cloud](https://cloud.google.com/vertex-ai/generative-ai/pricing) (audio) | $0.40/s | $24.00 |

A minute means several clips, before retries. Google prints the Veo unit as "1 count"; we read it as one second. Sora is no longer an option: OpenAI [shut down its video API](https://developers.openai.com/api/docs/deprecations) on 2026-09-24.
Open weights can run on HF hardware: [Wan2.2](https://huggingface.co/Wan-AI/Wan2.2-T2V-A14B) (Apache-2.0, 5 s clips, 80 GB VRAM for 720p) and [LTX-2.3](https://huggingface.co/Lightricks/LTX-2.3) ([paid licence](https://github.com/Lightricks/LTX-2/blob/main/LICENSE-2) from $10M revenue). We have not measured their cost.

Generative models usually win on realism per minute of effort. Blender wins when you need exact geometry, brand colours, legible data, the same object across shots, or one change without altering the rest. They also combine: generated plates inside a Blender film, for example.

## Ideas borrowed

Ranked by value for effort (our judgement):

1. **Hard spending cap.** Refuse a job whose worst case exceeds `--max-usd`, and re-quote if the scene changed. ([JANCTION](https://render.janction.jp/blender-render-farm-api-comparison), [agent-video-toolkit](https://github.com/digitalsamba/agent-video-toolkit/blob/main/docs/agent-video-jobs.md))
2. **Preflight without rendering.** Report missing files, cameras, frame range and engine before paying. ([Blender Lab MCP](https://projects.blender.org/lab/blender_mcp), [Fox CLI](https://www.foxrenderfarm.com/cli.html))
3. **A contiguous test before the final.** Render about 10 consecutive frames at final settings, then estimate again. ([JANCTION skill](https://github.com/JasmyLab-JANCTION/janction-render/blob/main/plugins/janction-render/skills/janction-render/SKILL.md))
4. **Delivery check.** Verify frame count, fps, duration, black and duplicate frames before saying "done". (same skill)
5. **One sentence for the user.** Return a ready-made time-and-price line in JSON, marked measured or extrapolated. (same skill)
6. **Automatic preview critic.** Return `ok`, `check` or `fix` with a suggested bpy patch. ([JANCTION](https://github.com/JasmyLab-JANCTION/janction-render))
7. **Measure the scene, not only pixels.** Check contact, clipping and framing across frames. ([scripting-blender-scenes](https://github.com/aaddrick/scripting-blender-scenes), [SimWorlds](https://arxiv.org/abs/2607.01766))
8. **Lint, then preview, then render.** Make it the default agent loop. ([HyperFrames](https://github.com/heygen-com/hyperframes))
9. **Live accrued cost** in `status`. ([Remotion Lambda](https://www.remotion.dev/docs/lambda/getrenderprogress))
10. **Small skills with one router.** Load only the craft a task needs. ([Remotion skills](https://www.remotion.dev/docs/ai/skills))
11. **Installable blocks** for shots, titles and transitions, as editable source. ([HyperFrames](https://github.com/heygen-com/hyperframes))
12. **MCP server** over the same CLI, for agents without a shell. ([Deadline Cloud](https://github.com/aws-deadline/deadline-cloud/blob/mainline/docs/mcp_guide.md))
