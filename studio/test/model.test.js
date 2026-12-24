// The two prices of a project: the film as it is now, and all that was spent.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { Demo } from "../js/demo.js";
import { Library } from "../js/library.js";
import { Project } from "../js/model.js";

globalThis.CustomEvent ??= class extends Event {};
const near = (a, b, message) => assert.ok(Math.abs(a - b) < 1e-6, `${message ?? ""} ${a} is not ${b}`);
const NOW = Date.parse("2026-12-24T12:00:00Z") / 1000;

/** runs: [slug, usd, {shot: version}, {shot: frames rendered}, reused, {status, kind}] */
function film(runs, { deleted = false } = {}) {
  const project = new Project("film"), files = [];
  const add = (path, size = 10) => files.push({ path: `film/${path}`, size, hash: path, uploaded: NOW - 40000 });
  runs.forEach(([slug, usd, shots, rendered, reused, { status = "done", kind = "render" } = {}], index) => {
    const id = `20261224-0${index}00-${slug}-000${index}`, keys = Object.fromEntries(Object.entries(shots).map(([name, version]) => [name, `${name}-0000000${version}`]));
    const all = Object.values(rendered).reduce((a, b) => a + b, 0);
    for (const file of ["run.json", "state.json"]) add(`runs/${id}/${file}`);
    if (kind === "render" && status === "done") add(`runs/${id}/out/film.mp4`);
    if (!deleted) for (const [name, n] of Object.entries(rendered)) for (let frame = 1; frame <= n; frame += 1) add(`shots/${keys[name]}/frames/${String(frame + (index ? 100 : 0)).padStart(4, "0")}.png`);
    project.metas[id] = { run: id, project: "film", kind, launched: NOW - 40000 + index, shots: keys, fleet: [], actual: { status, cost_usd: usd, frames_rendered: all, frames_reused: reused, result: { video: "film.mp4", seconds: 4 } } };
    project.states[id] = { status, stage: "done", shots: Object.fromEntries(Object.keys(shots).map((name) => [name, { info: { engine: "CYCLES", frames: [1, 500] }, timings: Object.fromEntries(Array.from({ length: rendered[name] ?? 0 }, (_, n) => [n + 1, { seconds: 2 }])) }])) };
  });
  project.setFiles(files);
  project.compute(NOW, new Set());
  return project;
}
const total = (project) => Object.values(project.spend).reduce((a, b) => a + b, 0);

test("made in one run: the film costs that run, its finishing included", () => {
  const project = film([["still", 0.1, { a: 7 }, { a: 1 }, 0, { kind: "still" }], ["film", 2, { a: 1, b: 1 }, { a: 10, b: 10 }, 0]]);
  near(project.filmCost, 2);
  near(project.cost, 2.1);
});

test("one shot made again: its new frames, the others where they were made, and not the replaced ones", () => {
  const project = film([["film", 2, { a: 1, b: 1 }, { a: 10, b: 10 }, 0], ["film", 3, { a: 1, b: 2 }, { b: 10 }, 10]]);
  near(project.filmCost, 1 + 3);
  near(project.spend.earlier, 1);
  near(total(project), 5);
});

test("a last run that only changes a text adds its own price, once", () => {
  const project = film([["film", 2, { a: 1 }, { a: 10 }, 0], ["film", 0.06, { a: 1 }, {}, 10]]);
  near(project.filmCost, 2.06);
  near(total(project), 2.06);
});

test("deleting the frames does not change the price of the film", () => {
  const runs = [["film", 2, { a: 1, b: 1 }, { a: 10, b: 10 }, 0], ["film", 3, { a: 1, b: 2 }, { b: 10 }, 10]];
  near(film(runs, { deleted: true }).filmCost, film(runs).filmCost);
});

test("frames saved from a run that failed count in the film, and the total stays the total", () => {
  const project = film([["film", 1, { a: 1, b: 1 }, { a: 10 }, 0, { status: "failed" }], ["film", 0.5, { a: 1, b: 1 }, { b: 10 }, 10]]);
  near(project.filmCost, 1.5);
  near(project.spend.failed, 0);
  near(total(project), 1.5);
});

test("a missing record is said, never counted as zero", () => {
  assert.equal(film([["film", null, { a: 1 }, { a: 10 }, 0]]).filmCost, null);
  const partial = film([["film", null, { a: 1, b: 1 }, { a: 10, b: 10 }, 0], ["film", 3, { a: 1, b: 2 }, { b: 10 }, 10]]);
  assert.equal(partial.filmCost, null);
  near(partial.spend.renders, 3);
  assert.equal(film([["still", 0.1, { a: 1 }, { a: 1 }, 0, { kind: "still" }]]).filmCost, null);
});

test("the demo says what the published records say", async () => {
  const data = readFileSync(new URL("../demo/data.json", import.meta.url), "utf8");
  globalThis.fetch = async () => new Response(data);
  const library = new Library(new Demo());
  await library.load();
  const cost = (name) => library.projects.get(name).filmCost;
  near(cost("space-museum"), 0.92);
  near(cost("how-it-works"), (0.1833 * (162 + 144 + 198)) / 1170 + 0.0917 + 0.1375 + 0.0633, "whole film, then one shot, three shots, a text:");
  assert.equal(cost("space-museum-4k"), null);
  for (const project of library.list) {
    near(total(project), project.cost, project.name);
    if (!project.live.length) near(project.cost, project.runs.reduce((sum, run) => sum + run.cost, 0) + Object.values(project.bakes).reduce((sum, bake) => sum + bake.cost_usd, 0), project.name);
    assert.ok(project.filmCost === null || project.filmCost <= project.cost + 1e-9);
  }
});
