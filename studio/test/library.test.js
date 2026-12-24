// The cleaning itself, on an imitation of a bucket: what the preview did not show stays, a failure can be resumed.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fingerprint, Library } from "../js/library.js";
import { select } from "../js/plan.js";

globalThis.CustomEvent ??= class extends Event {};
const one = JSON.parse(readFileSync(new URL("../../tests/cleanup_cases.json", import.meta.url))).cases[0];
const name = one.files[0].split("/")[0], late = Date.now() / 1000 - 86400;

async function open() {
  const files = new Map(one.files.map((line) => { const [path, size] = line.split("|"); return [path, { path, size: Number(size), hash: `h-${path}`, uploaded: late }]; }));
  const source = {
    bucket: "me/box", files: async (project) => [...files.values()].filter((file) => file.path.startsWith(`${project}/`)),
    folders: async () => [{ path: name, uploaded: late }], info: async () => ({ private: true }), broken: 0, sent: [],
    json: async ({ path }) => { const [, folder, id, file] = path.split("/"); return (folder === "bakes" ? one.bakes : file === "run.json" ? one.runs : one.states)?.[id] ?? null; },
    remove: async (paths) => { if (source.broken) throw new Error("cut"); source.sent.push(...paths); for (const path of paths) files.delete(path); return []; },
  };
  const library = new Library(source);
  await library.load();
  const project = library.projects.get(name);
  const plan = select(project.analysis, "films"), seen = new Map(plan.map((item) => [item.path, fingerprint(project.byPath.get(item.path))]));
  return { library, project, source, files, plan, clean: (signal = new AbortController().signal) => library.clean([{ project, level: "films", extras: [], keep: new Set(), seen }], "t", () => {}, signal) };
}

test("a file that changed since the preview stays, and a new one too", async () => {
  const { files, plan, clean, source } = await open();
  assert.ok(plan.length > 3);
  const changed = plan[0].path, added = plan[1].path.replace(/[^/]+$/, "9999.new.png");
  files.set(changed, { ...files.get(changed), hash: "another" });
  files.set(added, { path: added, size: 5, hash: "new", uploaded: late });
  const [row] = await clean();
  assert.equal(row.state, "done");
  assert.deepEqual([...source.sent].sort(), plan.slice(1).map((item) => item.path).sort());
  assert.ok(files.has(changed) && files.has(added));
});

test("a file written a moment ago refuses the whole project", async () => {
  const { files, plan, clean, source } = await open();
  files.set(plan[0].path, { ...files.get(plan[0].path), uploaded: Date.now() / 1000 });
  const [row] = await clean();
  assert.equal(row.state, "nothing deleted");
  assert.deepEqual(source.sent, []);
});

test("after a failure, the same choice finishes the work", async () => {
  const { source, plan, clean, files } = await open();
  source.broken = 1;
  assert.deepEqual((({ state, left }) => ({ state, left }))((await clean())[0]), { state: "nothing deleted", left: plan.length });
  source.broken = 0;
  assert.equal((await clean())[0].state, "done");
  assert.ok(plan.every((item) => !files.has(item.path)));
});

test("stopped before it starts, it deletes nothing", async () => {
  const { source, clean } = await open();
  const stop = new AbortController();
  stop.abort();
  assert.equal((await clean(stop.signal))[0].state, "not started");
  assert.deepEqual(source.sent, []);
});
