// The listing, against a small imitation of the Hub: pages, sorted by path, a prefix that also finds the neighbours.
import assert from "node:assert/strict";
import test from "node:test";
import { Hub } from "../js/hub.js";

test("to show a file and to save it are two addresses", async () => {
  const asked = [];
  globalThis.fetch = async (address) => { asked.push(address); return Object.defineProperty(new Response("x"), "url", { value: `https://cdn.hf.co/${asked.length}` }); };
  const hub = new Hub({ token: "t" }, "me/box");
  assert.equal(await hub.url("p/a.png"), "https://cdn.hf.co/1");
  assert.equal(await hub.url("p/a.png", { download: true }), "https://cdn.hf.co/2");
  assert.equal(await hub.url("p/a.png"), "https://cdn.hf.co/1");
  hub.forget("p/a.png");
  assert.equal(await hub.url("p/a.png"), "https://cdn.hf.co/3");
  assert.deepEqual(asked.map((address) => address.endsWith("?download=true")), [false, true, false]);
});

function imitate(paths, page) {
  const calls = [];
  const sorted = [...paths].sort();
  globalThis.fetch = async (address, options) => {
    const url = new URL(address), [, prefix = ""] = decodeURIComponent(url.pathname).split("/tree");
    calls.push({ url, options });
    assert.notEqual(prefix, "/", "the Hub redirects this one without a CORS header");
    const start = prefix.slice(1), recursive = url.searchParams.get("recursive") !== "false";
    let rows = sorted.filter((path) => path.startsWith(start)).map((path) => ({ type: "file", path, size: 1, xetHash: path, uploadedAt: "2026-12-24T00:00:00Z" }));
    if (!recursive) {
      const folders = new Set(rows.map(({ path }) => path.slice(start.length).split("/")).filter((parts) => parts.length > 1).map(([name]) => start + name));
      rows = [...folders].map((path) => ({ type: "directory", path, uploadedAt: "2026-12-24T00:00:00Z" }));
    }
    const after = url.searchParams.get("cursor") ?? url.searchParams.get("startAfter") ?? "";
    rows = rows.filter(({ path }) => path > after);
    const more = rows.length > page;
    rows = rows.slice(0, page);
    return new Response(JSON.stringify(rows), { headers: more ? { Link: `<https://huggingface.co/x?cursor=${encodeURIComponent(rows.at(-1).path)}>; rel="next"` } : {} });
  };
  return calls;
}

const film = (name, shots, frames) => [`${name}/PROJECT.md`, ...["a", "a-1", "b", "c.d"].slice(0, shots).flatMap((shot) => Array.from({ length: frames }, (_, n) => `${name}/shots/${shot}/frames/${String(n + 1).padStart(4, "0")}.png`)),
  ...[1, 2, 3].flatMap((run) => [`${name}/runs/2026-${run}/run.json`, `${name}/runs/2026-${run}/out/film.mp4`])];

test("a large project is listed in ranges, each file once, without its neighbours", async () => {
  const mine = film("film", 4, 40);
  const calls = imitate([...mine, ...film("film-2", 3, 9), ...film("film2", 3, 9), "film.txt"], 7);
  const files = await new Hub({ token: "t" }, "me/box").files("film");
  assert.deepEqual(files.map((file) => file.path).sort(), mine.sort());
  assert.ok(calls.every(({ options }) => options.headers.Authorization === "Bearer t" && options.credentials === "omit"));
});

test("the root lists its folders, page after page", async () => {
  imitate(["a/x", "b/x", "c/x", "d/x", "e/x", "loose.txt"], 2);
  const folders = await new Hub({ token: "t" }, "me/box").folders();
  assert.deepEqual(folders.map((one) => one.path), ["a", "b", "c", "d", "e"]);
});

test("a deletion sends one line per file, and only deletions", async () => {
  let sent;
  globalThis.fetch = async (url, options) => { sent = { url, ...options }; return new Response(JSON.stringify({ success: true, failed: [{ path: "p/2" }] })); };
  assert.deepEqual(await new Hub({ token: "read" }, "me/box").remove(["p/1", "p/2"], "write"), ["p/2"]);
  assert.equal(sent.headers.Authorization, "Bearer write");
  assert.deepEqual(sent.body.trim().split("\n").map((line) => JSON.parse(line)), [{ type: "deleteFile", path: "p/1" }, { type: "deleteFile", path: "p/2" }]);
});

test("jobs from before the tool changed its name are found", async () => {
  const jobs = [{ id: "1", labels: { "hf-scene": "1" } }, { id: "2", labels: { "hf-blender": "1" } }]; // old name
  globalThis.fetch = async (address) => {
    const [label] = new URL(address).searchParams.get("label").split("=");
    return new Response(JSON.stringify(jobs.filter((job) => job.labels[label])));
  };
  const hub = new Hub({ token: "t", user: { name: "me", orgs: [] } }, "me/box");
  assert.deepEqual((await hub.jobs("t")).map((job) => [job.id, job.namespace]), [["1", "me"], ["2", "me"]]);
});
