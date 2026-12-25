// What the page says about a project, computed from its files and records. Pure: no network, no DOM.

import { madeWords, priceOfMakes, readMakes } from "./makes.js";
import { coverOf, currentPictures, readPicture } from "./pictures.js";
import { analyse, framePrices, locate, MAKES, nameOf, renderAgain, select, total } from "./plan.js";

/** The parts of the reel, in a fixed order: [id, name, colour slot, categories of plan.js] */
export const PARTS = [
  ["frames", "Frames of films and pictures", 1, ["frames_current"]],
  ["old", "Frames of older takes", 2, ["frames_old"]],
  ["tests", "Tests and work in progress", 3, ["frames_tests", "test_out", "recent_tests", "frames_unfinished"]],
  ["films", "Films, pictures, results", 4, ["film", "film_old", "result", "frames_only", "latest"]],
  ["source", "Source", 5, ["source"]],
  ["made", "Assets, songs, audio", 6, ["shared", "takes_unused"]],
  ["rest", "Everything else", 0, ["engine", "record", "bake", "bake_kept", "frames_unsure", "other"]],
];
const PART_OF = new Map(PARTS.flatMap(([id, , , categories]) => categories.map((name) => [name, id])));
export const partOf = (category) => PART_OF.get(category) ?? "rest";

/** What the money went to: [id, name, colour slot], the same colours as the storage of the same frames */
export const SPEND = [
  ["film", "The film as it is now", 1],
  ["pictures", "The pictures as they are now", 1],
  ["made", "Assets and songs, with all their takes", 6],
  ["renders", "In progress, or records missing", 1],
  ["earlier", "Earlier versions", 2],
  ["tests", "Stills, animatics and drafts", 3],
  ["estimates", "Estimates", 4],
  ["bakes", "Simulations", 5],
  ["commands", "Your own commands", 0],
  ["failed", "Failed or stopped", 0],
];

export function reel(items, chosen = new Set()) {
  const parts = Object.fromEntries(PARTS.map(([id]) => [id, { bytes: 0, files: 0, freed: 0 }]));
  for (const item of items) {
    const part = parts[partOf(item.category)];
    part.bytes += item.size;
    part.files += 1;
    if (chosen.has(item)) part.freed += item.size;
  }
  return parts;
}
export function addReels(reels) {
  const sum = reel([]);
  for (const one of reels) for (const [id, part] of Object.entries(one)) for (const key of ["bytes", "files", "freed"]) sum[id][key] += part[key];
  return sum;
}

const plain = (value) => (value !== null && typeof value === "object" && !Array.isArray(value) ? value : {});
const finite = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);
const VIDEO = /\.(mp4|webm|mov)$/i, PICTURE = /\.(jpe?g|png|webp|gif)$/i;
export const isVideo = (path) => VIDEO.test(path);
export const isPicture = (path) => PICTURE.test(path);
/** One shot alone, that a run publishes while the others still render: the name of the shot, else null */
const clipOf = (name) => name.match(/^shots\/([a-z0-9][\w-]*)\.mp4$/)?.[1] ?? null;

export class Project {
  constructor(name, uploaded = 0) {
    this.name = name;
    this.uploaded = uploaded;
    this.files = null; // until listed
    this.metas = {}; this.states = {}; this.bakes = {}; this.assets = {}; this.songs = {}; this.shotFiles = {};
    this.ready = false; // records read
    this.error = null;
  }

  setFiles(files) {
    this.files = files;
    this.byPath = new Map(files.map((file) => [file.path, file]));
    this.uploaded = files.reduce((last, file) => Math.max(last, file.uploaded ?? 0), 0) || this.uploaded;
    this.size = total(files);
  }

  /** Paths of the records to read, by kind. */
  records(name) {
    const folder = { "bake.json": "bakes", "shot.json": "shots", "asset.json": "assets", "song.json": "audio" }[name] ?? "runs";
    return this.files.filter((file) => {
      const parts = file.path.split("/");
      return parts.length === 4 && parts[1] === folder && parts[3] === name;
    });
  }

  compute(now, active = null) {
    this.analysis = analyse({ project: this.name, files: this.files, runs: this.metas, states: this.states, bakes: this.bakes, active, now });
    this.prices = framePrices(this.analysis, this.states);
    this.runs = this.analysis.runs.map((run) => describe(run, this)).reverse(); // newest first
    this.films = this.runs.filter((run) => run.current && run.kind !== "image");
    this.versions = this.runs.filter((run) => run.film && run.kind !== "image");
    this.pictures = currentPictures(this.runs);
    this.cover = coverOf(this.pictures);
    this.makes = readMakes(this.name, { assets: this.assets, songs: this.songs }, this.byPath);
    this.live = this.runs.filter((run) => run.live);
    this.drafts = this.findDrafts(); // newest first
    this.lead = this.films[0] ?? this.drafts.find((run) => run.id) ?? this.runs.find((run) => run.current && !MAKES.has(run.kind)) ?? this.runs.find((run) => run.videos.length) ?? null;
    this.last = Math.max(this.uploaded, ...this.runs.map((run) => run.launched), 0);
    const chosen = new Set(select(this.analysis, this.analysis.hasFilm ? "films" : "tidy"));
    this.freeable = [...chosen].reduce((sum, item) => sum + item.size, 0);
    this.reel = reel(this.analysis.items, chosen);
    this.filmCost = this.priceOfFilms();
    this.pictureCost = this.priceOfPictures();
    this.madeCost = priceOfMakes(this.runs);
    this.resultCost = this.onlyMakes ? this.madeCost : this.films.length && this.pictures.length ? (this.filmCost === null || this.pictureCost === null ? null : this.filmCost + this.pictureCost) : this.filmCost ?? this.pictureCost;
    this.spend = this.spending();
    this.cost = Object.values(this.spend).reduce((a, b) => a + b, 0);
    this.unpriced = this.runs.filter((run) => run.cost === null && !run.live).length;
    this.time = this.runs.reduce((sum, run) => sum + (run.time ?? 0), 0);
    this.poster = this.picture();
    this.ready = true;
  }

  /** The drafts that can be watched. Once their runs are cleaned, the copy in `latest/` is still there. */
  findDrafts() {
    const drafts = this.runs.filter((run) => run.draft && run.videos.length);
    const file = this.byPath.get(`${this.name}/latest/draft.mp4`);
    if (drafts.length || !file) return drafts;
    return [{ id: null, slug: "draft", draft: true, launched: file.uploaded ?? this.uploaded, videos: [{ path: file.path, label: "Draft", main: true, small: false }], engineName: null, samples: null, width: null, height: null }];
  }

  /** Assets and songs, and no film or picture, not even a draft of one. */
  get onlyMakes() {
    return this.makes.length > 0 && !this.films.length && !this.pictures.length && !this.drafts.length && !this.pictureDraft;
  }

  /** The newest draft, when it shows a version that no film shows yet. */
  get ahead() {
    const [draft] = this.drafts;
    return draft && this.films.every((film) => film.launched < draft.launched) ? draft : null;
  }

  /** The newest draft of pictures, while one of them was not made for good since. */
  get pictureDraft() {
    const draft = this.runs.find((run) => run.draft && run.images.length);
    const made = new Map(this.pictures.map((picture) => [picture.name, picture.run.launched]));
    return draft?.images.some((picture) => !(made.get(picture.name) > draft.launched)) ? draft : null;
  }

  /** What the pictures cost as they are now: each one once, from the run that rendered it, and the runs that only finished some. */
  priceOfPictures() {
    if (!this.pictures.length) return null;
    const masters = new Set(this.pictures.map((picture) => picture.key));
    let sum = 0;
    for (const key of masters) {
      if (!this.prices[key]) return null;
      sum += this.prices[key].usd;
    }
    for (const run of new Set(this.pictures.map((picture) => picture.run))) {
      if (run.cost === null) return null;
      if (run.rendered === 0) sum += run.cost; // else its price is already in that of what it rendered
    }
    return sum;
  }

  /**
   * What the current films cost as they are now: each of their frames once, whichever run made it, and the run that finished
   * them. null when a record is missing: a part is not a price.
   */
  priceOfFilms() {
    if (!this.films.length) return null;
    const frames = new Map();
    let sum = 0;
    for (const run of this.films) {
      if (run.cost === null) return null;
      if (run.rendered > 0 && run.reused === 0) { sum += run.cost; continue; } // it made all of the film
      const measured = Object.keys(run.shots).some((name) => Object.keys(plain(plain(plain(plain(this.states[run.id]).shots)[name]).timings)).length);
      if (!measured) sum += run.cost; // else its price is already spread over the frames it rendered
      const shots = this.shots(run);
      if (!shots.length) return null;
      for (const shot of shots) {
        if (shot.usd === null || !shot.frames) return null;
        frames.set(shot.key, shot.usd);
      }
    }
    return [...frames.values()].reduce((a, b) => a + b, sum);
  }

  spending() {
    const spend = Object.fromEntries(SPEND.map(([id]) => [id, 0]));
    for (const run of this.runs) {
      const id = MAKES.has(run.kind) ? "made" : run.live && !run.test && ["render", "image"].includes(run.kind) ? "renders" : run.film ? (run.kind === "image" ? "pictures" : run.current ? "film" : "earlier") : run.status === "failed" || run.status === "stopped" ? "failed"
        : run.kind === "run" ? "commands" : run.kind === "estimate" ? "estimates" : run.test ? "tests" : "earlier";
      spend[id] += run.cost ?? 0;
    }
    const renders = spend.film + spend.earlier;
    if (this.filmCost === null) {
      spend[this.films.length ? "renders" : "earlier"] += this.films.length ? renders : spend.film;
      spend.film = 0;
      if (this.films.length) spend.earlier = 0;
    } else {
      spend.film = this.filmCost;
      // a film may use frames of a run that failed, or that measured: take them there, the total stays what the runs recorded
      let more = renders - this.filmCost;
      spend.earlier = Math.max(0, more);
      for (const id of ["failed", "estimates", "tests"]) if (more < 0) { const taken = Math.min(spend[id], -more); spend[id] -= taken; more += taken; }
      spend.film += Math.min(0, more);
    }
    if (this.pictureCost === null) { spend.renders += spend.pictures; spend.pictures = 0; }
    else {
      const taken = Math.min(this.pictureCost, spend.pictures);
      spend.earlier += spend.pictures - taken;
      spend.pictures = taken;
      // a picture may come from a run that failed: take it there, the total stays what the runs recorded
      let more = this.pictureCost - taken;
      for (const id of ["failed", "tests"]) { const found = Math.min(spend[id], more); spend[id] -= found; spend.pictures += found; more -= found; }
    }
    for (const bake of Object.values(this.bakes)) spend.bakes += finite(plain(bake).cost_usd) ?? 0;
    return spend;
  }

  picture() {
    for (const run of [...this.films, ...(this.cover[0] ? [{ poster: this.cover[0].small }] : []), ...this.runs]) if (run.poster) return run.poster;
    for (const run of this.runs) for (const shot of this.shots(run)) if (shot.picture) return shot.picture;
    return null;
  }

  /** The shots of a run, in the order of the film, with what they took. */
  shots(run) {
    const frames = new Map(), example = new Map(), sizes = new Map();
    for (const item of this.analysis.items) {
      if (item.what !== "frame") continue;
      frames.set(item.id, (frames.get(item.id) ?? 0) + 1);
      sizes.set(item.id, (sizes.get(item.id) ?? 0) + item.size);
      if (!example.has(item.id)) example.set(item.id, []);
      example.get(item.id).push(item.path);
    }
    const rows = Object.entries(run.shots).map(([name, key]) => {
      const state = plain(plain(plain(this.states[run.id]).shots)[name]);
      const info = { ...plain(plain(this.shotFiles[key]).info), ...plain(state.info) };
      const span = Array.isArray(info.frames) ? info.frames.map(finite) : [];
      const stored = frames.get(key) ?? 0;
      const price = this.prices[key] ?? null;
      // once the frames are deleted, their records count them. The range of the scene is a last resort: a film cuts in it
      const planned = stored || (price?.frames ?? finite(span[1] - span[0] + 1) ?? 0);
      const paths = (example.get(key) ?? []).sort();
      return {
        name, key, stored, frames: planned, bytes: sizes.get(key) ?? 0, seconds: price?.seconds ?? null, usd: price ? price.usd * planned : null,
        engine: engineName(info.engine), samples: finite(info.samples), width: finite(info.width), height: finite(info.height),
        gpu: plain(state.place).flavor ?? null, picture: paths.filter(isPicture)[Math.floor(paths.length / 2)] ?? null,
      };
    });
    const sum = rows.reduce((all, row) => all + (row.usd ?? 0), 0);
    for (const row of rows) row.share = sum && row.usd !== null ? row.usd / sum : null;
    return rows;
  }

  /** What a level frees, and what it costs to go back. */
  plan(level, extras = [], keep) {
    const items = select(this.analysis, level, extras, keep);
    return { items, bytes: total(items), again: renderAgain(items, this.prices), older: renderAgain(items, this.prices, ["frames_old"]) };
  }

  /** Pictures made on the way: stills, posters, contact sheets. Finished ones are in `pictures`. */
  gallery() {
    const runs = new Map(this.runs.map((run) => [run.id, run]));
    return this.analysis.items
      .filter((item) => item.what === "out" && (isPicture(item.path) || isVideo(item.path)) && !/\/out\/shots\/[^/]+\.mp4$/.test(item.path) && !/preview[^/]*\.(gif|webp)$/.test(item.path) && !/\/out\/previews\//.test(item.path))
      .map((item) => ({ ...item, run: runs.get(item.id) }))
      .filter((item) => !(item.run?.film && item.run.kind === "image"))
      .sort((a, b) => (b.run?.launched ?? 0) - (a.run?.launched ?? 0) || (a.path < b.path ? -1 : 1));
  }

  sources() {
    return this.files.filter((file) => {
      const [what] = locate(file.path.slice(this.name.length + 1));
      return ["source", "shared", "record"].includes(what);
    });
  }
}

export const engineName = (name) => ({ CYCLES: "Cycles", BLENDER_EEVEE: "EEVEE", BLENDER_EEVEE_NEXT: "EEVEE" })[name] ?? (typeof name === "string" ? name : null);

/** What a run counts: "3 of 12 frames", "3 of 12 pictures" */
export const progressOf = (run) => (run.progress.total ? `${run.progress.done} of ${run.progress.total} ${run.ofPictures ? "pictures" : "frames"}` : run.progress.stage);

/** plan.js knows what matters for deletion; here is what people want to read. */
function describe(run, project) {
  const meta = plain(project.metas[run.id]), state = plain(project.states[run.id]);
  const actual = plain(meta.actual), estimate = plain(meta.estimate), result = { ...plain(state.finish), ...plain(actual.result) };
  const check = plain(result.check), times = plain(state.times);
  const prefix = `${project.name}/runs/${run.id}/out/`;
  const all = project.analysis.items.filter((item) => item.what === "out" && item.id === run.id).map((item) => item.path);
  const clips = all.map((path) => ({ path, shot: clipOf(path.slice(prefix.length)) })).filter((clip) => clip.shot);
  const outputs = all.filter((path) => !clipOf(path.slice(prefix.length)));
  const named = (pattern) => outputs.find((path) => pattern.test(path.slice(prefix.length)));
  const info = Object.values(plain(state.shots)).map((shot) => plain(plain(shot).info)).find((one) => one.engine) ?? {};
  const fleet = (Array.isArray(meta.fleet) ? meta.fleet : []).filter((one) => Array.isArray(one)).map(([flavor, number]) => ({ flavor: String(flavor), count: finite(number) ?? 0 }));
  const frames = plain(state.frames);
  const finished = finite(times.finished);
  const base = {
    ...run,
    outputs, clips,
    videos: outputs.filter(isVideo).map((path) => ({ path, label: label(path.slice(prefix.length), check), main: path === prefix + run.video, small: /(^|\/)(preview|social)[^/]*$/.test(path.slice(prefix.length)) }))
      .sort((a, b) => b.main - a.main || a.small - b.small),
    poster: named(/^poster\.(jpg|png)$/) ?? named(/^poster[^/]*$/) ?? named(/^contact\.jpg$/) ?? outputs.find(isPicture) ?? null,
    hover: named(/^preview\.mp4$/) ?? named(/^preview\.webp$/) ?? named(/\.mp4$/) ?? null,
    time: finite(actual.time_s) ?? (finished ? finished - run.launched : null),
    guess: finite(estimate.time_p50) === null ? null : { time: estimate.time_p50, timeMax: finite(estimate.time_p90), usd: Math.max(finite(estimate.cost_p50) ?? 0, finite(estimate.cost_mean) ?? 0), usdMax: finite(estimate.cost_p90) },
    fleet: fleet.filter((one) => !one.flavor.startsWith("cpu")), cpu: fleet.length > 0 && fleet.every((one) => one.flavor.startsWith("cpu")),
    rendered: finite(actual.frames_rendered) ?? (finite(frames.done) === null ? null : frames.done - (finite(frames.reused) ?? 0)),
    reused: finite(actual.frames_reused) ?? finite(frames.reused) ?? 0,
    seconds: finite(result.seconds) ?? finite(check.duration), fps: finite(check.fps),
    width: finite(check.width) ?? finite(info.width), height: finite(check.height) ?? finite(info.height),
    engineName: engineName(info.engine), samples: finite(info.samples),
    problems: Array.isArray(check.problems) ? check.problems.map(String) : [], warnings: Array.isArray(result.warnings) ? result.warnings.map(String) : [],
    reason: typeof (actual.error ?? state.error) === "string" ? (actual.error ?? state.error) : null,
    command: typeof meta.command === "string" ? meta.command : null, cap: finite(meta.max_usd),
    progress: { stage: typeof state.stage === "string" ? state.stage : "starting", done: finite(frames.done) ?? 0, total: finite(frames.known === false ? null : frames.total), left: secondsLeft(state), updated: finite(times.updated), workers: Array.isArray(state.workers) ? new Set(state.workers.filter((worker) => plain(worker).alive).map((worker) => worker.job)).size : 0 },
    minutely: run.live ? fleet.length : 0,
  };
  const files = new Set(all);
  base.images = run.pictures ? result.images.map((row) => ({ ...readPicture(row, prefix, (path) => files.has(path)), run: base })) : [];
  for (const picture of base.images) picture.usd = project.prices[picture.key]?.usd ?? null;
  // a draft at work has no result yet: its command says what it makes
  base.ofPictures = run.kind === "image" || base.images.length > 0 || (run.draft && /\bblender image\b/.test(base.command ?? ""));
  base.making = run.live && base.ofPictures ? Object.keys(run.shots).map((name) => ({ name, done: Object.keys(plain(plain(plain(state.shots)[name]).timings)).length > 0 })) : [];
  if (run.kind === "image" && base.images.length) base.poster = base.images.find((picture) => picture.small)?.small ?? null;
  return base;
}

function label(name, check) {
  const base = name.replace(VIDEO, "");
  const format = base.match(/(\d+)x(\d+)$/);
  if (/^preview/.test(base)) return format ? `Preview ${format[1]}:${format[2]}` : "Preview";
  if (/^social/.test(base)) return "Smaller file";
  if (format) return `${format[1]}:${format[2]}`;
  if (base.includes("/")) return base.split("/").slice(0, -1).join(" / ");
  if (check.width && check.height) {
    const ratio = check.width / check.height;
    for (const [w, h] of [[16, 9], [9, 16], [1, 1], [4, 5], [21, 9], [4, 3]]) if (Math.abs(ratio - w / h) < 0.02) return `${w}:${h}`;
  }
  return base === "film" || base === "video" ? "Film" : base;
}

/** As the command line does: the frames left, at the median pace of the processes at work now. */
function secondsLeft(state) {
  const frames = plain(state.frames), workers = Array.isArray(state.workers) ? state.workers : [];
  const alive = workers.filter((worker) => plain(worker).alive).length;
  const seconds = Object.values(plain(state.shots)).flatMap((shot) => Object.values(plain(plain(shot).timings)).map((one) => finite(plain(one).seconds))).filter((one) => one !== null).sort((a, b) => a - b);
  if (state.stage !== "rendering" || !alive || seconds.length < 2 * alive || !frames.known) return null;
  return ((frames.total - frames.done) * seconds[Math.floor(seconds.length / 2)]) / alive;
}

export const height = (run) => {
  if (run?.images?.length) {
    const sizes = new Set(run.images.map((one) => `${one.width} × ${one.height}`));
    return sizes.size === 1 ? [...sizes][0] : `${sizes.size} sizes`;
  }
  if (!run?.width || !run?.height) return null;
  const side = Math.min(run.width, run.height);
  return side >= 2160 ? "4K" : `${side}p`;
};
export { madeWords, nameOf };
