// The rules of deletion, with the cases that also test the command line: tests/test_cleanup.py. Run: node --test studio/test
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { analyse, EXTRAS, framePrices, groupOf, guard, locate, renderAgain, select } from "../js/plan.js";

const { cases } = JSON.parse(readFileSync(new URL("../../tests/cleanup_cases.json", import.meta.url)));
const sorted = (values) => [...values].sort();
const paths = (items) => sorted(items.map((item) => item.path));

export const analysisOf = (one) =>
  analyse({
    ...one,
    active: one.active ? new Set(one.active) : null,
    files: one.files.map((line) => {
      const [path, size, age] = line.split("|");
      return { path, size: Number(size), uploaded: one.now - Number(age) };
    }),
  });

for (const one of cases) {
  test(one.name, () => {
    const { expect } = one, analysis = analysisOf(one);
    assert.deepEqual(analysis.refusals.map((r) => r.code), expect.refusals);
    if (expect.notes) assert.deepEqual(analysis.notes.map((n) => n.code), expect.notes);
    if (expect.films) assert.deepEqual(sorted(analysis.current), sorted(expect.films));
    const categories = new Map(analysis.items.map((item) => [item.path, item.category]));
    for (const [path, category] of Object.entries(expect.categories ?? {})) assert.equal(categories.get(path), category, path);
    for (const [level, wanted] of Object.entries(expect.levels ?? {})) assert.deepEqual(paths(select(analysis, level)), sorted(wanted), level);
    for (const [extra, wanted] of Object.entries(expect.extras ?? {})) assert.deepEqual(paths(select(analysis, null, [extra])), sorted(wanted), extra);
    for (const [level, path] of Object.entries(expect.first ?? {})) assert.equal(select(analysis, level)[0].path, path);
    const prices = framePrices(analysis, one.states);
    for (const [level, usd] of Object.entries(expect.render_again ?? {})) {
      const found = renderAgain(select(analysis, level), prices).usd;
      if (usd === null) assert.equal(found, null);
      else assert.ok(Math.abs(found - usd) < 1e-9, `${found} is not ${usd}`);
    }
    // whatever the case: nothing outside of the project, no source, record or current film
    const chosen = select(analysis, "films", EXTRAS);
    guard(analysis, chosen.map((item) => item.path));
    for (const { path } of chosen) {
      assert.ok(path.startsWith(`${one.project}/`));
      assert.doesNotMatch(path, /\/(run|state|job|shot|probe)\.json$|\/src\/|\/source\/|^[^/]+\/(audio|assets)\/(?![^/]+\/takes\/\d)|PROJECT\.md$/);
      assert.ok(!analysis.current.some((run) => path.includes(`/runs/${run}/out/`)));
    }
  });
}

test("a group can be spared", () => {
  const analysis = analysisOf(cases[0]);
  const all = select(analysis, "versions");
  const keep = new Set([groupOf(all.find((item) => item.category === "frames_old"))]);
  assert.equal(select(analysis, "versions", [], keep).length, select(analysis, "tidy").length);
});

test("an extra that is not one is ignored", () => {
  assert.equal(select(analysisOf(cases[0]), null, ["film", "source", "other", "shared", "record", "frames_only"]).length, 0);
});

test("the guard refuses films, records, unknown files and other projects", () => {
  const analysis = analysisOf(cases[0]);
  const film = `film/runs/${analysis.current[0]}`;
  for (const path of [`${film}/out/film.mp4`, `${film}/run.json`, "film/PROJECT.md", "film-2/shots/a-11111111/frames/0001.png", "film/notes/todo.txt"])
    assert.throws(() => guard(analysis, [path]));
});

test("the code that runs carried before the tool changed its name can be cleaned too", () => {
  for (const name of ["hf_scene", "hf_blender"]) assert.equal(locate(`runs/20261224-0900-film-aaaa/code/${name}/cli.py`)[0], "engine"); // old name
  assert.equal(locate("runs/20261224-0900-film-aaaa/code/other/cli.py")[0], "other");
});
