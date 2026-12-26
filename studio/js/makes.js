// Assets and songs of a project, from their files and records. Pure: no network, no DOM.
// Agents wrote these records: a value of another kind than expected counts as missing.
import { MAKES } from "./plan.js";

const plain = (value) => (value !== null && typeof value === "object" && !Array.isArray(value) ? value : {});
const list = (value) => (Array.isArray(value) ? value : []);
const finite = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);
const text = (value) => (typeof value === "string" && value.trim() ? value : null);
const texts = (value) => list(value).filter((one) => text(one));

/** [{kind, name, folder, takes, take, warnings, broken}], assets first, by name. `records`: {assets: {name: asset.json}, songs: {name: song.json}} */
export function readMakes(project, records, byPath) {
  const read = (kind, top, table) => Object.entries(table).map(([name, record]) => (kind === "asset" ? asset : song)(name, `${project}/${top}/${name}/`, plain(record), byPath));
  const all = [...read("asset", "assets", plain(records.assets)), ...read("song", "audio", plain(records.songs))];
  return all.map((make) => ({ ...make, broken: !make.takes.length })).sort((a, b) => (a.kind < b.kind ? -1 : a.kind > b.kind ? 1 : a.name < b.name ? -1 : 1));
}

function takesOf(record) {
  const chosen = finite(record.take);
  return list(record.takes).map(plain).filter((one) => Number.isInteger(one.take)).sort((a, b) => a.take - b.take).map((one) => ({
    number: one.take, chosen: one.take === chosen, seed: finite(one.seed), from: text(one.from), preset: text(one.preset), place: text(one.place), hardware: text(one.hardware),
    gpuSeconds: finite(one.gpu_seconds), usd: finite(one.cost_usd), run: text(one.run), made: Date.parse(text(one.made) ?? "") / 1000 || null,
    models: list(one.models).map((model) => text(plain(model).id)).filter(Boolean), settings: plain(one.settings), facts: plain(one.facts),
  }));
}

/** The chosen take has its own copy one level up. The others are in takes/<n>/, until a cleanup. */
const finder = (folder, byPath, take) => (above, ...inside) => {
  const places = [...(take.chosen ? [above] : []), ...inside.map((name) => `takes/${take.number}/${name}`)].map((name) => folder + name);
  return places.find((path) => byPath.get(path)?.size > 0) ?? null;
};

function asset(name, folder, record, byPath) {
  const motion = plain(record.motion);
  const takes = takesOf(record).map((take) => {
    const { facts } = take, find = finder(folder, byPath, take), file = find(`${name}.glb`, "rigged.glb", "model.glb"), size = list(facts.size).map(finite);
    return {
      ...take, file, bytes: byPath.get(file)?.size ?? finite(facts.bytes), faces: finite(facts.faces), front: finite(facts.front) ?? 0,
      shape: size.length === 3 && size.every((side) => side !== null) ? size : null, warnings: texts(facts.warnings),
      sides: find("preview.jpg", "preview.jpg"), strip: find("motion.jpg", "motion.jpg"), input: find("input.png", "input.png"),
    };
  });
  const clips = list(motion.clips).map(plain).filter((clip) => text(clip.name)).map((clip) => ({ name: clip.name, seconds: finite(clip.seconds), loop: clip.loop === true }));
  return {
    kind: "asset", name, folder, takes, take: takes.find((take) => take.chosen) ?? takes[0] ?? null,
    clips, why: text(motion.why), scene: texts(motion.scene), warnings: texts(motion.warnings),
  };
}

function song(name, folder, record, byPath) {
  const takes = takesOf(record).map((take) => {
    const { facts } = take, find = finder(folder, byPath, take), file = find("song.flac", "song.flac"), words = finite(facts.words) ?? 0;
    return {
      ...take, file, bytes: byPath.get(file)?.size ?? null, beats: find("beats.json", "beats.json"), captions: find("captions.json", "captions.json"),
      seconds: finite(facts.seconds), bpm: finite(facts.bpm), asked: finite(facts.asked_bpm), words, missing: list(facts.missing).length, warnings: texts(facts.warnings),
      style: text(take.settings.style) ?? take.from,
    };
  });
  return { kind: "song", name, folder, takes, take: takes.find((take) => take.chosen) ?? takes[0] ?? null, warnings: [] };
}

const many = (number, word) => `${number} ${word}${number === 1 ? "" : "s"}`;
/** "3 assets and 1 song" */
export const madeWords = (makes) => ["asset", "song"].map((kind) => [makes.filter((make) => make.kind === kind).length, kind]).filter(([number]) => number).map(([number, kind]) => many(number, kind)).join(" and ");

/** What the runs that made them cost. A Space, where some were made until December 2026, left no run and no price. */
export const priceOfMakes = (runs) => runs.filter((run) => MAKES.has(run.kind)).reduce((sum, run) => sum + (run.cost ?? 0), 0);

/** "every word", "94% of the words" */
export const heard = (take) => (!take.words ? null : !take.missing ? "every word" : `${Math.floor((100 * (take.words - take.missing)) / take.words)}% of the words`);

/** What one hears, in time. captions: captions.json, or null when nobody sings; beats: beats.json. */
export function readScore(captions, beats) {
  const timed = list(plain(captions).words).map(plain).filter((word) => text(word.text) && finite(word.start) !== null && finite(word.end) !== null)
    .map(({ text: said, start, end, line }) => ({ text: said, start, end, line })).sort((a, b) => a.start - b.start);
  const lost = list(plain(captions).missing).map(plain).filter((word) => text(word.text)), names = new Map();
  for (const section of list(plain(captions).sections).map(plain)) if (text(section.name) && list(section.lines).length) names.set(section.lines[0], section.name);
  const lines = list(plain(captions).lines).map((line, index) => {
    const left = timed.filter((word) => word.line === index), gone = lost.filter((word) => word.line === index).map((word) => word.text), words = [];
    for (const token of (text(plain(line).text) ?? "").split(/\s+/).filter(Boolean)) {
      if (words.length && !/[\p{L}\p{N}_]/u.test(token)) { words.at(-1).text += `\u00a0${token}`; continue; } // a lone "?" belongs to the word before
      const same = (word) => word === token || word.startsWith(`${token}\u00a0`);
      const at = left.length && same(left[0].text) ? left.shift() : null, missed = at ? -1 : gone.findIndex(same);
      if (missed >= 0) gone.splice(missed, 1);
      words.push({ text: token, start: at?.start ?? null, end: at?.end ?? null, lost: missed >= 0 });
    }
    return { section: names.get(index) ?? null, words };
  }).filter((line) => line.words.length);
  const grid = plain(beats), ticks = list(grid.beats).filter((time) => finite(time) !== null), strong = new Set(list(grid.downbeats));
  return {
    words: timed, lines, beats: ticks.filter((_, index) => !strong.has(index)), downbeats: ticks.filter((_, index) => strong.has(index)),
    sections: list(grid.sections).map(plain).filter((section) => text(section.name) && finite(section.start) !== null).map(({ name, start }) => ({ name, start })),
  };
}

/** Where the asset is seen from the front in its preview. A sheet has two lines of three squares: its size says so. Else null: show it whole. */
export const frontOf = (width, height) => (width > 0 && width * 2 === height * 3 && width % 3 === 0 ? { x: width / 3, y: 0, side: width / 3 } : null);

/** The lines for a scene that moves nothing yet */
export const sceneOf = (make) => (make.scene.length ? make.scene : [`${make.name.replace(/^(?=\d)|\W/g, "_")} = kit.asset.load(ctx.asset("${make.name}"), height=1)`]);
export const filmOf = (make) => [`[audio]`, `file = "audio/${make.name}/song.flac"`, `beats = "audio/${make.name}/beats.json"`, ...(make.take?.captions ? ["", "[captions]", `file = "audio/${make.name}/captions.json"`] : [])];
