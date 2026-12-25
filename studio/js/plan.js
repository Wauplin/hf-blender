// What a cleanup may delete. Pure functions, no network, no DOM.
// The same rules in Python: src/hf_scene/cleanup.py. Both are tested with tests/cleanup_cases.json: change them together.

const RUN = /^(\d{8}-\d{4})-([a-z0-9-]+)$/;
const KEY = /^([a-z0-9-]+)-[0-9a-f]{8}$/;
const FRAME = /^-?\d{4,}\.(png|jpg|exr)$/;
const MADE = /^((?:assets|audio)\/[A-Za-z0-9_-]+)\/takes\/[0-9]+\/./;
const PROJECT = /^[a-z0-9][a-z0-9-]{0,63}$/;
const ENDED = new Set(["done", "failed", "stopped"]);
const FILMS = new Set(["render", "assemble"]); // `assemble`: a film from frames made elsewhere
const RESULTS = new Set([...FILMS, "image"]); // `image`: finished pictures
export const MAKES = new Set(["asset", "motion", "song"]); // their files are in assets/ and audio/, their runs keep the price
const TESTS = new Set(["still", "estimate", "draft"]);
export const QUIET_SECONDS = 300; // a file written since then: something may still work here
export const LIVE_SECONDS = 24 * 3600; // a run that never said it ended is dead after that time

/** category -> [name, what it is in plain words] */
export const CATEGORIES = {
  film: ["Films and pictures", "The finished videos and pictures, with their previews"],
  film_old: ["Earlier versions", "Films and pictures that a later version replaced"],
  result: ["Results", "What a render without a video gave"],
  frames_current: ["Frames of the films and pictures", "What your current films and pictures were made from. They save you from rendering again"],
  frames_old: ["Frames of older versions", "Shots as they were in earlier versions"],
  frames_tests: ["Frames of tests", "Full-size pictures behind stills, animatics and measurements"],
  frames_unfinished: ["Frames of unfinished work", "Not in a finished film or picture yet"],
  frames_only: ["Frames you asked for", "A render without a video: these pictures are the result"],
  frames_unsure: ["Frames we cannot place", "No readable run uses them"],
  test_out: ["Stills, animatics and drafts", "Made on the way to the finished work"],
  recent_tests: ["Recent stills, animatics and drafts", "Made after your last film or pictures, or before any"],
  bake: ["Simulations", "Results of baked physics"],
  engine: ["Engine copies", "The hf-scene code that each run carried"],
  latest: ["Latest copies", "The last draft, film and stills, always at the same address"],
  source: ["Source", "Scenes, scripts, films as they were at each run"],
  shared: ["Audio and assets", "Shared files of the project"],
  takes_unused: ["Takes of assets and songs", "The chosen one has its own copy, which stays"],
  record: ["Records and logs", "PROJECT.md, prices, times, logs"],
  other: ["Not managed", "Files that hf-scene did not write"],
};
export const LEVELS = {
  tidy: ["engine", "test_out", "frames_tests"],
  versions: ["engine", "test_out", "frames_tests", "frames_old"],
  films: ["engine", "test_out", "frames_tests", "frames_old", "frames_current", "bake"],
};
export const EXTRAS = ["film_old", "frames_unfinished", "recent_tests", "takes_unused"]; // only by a separate explicit choice

/** The files that say which take of an asset or song was chosen, and hold it: without them its takes may be all there is. */
const chosenCopy = (made) => (made.startsWith("assets/") ? [`${made}/asset.json`, `${made}/${made.split("/")[1]}.glb`] : [`${made}/song.json`, `${made}/song.flac`]);

const PACKAGE = new Set(["hf_scene", "hf_blender"]); // old name: runs until 26 December 2026

/** What a path is, from its name alone. `path` is relative to the project. */
export function locate(path) {
  const parts = path.split("/");
  // eslint-disable-next-line no-control-regex
  if (/[\\\u0000-\u001f\u007f]/.test(path) || parts.some((part) => !part || part === "." || part === "..")) return ["other"];
  const [top, id, area, ...rest] = parts;
  if (path === "PROJECT.md") return ["record"];
  const made = path.match(MADE);
  if (made) return ["take", "made", made[1]];
  if ((top === "audio" || top === "assets") && parts.length > 1) return ["shared"];
  if ((top === "source" || top === "latest") && parts.length > 1) return [top]; // `push`, and copies that each run replaces
  if (top === "runs" && RUN.test(id ?? "") && area) {
    if (!rest.length) return ["run.json", "job.json", "state.json"].includes(area) ? ["record"] : ["other"];
    if (area === "logs") return ["record"];
    if (area === "source" || area === "film") return ["source"];
    if (area === "code") return PACKAGE.has(rest[0]) && rest.length > 1 ? ["engine", "run", id] : ["other"];
    if (area === "out") return ["out", "run", id];
  }
  if (top === "shots" && KEY.test(id ?? "") && area) {
    if (!rest.length) return area === "shot.json" || area === "probe.json" || area === "image.json" ? ["record"] : ["other"];
    if (area === "src") return ["source"];
    if (area === "frames" && rest.length === 1 && FRAME.test(rest[0])) return ["frame", "shot", id];
  }
  if (top === "bakes" && KEY.test(id ?? "") && area) {
    if (!rest.length) return area === "bake.json" ? ["bake", "bake", id] : area === "shot.json" || area === "log.txt" ? ["record"] : ["other"];
    if (area === "src") return ["source"];
    if (area === "out") return ["bake", "bake", id];
    if (area === "code" && PACKAGE.has(rest[0]) && rest.length > 1) return ["engine", "bake", id];
  }
  return ["other"];
}

export const slugOf = (run) => run.match(RUN)?.[2].replace(/-[0-9a-f]{4}$/, "") ?? run;
export const nameOf = (key) => key.match(KEY)?.[1] ?? key;
const plain = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const number = (value) => typeof value === "number" && Number.isFinite(value);

/** {name: file in out/} of a run of pictures, or a draft of some. null unless every row names both: `images` is a number in a run of stills. */
function picturesOf(rows) {
  if (!Array.isArray(rows) || !rows.length) return null;
  if (rows.some((row) => !plain(row) || typeof row.name !== "string" || typeof row.file !== "string")) return null;
  return new Map(rows.map((row) => [row.name, row.file]));
}

/** The parts of run.json and state.json that we rely on. null when it cannot be trusted. */
export function readRun(id, meta, state) {
  if (!plain(meta) || typeof meta.kind !== "string" || !number(meta.launched) || !plain(meta.shots)) return null;
  if (Object.values(meta.shots).some((key) => typeof key !== "string")) return null;
  const actual = plain(meta.actual) ? meta.actual : null;
  const live = plain(state) ? state : null;
  const status = [actual?.status, live?.status].find((value) => ENDED.has(value)) ?? null;
  const result = plain(actual?.result) ? actual.result : plain(live?.finish) ? live.finish : {};
  const check = plain(result.check) ? result.check : {};
  return {
    id, kind: meta.kind, draft: meta.kind === "draft", launched: meta.launched, shots: meta.shots, status, slug: slugOf(id),
    // drafts have their own kind since runs say what they publish: a later film may be called "preview"
    preview: meta.kind === "render" && slugOf(id) === "preview" && !("publish" in meta),
    video: typeof result.video === "string" ? result.video : null,
    pictures: picturesOf(result.images),
    size: number(check.width) && number(check.height) ? `${check.width}x${check.height}` : "",
    engine: Object.values(plain(live?.shots) ? live.shots : {}).map((shot) => shot?.info?.engine).find((name) => typeof name === "string") ?? "",
    checked: check.ok !== false,
    updated: number(live?.times?.updated) ? live.times.updated : null,
    cost: number(actual?.cost_usd) ? actual.cost_usd : number(live?.spend_usd) ? live.spend_usd : null,
  };
}

/**
 * Sort every file of a project.
 * files: [{path, size, uploaded}] (full paths, `uploaded` in epoch seconds or null), runs: {id: run.json}, states: {id: state.json},
 * bakes: {key: bake.json}, active: ids of the runs with active jobs, or null when we cannot know. now: epoch seconds.
 */
export function analyse({ project, files, runs = {}, states = {}, bakes = {}, active = null, now }) {
  const prefix = `${project}/`;
  const refusals = [], notes = [];
  if (!PROJECT.test(project)) refusals.push({ code: "name", text: "This folder does not have the name of an hf-scene project." });
  const items = [];
  for (const file of files) {
    if (!file.path.startsWith(prefix)) continue; // the Hub also lists `film-2/` when asked for `film`
    const [what, holder, id] = locate(file.path.slice(prefix.length));
    items.push({ path: file.path, size: file.size, uploaded: file.uploaded ?? null, what, holder, id, category: what });
  }
  const latest = items.reduce((last, item) => Math.max(last, item.uploaded ?? 0), 0);
  if (latest > now - QUIET_SECONDS) refusals.push({ code: "recent", text: "A file was written less than 5 minutes ago. Try again when nothing works on it." });

  // ---- the runs
  const folders = new Set();
  for (const { path } of items) {
    const parts = path.slice(prefix.length).split("/");
    if (parts[0] === "runs" && parts.length > 2) folders.add(parts[1]);
  }
  const known = new Map(), unreadable = [];
  for (const id of [...folders].sort()) {
    const run = RUN.test(id) ? readRun(id, runs[id], states[id]) : null;
    if (run) known.set(id, run);
    else unreadable.push(id);
  }
  const outputs = new Map(items.filter((item) => item.what === "out").map((item) => [item.path, item.size]));
  for (const run of known.values()) {
    if (active?.has(run.id)) run.live = true;
    else if (run.status) run.live = false;
    else if (active) run.live = run.launched > now - 600; // its jobs may not be listed yet
    else run.live = run.launched > now - LIVE_SECONDS || (run.updated ?? 0) > now - 3600;
    if (run.live) refusals.push({ code: "live", run: run.id, text: `${run.id} may still be running.` });
    const video = run.video && outputs.get(`${prefix}runs/${run.id}/out/${run.video}`);
    const shown = [...(run.pictures?.values() ?? [])].map((file) => `${prefix}runs/${run.id}/out/${file}`);
    const whole = run.kind === "image" ? shown.length > 0 && shown.every((path) => outputs.get(path)) : Boolean(video);
    run.film = RESULTS.has(run.kind) && run.status === "done" && whole; // a finished film, or finished pictures
  }
  const finals = [...known.values()].some((run) => run.film && FILMS.has(run.kind) && !run.preview);
  for (const run of known.values()) {
    if (finals && run.preview) run.film = false; // else these previews are the only finished videos: they are the films
    run.test = TESTS.has(run.kind) || (run.preview && !run.film);
    run.result = !run.film && !run.test && (!RESULTS.has(run.kind) || run.status === "done"); // frames only, or a kind we do not know
  }
  if (unreadable.length) notes.push({ code: "unreadable", text: `${unreadable.length} run(s) without a readable run.json: no frame is proposed, one of them may need it.` });

  // ---- the films: the last of each name, size and engine, and the last that shows each shot
  const order = [...known.values()].sort((a, b) => a.launched - b.launched || (a.id < b.id ? -1 : 1));
  const families = new Map(), lastFilm = new Map(), lastImage = new Map();
  for (const run of order.filter((run) => run.film)) {
    if (run.kind === "image") { // the names of the pictures decide, nothing else
      for (const name of run.pictures.keys()) lastImage.set(name, run);
      continue;
    }
    families.set(`${run.slug} ${run.size} ${run.engine}`, run);
    for (const name of Object.keys(run.shots)) lastFilm.set(name, run);
  }
  const current = new Set([...families.values(), ...lastFilm.values(), ...lastImage.values()]);
  for (const run of order) {
    const names = Object.keys(run.shots);
    run.current = current.has(run);
    // films and pictures never replace each other
    const later = run.kind === "image" || (run.draft && run.pictures) ? lastImage : lastFilm;
    run.settled = names.length > 0 && names.every((name) => later.has(name) && later.get(name).launched > run.launched);
  }
  if ([...current].some((run) => !run.checked)) notes.push({ code: "check", text: "The delivery check of a current film found a problem: watch it before you delete its frames." });

  // ---- the frames, by what used them
  const users = new Map();
  for (const run of order) for (const key of Object.values(run.shots)) users.set(key, [...(users.get(key) ?? []), run]);
  const frames = (key) => {
    const refs = users.get(key) ?? [];
    if (refs.some((run) => run.result)) return "frames_only";
    if (unreadable.length || !refs.length) return "frames_unsure";
    if (refs.some((run) => run.current)) return "frames_current";
    if (refs.some((run) => !run.film && !run.settled)) return "frames_unfinished";
    return refs.some((run) => RESULTS.has(run.kind) && !run.preview) ? "frames_old" : "frames_tests";
  };
  const kinds = new Map();
  const out = (run) => {
    if (!run) return "other";
    if (run.film) return run.current ? "film" : "film_old";
    if (run.result) return "result";
    return run.settled ? "test_out" : "recent_tests";
  };
  const unfinished = order.some((run) => !run.film && !run.settled && !MAKES.has(run.kind));
  const there = new Set(items.filter((item) => item.size).map((item) => item.path.slice(prefix.length)));
  for (const item of items) {
    if (item.what === "frame") {
      if (!kinds.has(item.id)) kinds.set(item.id, frames(item.id));
      item.category = kinds.get(item.id);
    } else if (item.what === "out") item.category = out(known.get(item.id));
    else if (item.what === "take") item.category = chosenCopy(item.id).every((path) => there.has(path)) ? "takes_unused" : "shared";
    else if (item.what === "engine" && item.holder === "run" && !known.has(item.id)) item.category = "other";
    else if (item.holder === "bake") {
      const bake = bakes[item.id];
      if (!plain(bake) || bake.ok !== true) {
        item.category = "other";
        const works = active ? active.has(`bake-${item.id}`) : (item.uploaded ?? now) > now - LIVE_SECONDS;
        if (works && !(plain(bake) && bake.error) && !refusals.some((r) => r.run === item.id))
          refusals.push({ code: "live", run: item.id, text: `The simulation ${item.id} may still be running.` });
      } else if (item.what === "bake" && (unfinished || unreadable.length)) item.category = "bake_kept";
    }
  }
  const has = current.size > 0;
  if (!has) notes.push({ code: "nofilm", text: "No finished film or picture here: its stills and frames may be all there is, so they stay." });
  return { project, prefix, items, runs: order, unreadable, refusals, notes, hasFilm: has, current: [...current].map((run) => run.id) };
}

/** The files that a level deletes, `extras` being categories chosen one by one, `keep` being groups to spare. */
export function select(analysis, level, extras = [], keep = new Set()) {
  const wanted = new Set([...(LEVELS[level] ?? []), ...extras.filter((name) => EXTRAS.includes(name))]);
  if (analysis.refusals.length) return [];
  const chosen = analysis.items.filter((item) => wanted.has(item.category) && !keep.has(groupOf(item)));
  // bake.json first: without it, a simulation that is half deleted is baked again instead of being used
  const first = (item) => (item.path.endsWith("/bake.json") ? 0 : 1);
  return chosen.sort((a, b) => first(a) - first(b) || (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
}

export const groupOf = (item) => `${item.category}:${item.holder ?? ""}:${item.id ?? ""}`;

/** Last check before a batch leaves. Throws: it must never happen. */
export function guard(analysis, paths) {
  const may = new Set([...LEVELS.films, ...EXTRAS]);
  const categories = new Map(analysis.items.map((item) => [item.path, item.category]));
  for (const path of paths) {
    const [what] = path.startsWith(analysis.prefix) ? locate(path.slice(analysis.prefix.length)) : ["other"];
    if (!["frame", "out", "engine", "bake", "take"].includes(what) || !may.has(categories.get(path)))
      throw new Error(`Refused to delete ${path}: it is not something a cleanup may delete.`);
  }
  return paths;
}

/** {key: {usd, seconds}} per frame, from what the runs recorded: each run's price is shared between its frames by their time. */
export function framePrices(analysis, states) {
  const sums = { render: new Map(), other: new Map() };
  for (const run of analysis.runs) {
    const shots = plain(states[run.id]?.shots) ? states[run.id].shots : {};
    const rows = Object.entries(run.shots).map(([name, key]) => {
      const timings = plain(shots[name]?.timings) ? Object.values(shots[name].timings) : [];
      const seconds = timings.map((timing) => timing?.seconds).filter((value) => number(value) && value >= 0);
      return [key, seconds.length, seconds.reduce((a, b) => a + b, 0)];
    });
    const total = rows.reduce((sum, [, , seconds]) => sum + seconds, 0);
    if (!total || run.cost === null) continue;
    const table = sums[["render", "image"].includes(run.kind) ? "render" : "other"];
    for (const [key, count, seconds] of rows) {
      if (!count) continue;
      const row = table.get(key) ?? { frames: 0, seconds: 0, usd: 0 };
      table.set(key, { frames: row.frames + count, seconds: row.seconds + seconds, usd: row.usd + (run.cost * seconds) / total });
    }
  }
  const prices = {};
  for (const table of [sums.other, sums.render])
    for (const [key, row] of table) prices[key] = { usd: row.usd / row.frames, seconds: row.seconds / row.frames, frames: row.frames };
  return prices;
}

/** What it costs to render again the frames in `items`. Shots without a recorded time borrow the price of the same shot, else of the project. */
export function renderAgain(items, prices, categories = ["frames_current"]) {
  const mean = (rows) => (rows.length ? rows.reduce((sum, row) => sum + row.usd, 0) / rows.length : null);
  let usd = 0, frames = 0, guessed = 0, unknown = 0;
  for (const item of items) {
    if (item.what !== "frame" || !categories.includes(item.category)) continue;
    frames += 1;
    let price = prices[item.id]?.usd;
    if (price === undefined) {
      const same = Object.entries(prices).filter(([key]) => nameOf(key) === nameOf(item.id)).map(([, row]) => row);
      price = mean(same) ?? mean(Object.values(prices));
      if (price === null) unknown += 1;
      else guessed += 1;
    }
    usd += price ?? 0;
  }
  return { usd: unknown ? null : usd, frames, guessed };
}

export const total = (items) => items.reduce((sum, item) => sum + item.size, 0);
export function byCategory(items) {
  const sums = {};
  for (const item of items) {
    const name = item.category === "bake_kept" ? "bake" : CATEGORIES[item.category] ? item.category : "other";
    sums[name] ??= { files: 0, bytes: 0 };
    sums[name].files += 1;
    sums[name].bytes += item.size;
  }
  return sums;
}
