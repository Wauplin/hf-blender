// All the projects: what you have, what it cost, what can go.
import { path, signInButton } from "./app.js";
import { ago, bytes, count, duration, fill, h, icon, usd } from "./dom.js";
import { addReels, PARTS, SPEND } from "./model.js";
import { ALL_COST, badge, calm, costs, facts, FILM_COST, filmMoney, legend, money, picture, reelBar, segmented, spendBar } from "./parts.js";

const kept = { sort: "recent", filter: "all", layout: "grid", search: "" }; // while you walk around
const picked = new Set(); // names, for a cleanup of several projects

const SORTS = {
  recent: ["Latest first", (a, b) => (b.last ?? b.uploaded) - (a.last ?? a.uploaded)],
  size: ["Largest first", (a, b) => (b.size ?? 0) - (a.size ?? 0)],
  free: ["Most to free", (a, b) => (b.freeable ?? 0) - (a.freeable ?? 0)],
  film: ["Most expensive film", (a, b) => (b.filmCost ?? 0) - (a.filmCost ?? 0)],
  cost: ["Most spent", (a, b) => (b.cost ?? 0) - (a.cost ?? 0)],
  name: ["By name", (a, b) => (a.name < b.name ? -1 : 1)],
};
const FILTERS = {
  all: ["All", () => true],
  films: ["With a film", (project) => project.films?.length > 0],
  drafts: ["No film yet", (project) => project.ready && !project.films.length],
  live: ["Live", (project) => project.live?.length > 0],
};

export function homeView({ library }, { hero }) {
  const bucket = library.source.bucket;
  const cards = new Map(), rows = new Map();
  const summary = h("section.summary", { "aria-label": "Summary" }), strip = h("div"), notice = h("div"), grid = h("div.grid"), empty = h("p.nothing", { hidden: true }), selection = h("div.selection", { hidden: true, role: "region", "aria-label": "Selected projects" });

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
    const screen = h("div.screen", {}, ready ? (project.poster ? picture(library.source, project.poster, "", { shrink: project.poster.includes("/frames/") }) : h("div.picture.blank", {}, h("span", {}, project.error ? "Could not be read" : project.runs.length ? "No picture" : "Nothing rendered yet"))) : h("div.picture.skeleton"),
      badge(project), run?.seconds > 0 && h("span.length", {}, duration(Math.round(run.seconds))));
    const node = h("article.card", { class: ready ? "" : "loading", "aria-busy": ready ? null : "true" },
      h("a.cover", { href: link, "aria-label": project.name }, screen),
      h("label.pick", { title: "Select for a cleanup" }, h("input", { type: "checkbox", checked: picked.has(project.name), "aria-label": `Select ${project.name}`, onchange: (event) => select(project.name, event.target.checked) })),
      h("div.card-text", {},
        h("h3", {}, h("a", { href: link }, project.name)),
        h("p", {}, h("span", {}, ready ? facts(project).slice(1).join(", ") || count(project.runs.length, "run") : "\u00a0"), h("time", {}, ago(project.last || project.uploaded))),
        ready ? costs(project) : h("div.card-numbers", {}, h("p", {}, "\u00a0"), h("p", {}, "\u00a0")),
        h("div.card-size", {}, ready ? reelBar(project.reel) : h("div.reel"), h("span", {}, ready ? bytes(project.size) : "\u00a0")),
        ready && h("dl.card-more", {}, [["Films", project.films.length], ["Runs", project.runs.length], ["Rendering", duration(project.time)], ["Can be freed", bytes(project.freeable)]].map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, String(value)))))));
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
      h("td", {}, facts(project).join(", ")), h("td.number", {}, project.ready ? String(project.films.length) : ""), h("td.number", {}, project.ready ? String(project.runs.length) : ""),
      h("td.number", {}, project.ready ? h("b", {}, filmMoney(project)) : "", share(project.filmCost ?? 0, most.cost)), h("td.number", {}, project.ready ? money(project) : "", share(project.cost ?? 0, most.cost)), h("td.number", {}, project.ready ? bytes(project.size) : "", share(project.size ?? 0, most.size)),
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
      fill(grid, h("table.projects", {}, h("thead", {}, h("tr", {}, ["", "Project", "Film", "Films", "Runs", "Film cost", "With all tests", "Stored", "Can be freed", "Last activity"].map((name, index) => h("th", { scope: "col", "data-tip": index === 5 ? FILM_COST : index === 6 ? ALL_COST : undefined, class: index > 2 ? "number" : "" }, name)))), h("tbody", {}, shown.map((project) => row(project, most)))));
    } else {
      const nodes = shown.map(card);
      if (nodes.length !== grid.children.length || nodes.some((node, index) => grid.children[index] !== node)) grid.replaceChildren(...nodes);
    }
    empty.hidden = shown.length > 0 || library.state === "loading";
    fill(empty, library.list.length ? "No project matches." : "This bucket holds no project yet. ", !library.list.length && h("code", {}, "hf blender init my-film"));
  }

  function drawSummary() {
    const ready = library.list.filter((project) => project.ready), done = library.state === "ready";
    const sum = (key) => ready.reduce((all, project) => all + (project[key] ?? 0), 0);
    const films = ready.reduce((all, project) => all + project.films.length, 0);
    const stored = library.info?.size ?? sum("size"), known = sum("size");
    const spend = Object.fromEntries(SPEND.map(([id]) => [id, ready.reduce((all, project) => all + project.spend[id], 0)]));
    const parts = addReels(ready.map((project) => project.reel));
    const figure = (value, name, note) => h("div.figure", { class: done ? "" : "counting" }, h("b", {}, ready.length || done ? value : "–"), h("span", {}, name), h("small", {}, note));
    const plane = library.projects.get("paper-plane"), price = document.querySelector(".hero-price");
    if (price && plane?.ready) price.textContent = usd(plane.filmCost);
    summary.hidden = tools.hidden = library.state === "error" && !library.list.length;
    fill(summary,
      h("div.figures", {},
        figure(String(films), films === 1 ? "film" : "films", `in ${count(library.list.length, "project")}`),
        figure(usd(sum("cost")), "spent", `${usd(sum("filmCost"))} for the films as they are${ready.some((project) => project.films.length && project.filmCost === null) ? ", some not known" : ""}`),
        figure(bytes(known), "in projects", done || !library.listed ? `${ready.reduce((all, project) => all + project.files.length, 0).toLocaleString("en-US")} files` : `${library.listed.toLocaleString("en-US")} files listed so far`),
        h("a.figure.free", { href: path(bucket, "~clean") }, h("b", {}, ready.length || done ? bytes(sum("freeable")) : "–"), h("span", {}, "can be freed"), h("small", {}, "and every film stays", icon("arrow")))),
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
    fill(strip, live.flatMap((project) => project.live.map((run) => h("a.on-air", { href: path(bucket, "~live") }, h("i.dot"), h("b", {}, project.name), h("span", {}, run.progress.total ? `${run.progress.done} of ${run.progress.total} frames` : run.progress.stage),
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
    title: bucket === "~demo" ? "" : bucket,
    stop: () => library.removeEventListener("change", draw),
    node: h("div.home", {}, hero && heroText(), bucket === "~demo" && h("p.demo-note", {}, h("b", {}, hero ? "Below is a demo." : "This is a demo."), " Films, prices and times are real, from the public films of hf-blender. File sizes are typical ones, and the run in progress is simulated."),
      notice, strip, h("h1", { class: "quiet-title" }, "Projects"), summary, tools, grid, empty, selection),
  };
}

function heroText() {
  const media = "https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1";
  const film = calm() ? null : h("video", { src: `${media}-small.mp4`, muted: true, loop: true, playsInline: true, autoplay: true, "aria-hidden": "true" });
  film?.addEventListener("playing", () => film.classList.add("on"), { once: true });
  return h("section.hero", {},
    h("div", {}, h("h1", {}, "See your films. Know their price. Free the space."),
      h("p", {}, "Sign in, and the studio finds your hf-blender bucket: every project, every version, the price of each shot, and what a finished film no longer needs."),
      h("p.row", {}, signInButton(), h("a.button.quiet", { href: "https://github.com/Wauplin/hf-blender" }, "What is hf-blender?")),
      h("p.fine", {}, "It asks to read only, and asks again before it may delete. Nothing leaves your browser, except to huggingface.co.")),
    h("a.hero-film", { href: path("~demo", "paper-plane") }, h("span.screen", {}, h("img", { src: "./demo/shots/paper-plane-poster.webp", alt: "", width: 1280, height: 720 }), film),
      h("span.hero-caption", {}, h("b", {}, "Paper Plane"), h("span", {}, "40 s, Cycles, 1080p"), h("b.hero-price", { "data-tip": FILM_COST }, "\u00a0"))));
}

/** The film plays under the pointer, or under the focus of the keyboard. */
function preview(node, screen, source, run) {
  if (!run?.hover || calm() || !matchMedia("(hover: hover)").matches) return;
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
