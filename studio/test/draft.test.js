// Drafts: easy to find, never counted as a film, deleted only as tests are. And what else came with them.
import assert from "node:assert/strict";
import test from "node:test";
import { Library } from "../js/library.js";
import { Project } from "../js/model.js";
import { EXTRAS, guard, select } from "../js/plan.js";

globalThis.CustomEvent ??= class extends Event {};
const NOW = Date.parse("2026-12-24T12:00:00Z") / 1000;

/** runs: [slug, kind, status, files in out/]. Every run shows the shots a and b, with one frame each of its own. */
function make(runs, extra = [], now = NOW) {
  const project = new Project("film"), files = extra.map((path) => ({ path: `film/${path}`, size: 10, hash: path, uploaded: now - 40000 }));
  const add = (path) => files.push({ path: `film/${path}`, size: 10, hash: path, uploaded: now - 40000 });
  const ids = runs.map(([slug, kind, status, out], index) => {
    const id = `20261224-0${index}00-${slug}-000${index}`, shots = { b: `b-0000000${index}`, a: `a-0000000${index}` };
    for (const file of ["run.json", "state.json", ...out.map((name) => `out/${name}`)]) add(`runs/${id}/${file}`);
    for (const key of Object.values(shots)) add(`shots/${key}/frames/0001.png`);
    project.metas[id] = { run: id, project: "film", kind, launched: now - 30000 + index, shots, fleet: [], actual: status && { status, cost_usd: 1, result: { video: "film.mp4", seconds: 4 } } };
    project.states[id] = { status, stage: "rendering", shots: {}, times: { updated: now } };
    return id;
  });
  project.setFiles(files);
  project.compute(now, null);
  return { project, ids };
}
const paths = (items) => items.map((item) => item.path);

test("a draft alone is what you see first, and no film is counted", () => {
  const { project, ids } = make([["draft", "draft", "done", ["film.mp4", "poster.jpg"]], ["still", "still", "done", ["a.jpg"]]]);
  assert.equal(project.films.length, 0);
  assert.equal(project.versions.length, 0);
  assert.equal(project.filmCost, null);
  assert.deepEqual([project.lead.id, project.lead.draft, project.ahead.id], [ids[0], true, ids[0]]);
  assert.equal(project.spend.tests, 2);
  assert.deepEqual(select(project.analysis, "films"), [], "no film yet: the draft stays");
});

test("beside a film: the film leads, a newer draft is said, an older one is not", () => {
  const newer = make([["film", "render", "done", ["film.mp4"]], ["draft", "draft", "done", ["film.mp4"]]]);
  assert.deepEqual([newer.project.lead.id, newer.project.ahead.id, newer.project.films.length], [newer.ids[0], newer.ids[1], 1]);
  const older = make([["draft", "draft", "done", ["film.mp4"]], ["film", "render", "done", ["film.mp4"]]]);
  assert.deepEqual([older.project.lead.id, older.project.ahead, older.project.drafts.length], [older.ids[1], null, 1]);
});

test("the draft stays on screen while the film renders, with the shots that arrive in the order of the film", () => {
  const { project, ids } = make([["draft", "draft", "done", ["film.mp4"]], ["film", "render", null, ["shots/a.mp4", "shots/b.mp4"]]]);
  assert.equal(project.live[0].id, ids[1]);
  assert.equal(project.lead.id, ids[0]);
  assert.deepEqual(project.live[0].videos, [], "a shot is not the film");
  assert.deepEqual(project.live[0].clips.map((clip) => clip.shot).sort(), ["a", "b"]);
});

test("the shots of a finished film are not formats of it", () => {
  const { project } = make([["film", "render", "done", ["film.mp4", "film-9x16.mp4", "shots/a.mp4", "detail/film.mp4"]]]);
  assert.deepEqual(project.lead.videos.map((video) => video.path.split("/out/")[1]).sort(), ["detail/film.mp4", "film-9x16.mp4", "film.mp4"]);
  assert.equal(project.gallery().some((item) => item.path.includes("/shots/a.mp4")), false);
});

test("once the run of a draft is cleaned, its copy in latest/ can be watched", () => {
  const { project } = make([["film", "render", "done", ["film.mp4"]]], ["latest/draft.mp4"]);
  assert.equal(project.drafts[0].videos[0].path, "film/latest/draft.mp4");
  assert.equal(project.films.length, 1);
});

test("latest/ and source/ are never offered for deletion, a draft goes with the tests", () => {
  const kept = ["latest/draft.mp4", "latest/film.mp4", "latest/stills/a.jpg", "source/film.toml", "source/shots/a.py"];
  const { project, ids } = make([["draft", "draft", "done", ["film.mp4"]], ["film", "render", "done", ["film.mp4"]]], kept);
  const chosen = paths(select(project.analysis, "films", EXTRAS));
  for (const path of kept) {
    assert.ok(!chosen.includes(`film/${path}`));
    assert.throws(() => guard(project.analysis, [`film/${path}`]));
  }
  assert.ok(paths(select(project.analysis, "tidy")).includes(`film/runs/${ids[0]}/out/film.mp4`));
  assert.deepEqual(project.sources().map((file) => file.path).filter((path) => path.startsWith("film/source/")), ["film/source/film.toml", "film/source/shots/a.py"]);
});

test("an assembled film is a film; the result of somebody's own command is not, and stays", () => {
  const { project, ids } = make([["run", "run", "done", ["film.mp4"]], ["film", "assemble", "done", ["film.mp4"]]]);
  assert.deepEqual(project.films.map((run) => run.id), [ids[1]]);
  assert.equal(project.spend.commands, 1);
  assert.ok(!paths(select(project.analysis, "films", EXTRAS)).some((path) => path.includes(ids[0])));
});

test("an animatic of before is still an animatic", () => {
  const { project } = make([["preview", "render", "done", ["film.mp4"]]]);
  assert.deepEqual([project.lead.preview, project.lead.draft, project.drafts.length, project.ahead], [true, false, 0, null]);
});

test("a live run is listed again: its new shots appear without reading the project again", async () => {
  const now = Date.now() / 1000, { project, ids } = make([["film", "render", null, []]], [], now);
  const clip = { path: `film/runs/${ids[0]}/out/shots/a.mp4`, size: 5, hash: "x", uploaded: now }, listed = [];
  const library = new Library({ json: async ({ path }) => (path.endsWith("run.json") ? project.metas : project.states)[ids[0]], files: async (folder) => { listed.push(folder); return [clip]; } });
  library.projects.set("film", project);
  await library.refreshLive();
  assert.deepEqual(listed, [`film/runs/${ids[0]}/out`]);
  assert.deepEqual(project.live[0].clips, [{ path: clip.path, shot: "a" }]);
});
