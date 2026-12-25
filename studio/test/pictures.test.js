// Finished pictures: what belongs together, what counts, what they cost. The rules of deletion are in tests/cleanup_cases.json.
import assert from "node:assert/strict";
import test from "node:test";
import { height, progressOf, Project } from "../js/model.js";
import { coverOf, scenesOf, shapeOf, sizesOf } from "../js/pictures.js";

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} is not ${b}`);
const NOW = Date.parse("2026-12-24T12:00:00Z") / 1000;
const SIZES = { "16:9": [3840, 2160], square: [2160, 2160], a3: [3508, 4961], story: [2160, 3840] };

/** A row of `actual.result.images`: "can-lemon", "a3" -> can-lemon-a3.png, with the parameter flavour=lemon */
const row = (name, size, more = {}) => {
  const full = size ? `${name}-${size.replace(":", "x")}` : name, [width, height_] = SIZES[size] ?? [1000, 1000];
  return { name: full, file: `${full}.png`, preview: `previews/${full}.webp`, width, height: height_, size, dpi: size === "a3" ? 300 : null, format: "png", camera: "Front", frame: 1, params: { flavour: name.split("-")[1] }, source: "scenes/can.py", engine: "CYCLES", ...more };
};
/** runs: [kind, usd, rows, {status, rendered}], ten seconds of GPU for each picture that the run rendered */
function make(runs, extra = {}) {
  const project = new Project("ad"), files = [];
  const add = (path) => files.push({ path: `ad/${path}`, size: 10, hash: path, uploaded: NOW - 40000 });
  runs.forEach(([kind, usd, rows, { status = "done", old = [] } = {}], index) => {
    const id = `20261224-0${index}00-can-000${index}`, shots = Object.fromEntries(rows.map(({ name }) => [name, `${name}-0000000${old.includes(name) ? index - 1 : index}`]));
    const images = rows.map((one) => ({ ...one, shot: shots[one.name] }));
    for (const file of ["run.json", "state.json", ...(status === "done" ? images.flatMap((one) => [`out/${one.file}`, `out/${one.preview}`]) : [])]) add(`runs/${id}/${file}`);
    for (const key of Object.values(shots)) add(`shots/${key}/frames/0001.png`);
    project.metas[id] = { run: id, kind, launched: NOW - 30000 + index, shots, fleet: [], command: "hf blender image can.py", actual: status && { status, cost_usd: usd, frames_rendered: rows.length - old.length, frames_reused: old.length, result: { images } } };
    project.states[id] = { status, stage: "rendering", frames: { done: 1, total: rows.length, known: true }, times: { updated: NOW }, shots: Object.fromEntries(rows.map(({ name }, place) => [name, { info: { engine: "CYCLES" }, timings: old.includes(name) || (!status && place) ? {} : { 1: { seconds: 10 } } }])) };
  });
  Object.assign(project.metas, extra.metas);
  project.setFiles([...files, ...(extra.files ?? []).map((path) => ({ path: `ad/${path}`, size: 10, hash: path, uploaded: NOW - 40000 }))]);
  project.compute(NOW, null);
  return project;
}
const total = (project) => Object.values(project.spend).reduce((a, b) => a + b, 0);
const names = (pictures) => pictures.map((one) => one.name);

test("the last version of each name is the picture, the others are its versions, and the order does not move", () => {
  const project = make([["image", 2, [row("can-lemon", "16:9"), row("can-lime", "16:9")]], ["image", 1, [row("can-lemon", "16:9")]]]);
  assert.deepEqual(names(project.pictures), ["can-lemon-16x9", "can-lime-16x9"]);
  assert.deepEqual(project.pictures.map((one) => one.versions.length), [2, 1]);
  assert.match(project.pictures[0].path, /-0001\/out\/can-lemon-16x9\.png$/);
  assert.equal(project.films.length, 0, "never counted as a film");
  assert.equal(project.lead.kind, "image");
  near(project.pictureCost, 2);
  near(project.spend.earlier, 1);
  near(total(project), 3);
});

test("a run that only finishes pictures again adds its own price, once", () => {
  const rows = [row("can-lemon", "16:9")];
  const project = make([["image", 2, rows], ["image", 0.01, rows, { old: ["can-lemon-16x9"] }]]);
  near(project.pictureCost, 2.01);
  near(total(project), 2.01);
});

test("a price that is missing is said", () => {
  const project = make([["image", null, [row("can-lemon", "a3")]]]);
  assert.equal(project.pictureCost, null);
  assert.equal(project.resultCost, null);
});

test("sizes of a take are one line, takes are named by what differs", () => {
  const rows = ["lemon", "lime"].flatMap((name) => ["16:9", "a3"].map((size) => row(`can-${name}`, size)));
  const project = make([["image", 1, [...rows, row("can-lemon-top", null, { camera: "Top" }), row("can-lime-cutout", null, { transparent: true, params: { flavour: "lime" } })]]]);
  const [scene] = scenesOf(project.pictures);
  assert.equal(scene.name, "can");
  assert.deepEqual(scene.takes.map((take) => [take.label, take.pictures.length]), [["lemon", 2], ["lime", 2], ["lemon, Top", 1], ["lime, cut-out", 1]]);
  assert.equal(sizesOf(project.pictures), 2);
});

test("cameras name the takes when nothing else does; one picture has the name of its scene", () => {
  const seen = (cameras) => scenesOf(make([["image", 1, cameras.map((camera) => row(`can-${camera.toLowerCase()}`, null, { camera, params: {} }))]]).pictures)[0].takes.map((take) => take.label);
  assert.deepEqual(seen(["Front", "Side", "Top"]), ["Front", "Side", "Top"]);
  assert.deepEqual(seen(["Front"]), ["can"]);
});

test("the words of a size", () => {
  const { pictures } = make([["image", 1, [row("can-lemon", "a3"), row("can-lemon", "story"), row("can-lemon", null), { ...row("can-lemon", "4k"), size: "a3-wide", dpi: 300 }]]]);
  assert.deepEqual(pictures.map(shapeOf), ["A3, 300 dpi", "Story", "1000 × 1000", "A3 wide, 300 dpi"]);
});

test("the cover: three takes side by side, each in its tallest shape; one alone lies down", () => {
  const rows = ["lemon", "lime", "peach"].flatMap((name) => ["16:9", "a3", "story"].map((size) => row(`can-${name}`, size)));
  assert.deepEqual(names(coverOf(make([["image", 1, rows]]).pictures)), ["can-lemon-story", "can-lime-story", "can-peach-story"]);
  assert.deepEqual(names(coverOf(make([["image", 1, rows.slice(0, 3)]]).pictures)), ["can-lemon-16x9"]);
});

test("a draft is never a picture; it is newer until each of its pictures is made for good", () => {
  const rows = [row("can-lemon", "16:9"), row("can-lime", "16:9")];
  const alone = make([["draft", 0.1, rows]]);
  assert.deepEqual([alone.pictures.length, alone.pictureDraft.images.length, alone.pictureCost, alone.spend.tests], [0, 2, null, 0.1]);
  assert.ok(make([["draft", 0.1, rows], ["image", 1, rows.slice(0, 1)]]).pictureDraft);
  assert.equal(make([["draft", 0.1, rows], ["image", 1, rows]]).pictureDraft, null);
});

test("an EXR keeps its preview, and is not shown at full size", () => {
  const [picture] = make([["image", 1, [{ ...row("can-lemon", null), file: "can-lemon.exr", format: "exr", color_depth: 16 }]]]).pictures;
  assert.deepEqual([picture.shown, picture.format, picture.depth, picture.small.split("/out/")[1]], [false, "EXR", 16, "previews/can-lemon.webp"]);
});

test("finished files are not among the stills, and the number of stills is not a list of pictures", () => {
  const id = "20261224-0900-still-0009";
  const project = make([["image", 1, [row("can-lemon", "16:9")]]], { metas: { [id]: { kind: "still", launched: NOW - 100, shots: { can: "can-00000009" }, actual: { status: "done", cost_usd: 0, result: { images: 1 } } } }, files: [`runs/${id}/run.json`, `runs/${id}/out/can-0001.jpg`] });
  assert.deepEqual(project.gallery().map((item) => item.path.split("/").pop()), ["can-0001.jpg"]);
  assert.deepEqual([project.pictures.length, project.runs[0].images.length], [1, 0]);
});

test("a live run counts pictures and says which are done", () => {
  const [run] = make([["image", null, [row("can-lemon", "16:9"), row("can-lime", "16:9")], { status: null }]]).live;
  assert.equal(progressOf(run), "1 of 2 pictures");
  assert.deepEqual(run.making, [{ name: "can-lemon-16x9", done: true }, { name: "can-lime-16x9", done: false }]);
});

test("what a run of pictures says of its size", () => {
  const { runs } = make([["image", 1, [row("can-lemon", "16:9"), row("can-lemon", "a3")]], ["image", 1, [row("can-lime", "16:9")]]]);
  assert.deepEqual(runs.map(height), ["3840 × 2160", "2 sizes"]);
});

test("the names of sizes are shown as they are asked", () => {
  const said = (size, dpi = null) => shapeOf(make([["image", 1, [{ ...row("can-lemon", null), size, dpi }]]]).pictures[0]);
  assert.deepEqual([said("16x9"), said("2-35x1"), said("a1-150dpi", 150), said("a3-wide", 300), said("1200x630")], ["16:9", "2.35:1", "A1, 150 dpi", "A3 wide, 300 dpi", "1000 × 1000"]);
});
