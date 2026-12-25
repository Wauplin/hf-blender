// Stands for studio/js/hub.js in serve.mjs and in the tests: the same methods, on data.json. It never calls the API of the Hub.
// Only the videos are read, from the public bucket hf-blender-media. This folder is not deployed.

const MEDIA = "https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/";
const BUCKET = "you/blender-projects";
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const CYCLE = 540; // seconds after which the run in progress starts again

export const BATCH = 1000;
export const cache = { async clear() {} };

export class Hub {
  constructor(session, bucket) {
    this.session = session;
    this.bucket = bucket;
    this.trees = new Map();
    this.stopped = false;
  }

  static async buckets() {
    return [{ id: BUCKET, private: true, size: 42e9, totalFiles: 29886 }];
  }

  async load() {
    this.data ??= (async () => {
      const { about, projects } = await (await fetch("./sample/data.json")).json();
      this.about = about;
      this.projects = new Map(projects.map((project) => [project.name, project]));
      this.born = Date.now() / 1000 - 210;
    })();
    return this.data;
  }

  async info() {
    return { id: this.bucket, private: true, size: null, totalFiles: null };
  }

  async folders() {
    await this.load();
    return [...this.projects.values()].map((project) => ({ path: project.name, uploaded: Math.max(...project.rows.map((row) => row[3])) }));
  }

  async files(folder) {
    await this.load();
    const name = folder.split("/")[0];
    if (name !== folder) return (await this.files(name)).filter((file) => file.path.startsWith(`${folder}/`));
    if (!this.trees.has(name)) {
      const files = [];
      for (const [path, count, size, uploaded] of this.projects.get(name).rows) {
        for (let n = 1; n <= count; n += 1) {
          const wave = path.includes("/frames/") ? 0.75 + 0.5 * Math.abs(Math.sin(n * 0.37)) : 1; // pictures do not all weigh the same
          files.push({ path: `${name}/${path.replace("{n}", String(n).padStart(4, "0"))}`, size: Math.round(size * wave), hash: null, uploaded: uploaded || 1798070000 });
        }
      }
      this.trees.set(name, [...new Map(files.map((file) => [file.path, file])).values()]);
    }
    const live = this.live(name);
    if (!live) return this.trees.get(name);
    const run = `${name}/runs/${live.id}`;
    const done = live.state.frames.done;
    const frames = Object.values(live.meta.shots).flatMap((key, index) => Array.from({ length: Math.max(0, Math.min(112, done - index * 112)) }, (_, n) => ({ path: `${name}/shots/${key}/frames/${String(n + 1).padStart(4, "0")}.png`, size: 9_400_000, hash: null, uploaded: Date.now() / 1000 })));
    // a shot is published once its last frame is there
    const clips = Object.keys(live.meta.shots).filter((_, index) => done >= (index + 1) * 112).map((shot) => ({ path: `${run}/out/shots/${shot}.mp4`, size: 4_000_000, hash: null, uploaded: Date.now() / 1000 }));
    return [...this.trees.get(name), ...frames, ...clips, ...["run.json", "state.json"].map((file) => ({ path: `${run}/${file}`, size: 3000, hash: null, uploaded: null }))];
  }

  /** The run in progress: real estimate and price, simulated progress. */
  live(name) {
    const spec = this.projects.get(name)?.live;
    if (!spec || this.stopped) return null;
    const elapsed = (Date.now() / 1000 - this.born) % CYCLE, launched = Date.now() / 1000 - elapsed;
    const start = new Date((this.born + Math.floor((Date.now() / 1000 - this.born) / CYCLE) * CYCLE) * 1000).toISOString();
    const id = `${start.slice(0, 10).replaceAll("-", "")}-${start.slice(11, 16).replace(":", "")}-${spec.slug}-3f7a`;
    const share = Math.min(1, Math.max(0, (elapsed - spec.stage_s) / (spec.seconds - spec.stage_s)));
    const done = Math.floor(share * spec.frames), names = Object.keys(spec.shots);
    const stage = elapsed < spec.stage_s ? "starting" : share < 1 ? "rendering" : "finishing";
    const info = { engine: "CYCLES", width: 3840, height: 2160, fps: 30, samples: 64 };
    const pace = ((spec.seconds - spec.stage_s) * 8) / spec.frames;
    return {
      id,
      meta: { run: id, project: name, kind: "render", launched, fleet: spec.fleet, shots: spec.shots, estimate: spec.estimate, max_usd: 4, actual: null, command: `hf blender film render ${name} --resolution 4k --max-usd 4` },
      state: {
        run: id, status: "running", stage, spend_usd: Math.min(1, elapsed / spec.seconds) * spec.usd,
        frames: { done, total: spec.frames, known: true, reused: 0 }, times: { started: launched + 9, updated: Date.now() / 1000 },
        workers: Array.from({ length: stage === "starting" ? 3 : 8 }, (_, index) => ({ job: `sample${index}`, flavor: "rtx-pro-6000", alive: true, frames: Math.floor(done / 8) })),
        shots: Object.fromEntries(names.map((shot, index) => [shot, { info, place: { flavor: "rtx-pro-6000" }, timings: Object.fromEntries(Array.from({ length: Math.max(0, Math.min(112, done - index * 112)) }, (_, n) => [n + 1, { seconds: pace * (0.9 + 0.2 * Math.abs(Math.sin(n))) }])) }])),
      },
    };
  }

  async json(file) {
    await this.load();
    const [name, folder, id, kind] = file.path.split("/");
    const project = this.projects.get(name), live = this.live(name);
    if (live?.id === id) return kind === "run.json" ? live.meta : live.state;
    if (project.records[file.path.slice(name.length + 1)]) return project.records[file.path.slice(name.length + 1)];
    if (folder === "bakes") return project.bakes[id] ?? null;
    if (kind === "run.json") return project.runs[id] ?? null;
    if (kind !== "state.json" || !project.states[id]) return null;
    const state = structuredClone(project.states[id]);
    for (const shot of Object.values(state.shots)) {
      const [count, seconds] = shot.timings;
      shot.timings = Object.fromEntries(Array.from({ length: count }, (_, n) => [n + 1, { seconds }]));
    }
    return state;
  }

  async text(path) {
    const [name, ...rest] = path.split("/");
    return this.projects.get(name).texts[rest.join("/")] ?? "This file is not part of the sample data.";
  }

  async url(path) {
    await this.load();
    const [name, ...rest] = path.split("/");
    if (/\/out\/shots\//.test(path)) return this.projects.get(name).clip;
    const file = rest.join("/"), media = this.projects.get(name).media;
    const found = media[file] ?? media[file.replace(/[^/]+$/, "")];
    if (!found || !(found.startsWith(MEDIA) || found.startsWith("./sample/"))) throw new Error("This version is not part of the sample data.");
    return found;
  }

  forget() {}

  async remove(paths) {
    await sleep(260);
    const gone = new Set(paths);
    for (const [name, files] of this.trees) if (paths[0].startsWith(`${name}/`)) this.trees.set(name, files.filter((file) => !gone.has(file.path)));
    return [];
  }

  async jobs() {
    await this.load();
    // a job of `hf blender run`, and one of an older version without the label `group`
    const alone = [{ id: "sample-own", labels: { "hf-blender": "1", group: "paper-plane", role: "run" } }, { id: "sample-old", labels: { "hf-blender": "1", project: "loops", run: "20261224-0400-still-0ld1", role: "worker" } }].map((job) => ({ ...job, namespace: "you", flavor: "t4-small", status: { stage: "RUNNING" }, startedAt: new Date().toISOString() }));
    return [...this.stopped ? [] : alone, ...[...this.projects.keys()].flatMap((name) => {
      const live = this.live(name);
      if (!live) return [];
      const started = new Date((live.meta.launched + 8) * 1000).toISOString();
      const labels = { "hf-blender": "1", group: name, project: name, run: live.id };
      return [{ id: "sample-coordinator", namespace: "you", flavor: "cpu-upgrade", status: { stage: "RUNNING" }, startedAt: started, labels: { ...labels, role: "coordinator" } },
        ...live.state.workers.map((worker) => ({ id: worker.job, namespace: "you", flavor: worker.flavor, status: { stage: "RUNNING" }, startedAt: started, labels: { ...labels, role: "worker" } }))];
    })];
  }

  async cancel() {
    this.stopped = true;
  }
}
