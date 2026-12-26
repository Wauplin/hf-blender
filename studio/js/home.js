// All the projects: what you have, what it cost, what can go.
import { path } from "./app.js";
import { ago, bytes, count, duration, fill, h, icon, usd } from "./dom.js";
import { addReels, madeWords, PARTS, progressOf, SPEND } from "./model.js";
import { firstFilm } from "./landing.js";
import { drawScore, scoreOf } from "./songs.js";
import { ALL_COST, badge, calm, costs, facts, FILM_COST, filmMoney, lazy, legend, money, picture, reelBar, segmented, spendBar } from "./parts.js";

const kept = { sort: "recent", filter: "all", layout: "grid", search: "" }; // while you walk around
const picked = new Set(); // names, for a cleanup of several projects

const SORTS = {
  recent: ["Latest first", (a, b) => (b.last ?? b.uploaded) - (a.last ?? a.uploaded)],
  size: ["Largest first", (a, b) => (b.size ?? 0) - (a.size ?? 0)],
  free: ["Most to free", (a, b) => (b.freeable ?? 0) - (a.freeable ?? 0)],
  film: ["Most expensive result", (a, b) => (b.resultCost ?? 0) - (a.resultCost ?? 0)],
  cost: ["Most spent", (a, b) => (b.cost ?? 0) - (a.cost ?? 0)],
  name: ["By name", (a, b) => (a.name < b.name ? -1 : 1)],
};
const FILTERS = {
  all: ["All", () => true],
  films: ["Films", (project) => project.films?.length > 0],
  pictures: ["Pictures", (project) => project.pictures?.length > 0],
  makes: ["Assets, songs", (project) => project.makes?.length > 0],
  drafts: ["Unfinished", (project) => project.ready && !project.onlyMakes && !project.films.length && !project.pictures.length],
  live: ["Live", (project) => project.live?.length > 0],
};

export function homeView({ library }) {
  const bucket = library.source.bucket;
  const cards = new Map(), rows = new Map();
  const title = h("h1", { class: "quiet-title" }, "Projects"), first = h("div"), summary = h("section.summary", { "aria-label": "Summary" }), strip = h("div"), notice = h("div"), grid = h("div.grid"), empty = h("p.nothing", { hidden: true }, "No project matches."), selection = h("div.selection", { hidden: true, role: "region", "aria-label": "Selected projects" });

  const search = h("input", { type: "search", placeholder: "Find a project", "aria-label": "Find a project", value: kept.search, oninput: () => { kept.search = search.value; arrange(); } });
  const sort = h("select", { "aria-label": "Sort", onchange: () => { kept.sort = sort.value; arrange(); } }, Object.entries(SORTS).map(([id, [name]]) => h("option", { value: id }, name)));
  sort.value = kept.sort;
  const tools = h("div.tools", {},
    h("label.search", {}, icon("search"), search),
    segmented("Filter", Object.entries(FILTERS).map(([id, [name]]) => [id, name]), kept.filter, (id) => { kept.filter = id; arrange(); }),
    h("div.end", {}, sort, segmented("Layout", [["grid", icon("grid")], ["list", icon("list")]].map(([id, mark]) => [id, h("span", { "aria-label": id === "grid" ? "Pictures" : "Table", title: id === "grid" ? "Pictures" : "Table" }, mark)]), kept.layout, (id) => { kept.layout = id; arrange(); })));

  const select = (name, on) => {
    if (on) picked.add(name);
    else picked.delete(name);
    drawSelection();
  };

  function drawSelection() {
    for (const name of picked) if (!library.projects.has(name)) picked.delete(name);
    selection.hidden = !picked.size;
    const chosen = [...picked].map((name) => library.projects.get(name));
    fill(selection, h("b", {}, count(picked.size, "project")), h("span", {}, `${bytes(chosen.reduce((sum, project) => sum + (project.size ?? 0), 0))} stored`),
      h("a.button.main", { href: `${path(bucket, "~clean")}?p=${[...picked].map(encodeURIComponent).join(",")}` }, icon("broom"), "Clean up"),
      h("button.button.quiet", { type: "button", onclick: () => { picked.clear(); grid.querySelectorAll("input[type=checkbox]").forEach((box) => (box.checked = false)); drawSelection(); } }, "Clear"));
  }

  function card(project) {
    const known = cards.get(project.name);
    if (known && known.version === project.runs) return known.node;
    const run = project.lead, ready = project.ready, link = path(bucket, project.name);
    const prints = ready && !project.films.length && !project.ahead ? project.cover : [];
    const made = ready && project.onlyMakes ? madeWords(project.makes) : null;
    const screen = h("div.screen", {}, made ? madeScreen(library.source, project) : prints.length ? h("div.prints", {}, prints.map((one) => h("div", { class: one.transparent ? "clear" : "" }, picture(library.source, one.small, "")))) : ready ? (project.poster ? picture(library.source, project.poster, "", { shrink: project.poster.includes("/frames/") }) : h("div.picture.blank", {}, h("span", {}, project.error ? "Could not be read" : project.runs.length ? "No picture" : "Nothing rendered yet"))) : h("div.picture.skeleton"),
      badge(project), made ? h("span.length", {}, made) : prints.length ? h("span.length", {}, count(project.pictures.length, "picture")) : run?.seconds > 0 && h("span.length", {}, [duration(Math.round(run.seconds)), ready && project.pictures.length > 0 && count(project.pictures.length, "picture")].filter(Boolean).join(", ")));
    const node = h("article.card", { class: ready ? "" : "loading", "aria-busy": ready ? null : "true" },
      h("a.cover", { href: link, "aria-label": project.name }, screen),
      h("label.pick", { title: "Select for a cleanup" }, h("input", { type: "checkbox", checked: picked.has(project.name), "aria-label": `Select ${project.name}`, onchange: (event) => select(project.name, event.target.checked) })),
      h("div.card-text", {},
        h("h3", {}, h("a", { href: link }, project.name)),
        h("p", {}, h("span", {}, ready ? facts(project).slice(1).join(", ") || count(project.runs.length, "run") : "\u00a0"), h("time", {}, ago(project.last || project.uploaded))),
        ready ? costs(project) : h("div.card-numbers", {}, h("p", {}, "\u00a0"), h("p", {}, "\u00a0")),
        h("div.card-size", {}, ready ? reelBar(project.reel) : h("div.reel"), h("span", {}, ready ? bytes(project.size) : "\u00a0")),
        ready && h("dl.card-more", {}, [made ? ["Made", project.makes.length] : project.films.length || !project.pictures.length ? ["Films", project.films.length] : ["Pictures", project.pictures.length], ["Runs", project.runs.length], ["Rendering", duration(project.time)], ["Can be freed", bytes(project.freeable)]].map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, String(value)))))));
    if (ready) preview(node, screen, library.source, run);
    cards.set(project.name, { node, version: project.runs });
    known?.node.replaceWith(node);
    return node;
  }

  function row(project, most) {
    const share = (value, max) => h("span.cell-bar", {}, h("i", { style: { width: `${max ? (100 * value) / max : 0}%` } }));
    return h("tr", {},
      h("td", {}, h("input", { type: "checkbox", checked: picked.has(project.name), "aria-label": `Select ${project.name}`, onchange: (event) => select(project.name, event.target.checked) })),
      h("th", { scope: "row" }, h("a", { href: path(bucket, project.name) }, project.name), badge(project)),
      h("td", {}, facts(project).join(", ")), h("td.number", {}, project.ready ? String(project.films.length) : ""), h("td.number", {}, project.ready ? String(project.pictures.length) : ""), h("td.number", {}, project.ready ? String(project.makes.length) : ""), h("td.number", {}, project.ready ? String(project.runs.length) : ""),
      h("td.number", {}, project.ready ? h("b", {}, filmMoney(project)) : "", share(project.resultCost ?? 0, most.cost)), h("td.number", {}, project.ready ? money(project) : "", share(project.cost ?? 0, most.cost)), h("td.number", {}, project.ready ? bytes(project.size) : "", share(project.size ?? 0, most.size)),
      h("td.number", {}, project.ready && project.freeable ? bytes(project.freeable) : ""), h("td.number", {}, ago(project.last || project.uploaded)));
  }

  function arrange() {
    const words = kept.search.trim().toLowerCase();
    // while things arrive the order stays that of the bucket: nothing moves under your finger
    const sorted = library.state === "loading" ? library.list : library.list.sort(SORTS[kept.sort][1]);
    const shown = sorted.filter((project) => FILTERS[kept.filter][1](project) && project.name.includes(words));
    const list = kept.layout === "list";
    grid.className = list ? "scroll" : `grid${!words && kept.filter === "all" && shown.length > 5 && (!shown[0].ready || shown[0].poster) ? " featured" : ""}`;
    if (list) {
      const most = { cost: Math.max(...shown.map((project) => project.cost ?? 0)), size: Math.max(...shown.map((project) => project.size ?? 0)) };
      fill(grid, h("table.projects", {}, h("thead", {}, h("tr", {}, ["", "Project", "Result", "Films", "Pictures", "Assets, songs", "Runs", "As it is now", "With all tests", "Stored", "Can be freed", "Last activity"].map((name, index) => h("th", { scope: "col", "data-tip": index === 7 ? FILM_COST : index === 8 ? ALL_COST : undefined, class: index > 2 ? "number" : "" }, name)))), h("tbody", {}, shown.map((project) => row(project, most)))));
    } else {
      const nodes = shown.map(card);
      if (nodes.length !== grid.children.length || nodes.some((node, index) => grid.children[index] !== node)) grid.replaceChildren(...nodes);
    }
    empty.hidden = shown.length > 0 || library.state === "loading" || !library.list.length;
  }

  function drawSummary() {
    const ready = library.list.filter((project) => project.ready), done = library.state === "ready";
    const sum = (key) => ready.reduce((all, project) => all + (project[key] ?? 0), 0);
    const films = ready.reduce((all, project) => all + project.films.length, 0), pictures = ready.reduce((all, project) => all + project.pictures.length, 0);
    const makes = ready.flatMap((project) => project.makes), number = (kind) => makes.filter((make) => make.kind === kind).length;
    const [lead = [0, "film"], ...others] = [[films, "film"], [pictures, "picture"], [number("asset"), "asset"], [number("song"), "song"]].filter(([value]) => value);
    const also = others.length > 0 && `and ${others.map(([value, name]) => count(value, name)).join(", ")}, `;
    const results = films && pictures ? "films and pictures" : pictures ? "pictures" : "films";
    const stored = library.info?.size ?? sum("size"), known = sum("size");
    const spend = Object.fromEntries(SPEND.map(([id]) => [id, ready.reduce((all, project) => all + project.spend[id], 0)]));
    const parts = addReels(ready.map((project) => project.reel));
    const figure = (value, name, note) => h("div.figure", { class: done ? "" : "counting" }, h("b", {}, ready.length || done ? value : "–"), h("span", {}, name), h("small", {}, note));
    const none = library.state !== "loading" && !library.list.length; // an empty bucket, or one that cannot be read
    summary.hidden = tools.hidden = title.hidden = none;
    if (none && done && !first.firstChild) fill(first, firstFilm("Nothing here yet", ["Your bucket ", h("b", {}, bucket), " holds no project. Ask your coding agent for the first one."]));
    if (!none) fill(first);
    fill(summary,
      h("div.figures", {},
        figure(String(lead[0]), lead[0] === 1 ? lead[1] : `${lead[1]}s`, `${also || ""}in ${count(library.list.length, "project")}`),
        figure(usd(sum("cost")), "spent", !films && !pictures && makes.length ? `${usd(sum("madeCost"))} for the assets and songs` : `${usd(sum("filmCost") + sum("pictureCost"))} for the ${results} as they are${ready.some((project) => project.films.length + project.pictures.length && project.resultCost === null) ? ", some not known" : ""}`),
        figure(bytes(known), "in projects", done || !library.listed ? `${ready.reduce((all, project) => all + project.files.length, 0).toLocaleString("en-US")} files` : `${library.listed.toLocaleString("en-US")} files listed so far`),
        h("a.figure.free", { href: path(bucket, "~clean") }, h("b", {}, ready.length || done ? bytes(sum("freeable")) : "–"), h("span", {}, "can be freed"), h("small", {}, makes.length ? "what you made stays" : films && pictures ? "films and pictures stay" : pictures ? "and every picture stays" : "and every film stays", icon("arrow")))),
      reelBar(parts, { big: true, label: "Storage of all projects" }),
      h("details.more", { open: summary.querySelector("details")?.open }, h("summary", {}, "Where the space and the money went"),
        h("div.two", {}, h("div", {}, h("h3", {}, "Stored"), legend(PARTS.filter(([id]) => parts[id].bytes).map(([id, name, slot]) => [name, slot, parts[id].bytes]), bytes),
          stored > known * 1.001 && done && h("p.fine", {}, `${bytes(stored - known)} more in this bucket are outside of the projects. The studio does not manage them.`)),
        h("div", {}, h("h3", {}, "Spent"), spendBar(spend)))));
  }

  function drawNotices() {
    fill(notice,
      library.state === "error" && h("div.notice.bad", { role: "alert" }, icon("warn"), h("div", {}, h("b", {}, "This bucket cannot be read."), h("p", {}, library.error.message))),
      library.info?.private === false && h("div.notice.bad", {}, icon("warn"), h("div", {}, h("b", {}, "This bucket is public."), h("p", {}, "Anybody can read its scenes, sources and videos."), h("a", { href: `https://huggingface.co/buckets/${bucket}/settings` }, "Make it private in its settings"))));
    const live = library.list.filter((project) => project.live?.length);
    fill(strip, live.flatMap((project) => project.live.map((run) => h("a.on-air", { href: path(bucket, "~live") }, h("i.dot"), h("b", {}, project.name), h("span", {}, progressOf(run)),
      h("span.meter", {}, h("i", { style: { width: `${run.progress.total ? (100 * run.progress.done) / run.progress.total : 3}%` } })), h("span", {}, `${usd(run.cost)} so far`)))));
  }

  let waiting = false;
  const draw = () => {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => { waiting = false; drawNotices(); drawSummary(); arrange(); drawSelection(); });
  };
  library.addEventListener("change", draw);
  drawNotices();
  drawSummary();
  arrange();
  drawSelection();
  return {
    title: bucket,
    stop: () => library.removeEventListener("change", draw),
    node: h("div.home", {}, notice, strip, first, title, summary, tools, grid, empty, selection),
  };
}

/** The card of a project that has only assets or songs: three assets from the front, else the first words of a song. */
function madeScreen(source, project) {
  const assets = project.makes.filter((make) => make.kind === "asset" && make.take?.sides).slice(0, 3), song = project.makes.find((make) => make.kind === "song" && make.take);
  if (assets.length) return h("div.prints.paper", {}, assets.map((make) => h("div", {}, picture(source, make.take.sides, "", { front: true }))));
  if (!song) return h("div.picture.blank", {}, h("span", {}, "No preview"));
  return lazy(h("div.song-card"), async function () {
    const score = await scoreOf(source, project, song.take), first = score.lines[0]?.words.map((word) => word.text).join(" ");
    fill(this, h("p", {}, first ?? song.name), drawScore(score, song.take.seconds ?? 30));
  });
}

/** The film plays under the pointer, or under the focus of the keyboard. */
function preview(node, screen, source, run) {
  if (!run?.hover || run.ofPictures || calm() || !matchMedia("(hover: hover)").matches) return;
  let timer, moving;
  const start = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const url = await source.url(run.hover);
        if (!node.matches(":hover, :focus-within")) return;
        moving?.remove();
        moving = /\.webp$/.test(run.hover) ? h("img.moving", { src: url, alt: "", referrerpolicy: "no-referrer" }) : h("video.moving", { src: url, muted: true, loop: true, playsInline: true, autoplay: true, "aria-hidden": "true" });
        const current = moving;
        current.addEventListener(current.tagName === "IMG" ? "load" : "playing", () => current.classList.add("on"), { once: true });
        if (screen.querySelector(".picture.tall")) current.classList.add("tall");
        screen.append(current);
      } catch { /* the poster stays */ }
    }, 140);
  };
  const stop = () => { clearTimeout(timer); moving?.remove(); moving = null; };
  node.addEventListener("pointerenter", start);
  node.addEventListener("pointerleave", stop);
  node.addEventListener("focusin", start);
  node.addEventListener("focusout", stop);
}
