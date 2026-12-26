// Assets and songs, from the records and files that `hf scene assets` and `hf scene assets song` leave.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { filmOf, frontOf, heard, madeWords, readMakes, readScore, sceneOf } from "../js/makes.js";
import { readGlb } from "../js/mesh.js";
import { Project } from "../js/model.js";

const NOW = 1800000000;
const files = (paths) => paths.map((path) => ({ path: `film/${path}`, size: 10, hash: null, uploaded: NOW - 9000 }));
const take = (number, more = {}) => ({ take: number, seed: number, from: "lamp.jpg", place: "job", cost_usd: 0.02, run: "20270113-0900-lamp-aaaa", models: [{ id: "someone/model" }], facts: { faces: 100, bytes: 5, size: [1, 2, 3] }, ...more });
const lamp = { take: 2, takes: [take(2), take(1)], motion: { clips: [{ name: "walk", seconds: 1.2, loop: true }, "odd"], scene: ["lamp = 1"], why: "two legs" } };
const LAMP = ["assets/lamp/asset.json", "assets/lamp/lamp.glb", "assets/lamp/preview.jpg", "assets/lamp/takes/1/model.glb", "assets/lamp/takes/1/preview.jpg", "assets/lamp/takes/2/rigged.glb", "assets/lamp/takes/2/input.png"];
function made(paths, { assets = {}, songs = {}, metas = {} } = {}) {
  const project = new Project("film");
  project.setFiles(files([...paths, ...Object.keys(metas).map((id) => `runs/${id}/run.json`)]));
  Object.assign(project, { assets, songs, metas });
  project.compute(NOW);
  return project;
}

test("the chosen take is read from its own copy, the others from takes/", () => {
  const [asset] = made(LAMP, { assets: { lamp } }).makes, [first, second] = asset.takes;
  assert.deepEqual([asset.take, first.number, first.chosen, second.chosen], [second, 1, false, true]);
  assert.equal(second.file, "film/assets/lamp/lamp.glb");
  assert.equal(second.input, "film/assets/lamp/takes/2/input.png", "what has no copy is in its take");
  assert.equal(first.file, "film/assets/lamp/takes/1/model.glb");
  assert.deepEqual([first.strip, first.bytes, second.shape], [null, 10, [1, 2, 3]]);
  assert.deepEqual(asset.clips, [{ name: "walk", seconds: 1.2, loop: true }]);
});

test("after a cleanup of the other takes, they are listed without files", () => {
  const [asset] = made(LAMP.slice(0, 3), { assets: { lamp } }).makes;
  assert.deepEqual(asset.takes.map((one) => one.file), [null, "film/assets/lamp/lamp.glb"]);
});

test("a record that cannot be read, or says nonsense, does not break the page", () => {
  const nonsense = { take: "2", takes: [null, 3, { take: 1, models: "x", facts: [], settings: null, from: {}, made: 12, cost_usd: "1" }, { take: "../../x" }], motion: [], note: 1 };
  const { makes } = made(["assets/a/asset.json", "assets/b/asset.json", "audio/c/song.json"], { assets: { a: null, b: nonsense }, songs: { c: { takes: {}, take: NaN } } });
  assert.deepEqual(makes.map((make) => [make.name, make.broken, make.takes.length]), [["a", true, 0], ["b", false, 1], ["c", true, 0]]);
  assert.deepEqual([makes[1].take.from, makes[1].take.usd, makes[1].take.models], [null, null, []]);
  assert.deepEqual(readMakes("film", { assets: undefined, songs: [] }, new Map()), []);
});

test("a project of assets and songs only: its price is that of all its takes", () => {
  const run = (kind, cost_usd, status = "done") => ({ kind, launched: NOW - 8000, shots: {}, actual: { status, cost_usd } });
  const metas = { "20270113-0900-lamp-aaaa": run("asset", 0.05), "20270113-0910-lamp-bbbb": run("motion", 0.03), "20270113-0920-monday-cccc": run("song", 0.02, "failed") };
  const songs = { monday: { take: 1, takes: [take(1, { facts: { seconds: 20, words: 4, missing: [{ text: "a" }] } })] } };
  const project = made([...LAMP, "audio/monday/song.json", "audio/monday/song.flac"], { assets: { lamp }, songs, metas });
  assert.ok(project.onlyMakes);
  assert.equal(project.lead, null, "no film, no picture: nothing to put on the screen");
  assert.ok(Math.abs(project.resultCost - 0.1) < 1e-9 && Math.abs(project.spend.made - project.cost) < 1e-9);
  assert.equal(madeWords(project.makes), "1 asset and 1 song");
  assert.equal(heard(project.makes[1].take), "75% of the words");
  assert.ok(project.reel.made.bytes > 0 && project.reel.made.freed === 0, "a level never takes them");
});

test("the words of a song: when each is sung, and the ones that nobody heard", () => {
  const captions = {
    lines: [{ text: "no no , no" }, { text: "Go !" }],
    words: [{ text: "no", start: 1, end: 2, line: 0 }, { text: "no\u00a0,", start: 2, end: 3, line: 0 }, { text: "Go\u00a0!", start: 4, end: 5, line: 1 }],
    missing: [{ text: "no", line: 0 }], sections: [{ name: "Chorus", lines: [1] }, { name: "Empty", lines: [] }],
  };
  const score = readScore(captions, { beats: [0, 1, 2, "x", 3], downbeats: [0, 2], sections: [{ name: "chorus", start: 4 }, { name: 3 }] });
  assert.deepEqual(score.lines.map((line) => line.words.map((word) => [word.text, word.start, word.lost])), [[["no", 1, false], ["no\u00a0,", 2, false], ["no", null, true]], [["Go\u00a0!", 4, false]]]);
  assert.deepEqual(score.lines.map((line) => line.section), [null, "Chorus"]);
  assert.deepEqual([score.downbeats, score.beats, score.sections], [[0, 2], [1, 3], [{ name: "chorus", start: 4 }]]);
});

test("no captions, no beats, or anything else in their place: an empty score", () => {
  for (const odd of [null, [], "x", { words: 3, lines: [null, 4], sections: [null], missing: {}, beats: {}, downbeats: 1 }]) assert.deepEqual(readScore(odd, odd), { words: [], lines: [], beats: [], downbeats: [], sections: [] });
});

test("a preview is cut only when its size is that of a sheet", () => {
  assert.deepEqual(frontOf(1920, 1280), { x: 640, y: 0, side: 640 });
  for (const [width, height] of [[1280, 1280], [1920, 1080], [1921, 1280], [2520, 904], [0, 0]]) assert.equal(frontOf(width, height), null);
});

test("the lines to paste", () => {
  const [asset] = made(LAMP, { assets: { lamp } }).makes;
  assert.deepEqual(sceneOf(asset), ["lamp = 1"]);
  assert.deepEqual(sceneOf({ name: "2-red cats", scene: [] }), ['_2_red_cats = kit.asset.load(ctx.asset("2-red cats"), height=1)']);
  assert.equal(filmOf({ name: "monday", take: { captions: null } }).length, 3);
  assert.equal(filmOf({ name: "monday", take: { captions: "x" } }).at(-1), 'file = "audio/monday/captions.json"');
});

const boy = () => { const data = readFileSync(new URL("../../tests/studio/made/boy.glb", import.meta.url)); return data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength); };
/** The same file with other JSON */
function changed(change) {
  const buffer = boy(), length = new DataView(buffer).getUint32(12, true), gltf = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, length)));
  change(gltf);
  const text = new TextEncoder().encode(JSON.stringify(gltf)), size = Math.ceil(text.length / 4) * 4, result = new Uint8Array(20 + size + buffer.byteLength - 20 - length).fill(32);
  result.set(new Uint8Array(buffer, 0, 20));
  result.set(text, 20);
  result.set(new Uint8Array(buffer, 20 + length), 20 + size);
  new DataView(result.buffer).setUint32(12, size, true);
  return result.buffer;
}

test("a GLB: its mesh, its texture, its size", () => {
  const mesh = readGlb(boy());
  assert.equal(mesh.index.count % 3, 0);
  assert.equal(mesh.position.data.byteLength, mesh.position.count * 12);
  assert.deepEqual(mesh.images.map((image) => image?.type ?? null), ["image/jpeg", null, null]);
  assert.ok(mesh.max[1] > 0.8 && Math.abs(mesh.min[1]) < 0.01);
});

test("a mesh stands where its node says, and a chain without end stops", () => {
  assert.deepEqual(readGlb(changed((gltf) => { gltf.nodes = [{ mesh: 0, translation: [1, 2, 3] }]; })).matrix.slice(12), [1, 2, 3, 1]);
  const turned = readGlb(changed((gltf) => { gltf.nodes = [{ mesh: 0 }, { children: [0], scale: [2, 2, 2] }]; }));
  assert.deepEqual([turned.matrix[0], turned.matrix[5], turned.matrix[15]], [2, 2, 1]);
  readGlb(changed((gltf) => { gltf.nodes = [{ mesh: 0, children: [0] }]; }));
});

test("a broken or unknown GLB is refused in words, never read outside of the file", () => {
  const refused = (buffer, words) => assert.throws(() => readGlb(buffer), words);
  refused(new ArrayBuffer(40), /not a GLB/);
  refused(boy().slice(0, 300), /cut/);
  refused(boy().slice(0, 100000), /broken/);
  refused(changed((gltf) => { gltf.accessors[0].count = 1e6; }), /broken/);
  refused(changed((gltf) => { gltf.bufferViews[0].byteOffset = -8; }), /broken/);
  refused(changed((gltf) => { gltf.meshes[0].primitives.push(gltf.meshes[0].primitives[0]); }), /one mesh/);
  refused(changed((gltf) => { gltf.extensionsRequired = ["KHR_draco"]; }), /compressed/);
});
