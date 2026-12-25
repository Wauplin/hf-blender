// The sample data of this folder, and what the public page may hold.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { Library } from "../../studio/js/library.js";
import { Hub } from "./hub.js";

const near = (a, b, message) => assert.ok(Math.abs(a - b) < 1e-6, `${message ?? ""} ${a} is not ${b}`);
const total = (project) => Object.values(project.spend).reduce((a, b) => a + b, 0);
globalThis.CustomEvent ??= class extends Event {};
const read = (path) => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");

test("the sample data says what the published records say", async () => {
  const data = readFileSync(new URL("./data.json", import.meta.url), "utf8");
  globalThis.fetch = async () => new Response(data);
  const library = new Library(new Hub(null, "you/blender-projects"));
  await library.load();
  const cost = (name) => library.projects.get(name).filmCost;
  near(cost("space-museum"), 0.92);
  near(cost("how-it-works"), (0.1833 * (162 + 144 + 198)) / 1170 + 0.0917 + 0.1375 + 0.0633, "whole film, then one shot, three shots, a text:");
  assert.equal(cost("space-museum-4k"), null);
  const pictures = (name) => library.projects.get(name).pictures.length;
  assert.deepEqual([pictures("table-lamp"), pictures("space-museum"), pictures("paper-plane")], [14, 2, 0]);
  assert.equal(library.projects.get("table-lamp").films.length, 0);
  for (const project of library.list) {
    near(total(project), project.cost, project.name);
    if (!project.live.length) near(project.cost, project.runs.reduce((sum, run) => sum + run.cost, 0) + Object.values(project.bakes).reduce((sum, bake) => sum + bake.cost_usd, 0), project.name);
    assert.ok(project.filmCost === null || project.filmCost <= project.cost + 1e-9);
  }
});

test("no sample data in what is deployed: all of studio/, and nothing else", () => {
  const root = fileURLToPath(new URL("../../studio/", import.meta.url));
  const files = readdirSync(root, { recursive: true, withFileTypes: true }).filter((file) => file.isFile()).map((file) => path.relative(root, path.join(file.parentPath, file.name)));
  const known = /^(README|DESIGN)\.md$|^(index|callback)\.html$|^style\.css$|^favicon\.svg$|^package\.json$|^(js|test)\/[\w.-]+\.js$|^fonts\/(OFL\.txt|archivo\.woff2)$|^icons\/[\w-]+\.svg$|^badges\/sign-in-with-huggingface-(xl|lg)(-dark)?\.svg$/;
  assert.deepEqual(files.filter((file) => !known.test(file)), [], "a new kind of file: is it for everybody? Then add it here");
  const names = JSON.parse(read("tests/studio/data.json")).projects.map((project) => project.name).filter((name) => name !== "paper-plane"); // that film is on the landing page
  for (const file of files.filter((one) => /^js\/|\.html$/.test(one))) {
    const text = read(`studio/${file}`);
    for (const word of [...names, "demo", "./sample", "tests/studio/data"]) assert.ok(!text.toLowerCase().includes(word), `${file} says ${word}`);
  }
  for (const file of [".github/workflows/studio.yml", "studio/README.md"]) {
    const uploads = read(file).match(/hf upload [^\n`]*/g);
    assert.ok(uploads?.length, `${file} says how to deploy`);
    for (const line of uploads) assert.match(line, /^hf upload \S+ \.\/studio \. --type space --delete "\*"/, file);
  }
});
