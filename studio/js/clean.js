// Cleaning: which projects, how far, exactly what goes, then a decision that cannot be made by accident.
import { path } from "./app.js";
import * as auth from "./auth.js";
import { bytes, count, fill, h, icon, save, toast, usd } from "./dom.js";
import { fingerprint } from "./library.js";
import { addReels, reel } from "./model.js";
import { holdButton, reelBar } from "./parts.js";
import { byCategory, CATEGORIES, groupOf, renderAgain, total } from "./plan.js";

/** What the levels are about: "films", "pictures", both, or "assets and songs" when there is nothing else */
const ONLY_MADE = "assets and songs";
const results = (projects) => { const films = projects.some((project) => project.films.length), pictures = projects.some((project) => project.pictures.length); return films && pictures ? "films and pictures" : pictures ? "pictures" : films || !projects.some((project) => project.makes.length) ? "films" : ONLY_MADE; };
const join = (words) => [words.slice(0, -1).join(", "), words.at(-1)].filter(Boolean).join(" and ");
const kinds = (projects) => [["film", projects.flatMap((project) => project.films)], ["picture", projects.flatMap((project) => project.pictures)], ...["asset", "song"].map((kind) => [kind, projects.flatMap((project) => project.makes.filter((make) => make.kind === kind))])].map(([name, all]) => [name, all.length]).filter(([, number]) => number);
const counted = (projects) => join(kinds(projects).map(([name, number]) => count(number, name)));
const SAME = "The same as Tidy up: assets and songs have no frames.";
const LEVELS = [
  ["tidy", "Tidy up", "Stills, animatics, measurements, and the copies of our own code that each run carried.", (what) => (what === ONLY_MADE ? "Their other takes stay too, unless you tick them below." : what === "pictures" ? "A picture can still be finished again, in another format, without a new render." : "A film can still be changed: only the shots that change are rendered.")],
  ["versions", (what) => `Keep the current ${what}`, (what) => (what === ONLY_MADE ? SAME : "Also the frames of versions that were replaced."), (what) => what !== ONLY_MADE && `The current ${what} can still be changed cheaply.`],
  ["films", (what) => `Keep only the ${what}`, (what) => (what === ONLY_MADE ? SAME : `Also the frames of the ${what}, and simulations.`), (what) => what !== ONLY_MADE && `${what === "films" ? "Videos" : what === "pictures" ? "The finished files" : "Videos, finished files"}, source, assets, songs, prices and notes stay. To change anything later, the frames are rendered again.`],
];
const EXTRA_TEXT = {
  film_old: ["Earlier versions", "The videos and pictures themselves. Nothing brings them back, except to render them again."],
  frames_unfinished: ["Frames of unfinished work", "Work in progress, or an idea you left."],
  recent_tests: ["Recent stills and animatics", "Made after the last film or pictures of the project, or before any."],
  takes_unused: ["Other takes of assets and songs", "The chosen take stays, with all its files. Choosing another one is then no longer possible: it would have to be made again."],
};
const state = { picked: new Set(), level: "versions", extras: new Set(), spare: new Set(), bucket: null };

export function cleanView({ library }, query) {
  const { source } = library, bucket = source.bucket;
  if (state.bucket !== bucket || query.has("p")) Object.assign(state, { picked: new Set((query.get("p") ?? "").split(",").filter(Boolean)), extras: new Set(), spare: new Set(), bucket });
  const list = h("div.pick-list"), levels = h("div.levels", { role: "radiogroup", "aria-label": "How far" }), extras = h("div.extras"), preview = h("section.preview"), action = h("section.action");
  const root = h("div.clean", {}, h("h1", {}, "Clean up"), h("p.lead", {}, "Deleting cannot be undone. Finished films and pictures, assets and songs in use, source, prices and notes always stay, and you see each file before it goes."),
    h("section", {}, h("h2", {}, "Which projects"), list), h("section", {}, h("h2", {}, "How far"), levels, extras), preview, action);
  let running = null;
  const plans = new Map(); // {`${project}:${level}`: plan}, until something changes

  const ready = () => library.list.filter((project) => project.ready && project.files.length);
  const chosen = () => ready().filter((project) => state.picked.has(project.name) && !project.analysis.refusals.length);
  const planOf = (project, level) => {
    const key = `${project.name}:${level}:${[...state.extras].sort()}:${[...state.spare].filter((name) => name.startsWith(`${project.name}/`)).sort()}`;
    const known = plans.get(key);
    if (known?.analysis === project.analysis) return known.plan;
    const keep = new Set([...state.spare].filter((name) => name.startsWith(`${project.name}/`)).map((name) => name.slice(project.name.length + 1)));
    const plan = project.plan(level, [...state.extras], keep);
    plans.set(key, { analysis: project.analysis, plan });
    return plan;
  };
  const add = (values) => values.reduce((sum, value) => (sum === null || value === null ? null : sum + value), 0);

  function drawList() {
    const rows = ready().sort((a, b) => b.freeable - a.freeable), free = rows.filter((project) => !project.analysis.refusals.length);
    const loading = library.list.length - library.list.filter((project) => project.ready || project.error).length;
    const all = h("input", { type: "checkbox", checked: free.length > 0 && free.every((project) => state.picked.has(project.name)), indeterminate: free.some((project) => state.picked.has(project.name)) && !free.every((project) => state.picked.has(project.name)), onchange: () => { state.picked = new Set(all.checked ? free.map((project) => project.name) : []); draw(); } });
    fill(list, h("label.pick-row.head", {}, all, h("span", {}, loading ? `Reading ${count(loading, "more project")}…` : `All ${count(free.length, "project")}`), h("span"), h("span.number", {}, "Goes"), h("span.number", {}, "Stored")),
      rows.map((project) => {
        const refused = project.analysis.refusals[0], plan = planOf(project, state.level);
        const parts = reel(project.analysis.items, new Set(plan.items));
        return h("label.pick-row", { class: refused ? "refused" : "" },
          h("input", { type: "checkbox", checked: !refused && state.picked.has(project.name), disabled: Boolean(refused), onchange: (event) => { event.target.checked ? state.picked.add(project.name) : state.picked.delete(project.name); draw(); } }),
          h("span.pick-name", {}, h("b", {}, project.name), h("small", {}, refused ? refused.text : counted([project]) ? `${counted([project])} stay${kinds([project]).reduce((sum, [, number]) => sum + number, 0) === 1 ? "s" : ""}` : "Nothing finished yet: only copies of our code can go")),
          reelBar(parts, { label: project.name }), h("span.number", {}, refused ? "–" : bytes(plan.bytes)), h("span.number", {}, bytes(project.size)));
      }));
  }

  function drawLevels() {
    const projects = chosen(), what = results(projects.length ? projects : ready()), say = (text) => (typeof text === "function" ? text(what) : text);
    fill(levels, LEVELS.map(([id, ...texts]) => {
      const [name, goes, stays] = texts.map(say);
      const picked = projects.map((project) => planOf(project, id));
      const again = add(picked.map((plan) => plan.again.usd)), older = add(picked.map((plan) => plan.older.usd));
      const loses = !projects.length ? "" : id === "tidy" || what === ONLY_MADE ? "Costs nothing later" : id === "versions" ? (older === 0 ? "Costs nothing later" : `Going back to an older version: about ${usd(older)}`) : `Changing the ${what} later: about ${usd(again)}`;
      const input = h("input", { type: "radio", name: "level", value: id, checked: state.level === id, onchange: () => { state.level = id; draw(); } });
      return h("label.level", {}, input, h("span.level-name", {}, name), h("span.level-size", {}, projects.length ? bytes(add(picked.map((plan) => plan.bytes))) : "–"), h("span", {}, goes), stays && h("span.stays", {}, stays), loses && h("span.loses", {}, loses));
    }));
    const some = Object.entries(EXTRA_TEXT).map(([id, [name, text]]) => [id, name, text, projects.reduce((sum, project) => sum + (byCategory(project.analysis.items)[id]?.bytes ?? 0), 0)]).filter(([id, , , size]) => size > 0 || state.extras.has(id));
    fill(extras, some.length > 0 && h("details", { open: state.extras.size > 0 }, h("summary", {}, "More, one by one: no level includes these"), some.map(([id, name, text, size]) =>
      h("label.extra", {}, h("input", { type: "checkbox", checked: state.extras.has(id), onchange: (event) => { event.target.checked ? state.extras.add(id) : state.extras.delete(id); draw(); } }), h("span", {}, h("b", {}, name), h("small", {}, text)), h("span.number", {}, bytes(size))))));
  }

  function drawPreview() {
    const projects = chosen(), rows = projects.map((project) => ({ project, plan: planOf(project, state.level) })).sort((a, b) => b.plan.bytes - a.plan.bytes);
    const items = rows.flatMap(({ plan }) => plan.items);
    const opened = new Set([...preview.querySelectorAll("details[open]")].map((node) => node.dataset.id));
    const stored = projects.reduce((sum, project) => sum + project.size, 0), size = total(items);
    if (!projects.length) return fill(preview, h("h2", {}, "What goes"), h("p.nothing", {}, "Choose a project above."));
    const spared = [...state.spare].filter((name) => projects.some((project) => name.startsWith(`${project.name}/`)));
    const what = results(projects), without = [state.extras.has("film_old") && what !== ONLY_MADE && "earlier versions", state.extras.has("takes_unused") && projects.some((project) => project.makes.length) && "other takes"].filter(Boolean).join(" and ");
    fill(preview, h("h2", {}, "What goes"),
      h("div.figures", {}, h("div.figure", {}, h("b", {}, bytes(size)), h("span", {}, "freed"), h("small", {}, `of ${bytes(stored)}`)), h("div.figure", {}, h("b", {}, items.length.toLocaleString("en-US")), h("span", {}, "files deleted"), h("small", {}, `in ${count(rows.filter(({ plan }) => plan.items.length).length, "project")}`)),
        h("div.figure", {}, h("b", {}, String(kinds(projects).reduce((sum, [, number]) => sum + number, 0))), h("span", {}, `${join(kinds(projects).map(([name]) => `${name}s`)) || "films"} stay`), h("small", {}, without ? `without their ${without}` : what === ONLY_MADE ? "with all their takes" : "with all their earlier versions")), consequence(rows)),
      reelBar(addReels(rows.map(({ project, plan }) => reel(project.analysis.items, new Set(plan.items)))), { big: true, label: "Selected projects" }),
      projects.flatMap((project) => project.analysis.notes.filter((note) => note.code !== "nofilm").map((note) => h("p.problem", {}, icon("warn"), `${project.name}: ${note.text}`))),
      rows.filter(({ plan }) => plan.items.length).map(({ project, plan }) => projectFiles(project, plan, opened)),
      h("p.row", {}, h("button.button.quiet", { type: "button", disabled: !items.length, onclick: () => save("cleanup-preview.txt", items.map((item) => item.path).join("\n"), "text/plain") }, icon("down"), "The full list of files"),
        spared.length > 0 && h("button.button.quiet", { type: "button", onclick: () => { state.spare.clear(); draw(); } }, `Stop sparing ${count(spared.length, "folder")}`)));
  }

  function consequence(rows) {
    const again = add(rows.map(({ plan }) => plan.again.usd)), frames = rows.reduce((sum, { plan }) => sum + plan.again.frames, 0), guessed = rows.some(({ plan }) => plan.again.guessed);
    const olds = add(rows.map(({ plan }) => plan.older.usd)), old = rows.reduce((sum, { plan }) => sum + plan.older.frames, 0);
    const [value, name, note] = frames ? [usd(again), "to change them later", `${frames.toLocaleString("en-US")} frames at their recorded price${guessed ? ", partly guessed" : ""}`] : old ? [usd(olds), "to go back", "to an older version"] : ["$0", "to change them later", results(rows.map(({ project }) => project)) === ONLY_MADE ? "no render to do again" : `no frame of the ${results(rows.map(({ project }) => project))} goes`];
    return h("div.figure.cost", {}, h("b", {}, value), h("span", {}, name), h("small", {}, note));
  }

  function projectFiles(project, plan, opened) {
    const groups = new Map();
    for (const item of plan.items) {
      const id = groupOf(item);
      if (!groups.has(id)) groups.set(id, { id, category: item.category, holder: item.id, items: [] });
      groups.get(id).items.push(item);
    }
    const categories = byCategory(plan.items);
    const fold = (id, summary, body) => {
      const box = h("details", { "data-id": id, open: opened.has(id) }, h("summary", {}, summary));
      const full = () => { if (box.open && box.children.length === 1) box.append(...[body()].flat()); };
      box.addEventListener("toggle", full);
      full();
      return box;
    };
    return fold(project.name, [h("b", {}, project.name), h("span.number", {}, bytes(plan.bytes))], () => Object.entries(categories).sort((a, b) => b[1].bytes - a[1].bytes).map(([category, sum]) =>
      fold(`${project.name}:${category}`, [h("span", {}, CATEGORIES[category][0], h("small", {}, CATEGORIES[category][1])), h("span.fine", {}, count(sum.files, "file")), h("span.number", {}, bytes(sum.bytes))], () =>
        h("ul.groups", {}, [...groups.values()].filter((group) => group.category === category).sort((a, b) => total(b.items) - total(a.items)).map((group) => {
          const price = category.startsWith("frames") ? renderAgain(group.items, project.prices, [category]).usd : null;
          return h("li", {}, h("label", {}, h("input", { type: "checkbox", checked: true, onchange: () => { state.spare.add(`${project.name}/${group.id}`); draw(); } }), h("code", {}, folder(group.items))), h("span.fine", {}, `${count(group.items.length, "file")}${price ? `, ${usd(price)} to render again` : ""}`), h("span.number", {}, bytes(total(group.items))));
        })))));
  }
  const folder = (items) => { const parts = items[0].path.split("/"); return items.length === 1 ? parts.slice(1).join("/") : `${parts.slice(1, 4).join("/")}/`; };

  // ---- the decision

  function drawAction() {
    if (running) return;
    const rows = chosen().map((project) => ({ project, plan: planOf(project, state.level) })).filter(({ plan }) => plan.items.length);
    const files = rows.reduce((sum, { plan }) => sum + plan.items.length, 0), size = rows.reduce((sum, { plan }) => sum + plan.bytes, 0);
    if (!files) return fill(action);
    fill(action, h("div.decide", {}, h("div", {}, h("h2", {}, `Delete ${count(files, "file")}, ${bytes(size)}, for good`),
      h("p", {}, auth.held("write") ? "The studio still holds the permission to write that you gave." : "Hugging Face will ask you to let the studio write, in a small window. The permission stays in memory, and is given back at the end."),
      h("p.fine", {}, "Just before, each project is listed again. Files that changed, or that are new since this preview, stay.")),
    holdButton(`Delete ${bytes(size)}`, "delete", () => start(rows))));
  }

  async function start(rows) {
    if (running) return;
    if (auth.framed()) return toast("Open the full page to delete: not from inside another site.", true);
    const choices = rows.map(({ project, plan }) => ({ project, level: state.level, extras: [...state.extras], keep: new Set([...state.spare].filter((name) => name.startsWith(`${project.name}/`)).map((name) => name.slice(project.name.length + 1))),
      seen: new Map(plan.items.map((item) => [item.path, fingerprint(project.byPath.get(item.path))])) }));
    running = new AbortController();
    const stay = (event) => event.preventDefault();
    addEventListener("beforeunload", stay);
    root.classList.add("busy");
    fill(action, h("p.lead", {}, "Waiting for your answer in the window of Hugging Face…"), h("button.button.quiet", { type: "button", onclick: () => auth.grant.cancel?.() }, "Cancel"));
    let report = null;
    try {
      const token = await auth.grant("write");
      report = await library.clean(choices, token, (now) => progress(now, choices), running.signal);
    } catch (error) {
      toast(error.message, true);
    } finally {
      removeEventListener("beforeunload", stay);
      root.classList.remove("busy");
      auth.drop("write");
      running = null;
    }
    if (report) finished(report);
    else drawAction();
  }

  function progress(report, choices) {
    const planned = choices.reduce((sum, { seen }) => sum + seen.size, 0), deleted = report.reduce((sum, row) => sum + row.deleted, 0);
    const now = report.at(-1);
    fill(action, h("div.running", {}, h("h2", {}, running?.signal.aborted ? "Stopping after this batch…" : `${now.state === "checking" ? "Looking again at" : "Cleaning"} ${now.project}`),
      h("div.meter.big", { role: "progressbar", "aria-label": "Files deleted", "aria-valuemin": "0", "aria-valuemax": planned, "aria-valuenow": deleted }, h("i", { style: { width: `${(100 * deleted) / planned}%` } })),
      h("p", {}, `${deleted.toLocaleString("en-US")} of ${count(planned, "file")}, ${bytes(report.reduce((sum, row) => sum + row.bytes, 0))} freed, project ${report.length} of ${choices.length}`),
      h("button.button", { type: "button", onclick: () => running?.abort() }, icon("stop"), "Stop")));
  }

  function finished(report) {
    const freed = report.reduce((sum, row) => sum + row.bytes, 0), files = report.reduce((sum, row) => sum + row.deleted, 0);
    const wrong = report.filter((row) => row.state !== "done");
    fill(action, h("div.report", { role: "status", tabindex: "-1" }, h("h2", {}, wrong.length ? `${bytes(freed)} freed, not finished` : `${bytes(freed)} freed`),
      h("p", {}, `${count(files, "file")} deleted, checked by listing each project again. ${state.extras.has("film_old") ? "The latest version of everything is still there." : "Everything you finished is still there."}`),
      h("ul", {}, report.map((row) => h("li", { class: row.state === "done" ? "" : "bad" }, icon(row.state === "done" ? "check" : "warn"), h("a", { href: path(bucket, row.project) }, row.project), h("span", {}, row.state === "done" ? `${count(row.deleted, "file")}, ${bytes(row.bytes)}` : `${row.state}: ${row.error ?? ""} ${row.deleted.toLocaleString("en-US")} deleted, ${row.left.toLocaleString("en-US")} left`)))),
      h("p.row", {}, wrong.length > 0 && h("button.button.main", { type: "button", onclick: () => { fill(action); state.picked = new Set(wrong.map((row) => row.project)); draw(); preview.scrollIntoView({ behavior: "smooth" }); } }, "Go on with what is left"),
        h("button.button.quiet", { type: "button", onclick: () => save("cleanup-report.json", JSON.stringify({ bucket, level: state.level, extras: [...state.extras], finished: new Date().toISOString(), projects: report }, null, 1)) }, icon("down"), "Save the report"),
        h("a.button.quiet", { href: path(bucket) }, "All projects"))));
    state.picked.clear();
    state.spare.clear();
    drawList(); drawLevels(); drawPreview();
    action.querySelector(".report").focus();
  }

  function draw() { drawList(); drawLevels(); drawPreview(); drawAction(); }
  let waiting = false;
  const later = () => { if (!waiting && !running) { waiting = true; setTimeout(() => { waiting = false; if (!running && !action.querySelector(".report") && !action.querySelector(".holding") && !action.contains(document.activeElement)) draw(); }, 250); } };
  library.addEventListener("change", later);
  draw();
  return { node: root, title: "Clean up", stop: () => { library.removeEventListener("change", later); running?.abort(); } };
}
