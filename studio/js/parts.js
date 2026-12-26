// Pieces that several pages use.
import { ago, bytes, command, count, duration, fill, h, icon, usd } from "./dom.js";
import { frontOf, madeWords } from "./makes.js";
import { height, PARTS, SPEND } from "./model.js";
import { sizesOf } from "./pictures.js";

export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** One thin bar for all that a project stores. Hatched: what a cleanup would free. */
export function reelBar(parts, { label = "Storage", big = false } = {}) {
  const sum = PARTS.reduce((all, [id]) => all + parts[id].bytes, 0);
  const bar = h("div.reel", { class: big ? "big" : "", role: "img", "aria-label": `${label}: ${PARTS.filter(([id]) => parts[id].bytes).map(([id, name]) => `${name} ${bytes(parts[id].bytes)}`).join(", ") || "empty"}` });
  for (const [id, name, slot] of PARTS) {
    const { bytes: size, freed, files } = parts[id];
    if (!size) continue;
    const tip = `${bytes(size)}\n${name}, ${count(files, "file")}${freed ? `\n${freed === size ? "All" : bytes(freed)} can be freed` : ""}`;
    for (const [amount, hatched] of [[size - freed, false], [freed, true]])
      if (amount > 0) bar.append(h("i", { class: `s${slot}${hatched ? " hatched" : ""}`, style: { "flex-grow": amount / sum }, "data-tip": tip }));
  }
  return bar;
}

/** Name, colour and value of each part: the legend and the table of a bar at once. */
export const legend = (rows, format) =>
  h("ul.legend", {}, rows.map(([name, slot, value, note]) => h("li", {}, h("i", { class: `s${slot}` }), h("span", {}, name, note && h("small", {}, note)), h("b", {}, format(value)))));

export function spendBar(spend) {
  const rows = SPEND.filter(([id]) => spend[id] > 0.0005);
  const sum = rows.reduce((all, [id]) => all + spend[id], 0);
  return [
    h("div.reel.big", { role: "img", "aria-label": `Spend: ${rows.map(([id, name]) => `${name} ${usd(spend[id])}`).join(", ")}` },
      rows.map(([id, name, slot]) => h("i", { class: `s${slot}`, style: { "flex-grow": spend[id] / sum }, "data-tip": `${usd(spend[id])}\n${name}, ${Math.round((100 * spend[id]) / sum)}%` }))),
    legend(rows.map(([id, name, slot]) => [name, slot, spend[id]]), usd),
  ];
}

export function badge(project) {
  if (project.error) return h("span.badge.bad", {}, "Not read");
  if (!project.ready) return null;
  const draft = (project.ahead || project.pictureDraft) && h("span.badge.draft", {}, project.films.length || project.pictures.length ? "Newer draft" : "Draft");
  if (project.live.length) return [draft, h("span.badge.live", {}, h("i.dot"), project.live[0].progress.total ? `Live, ${Math.floor((100 * project.live[0].progress.done) / project.live[0].progress.total)}%` : "Live")];
  if (!project.files.length) return h("span.badge", {}, "Empty");
  return draft;
}

export const pictureSizes = ({ pictures }) => { const sizes = sizesOf(pictures); return sizes > 1 ? `${sizes} sizes` : height({ images: pictures }); };
export const facts = (project) => {
  const run = project.lead, made = madeWords(project.makes ?? []), pictures = project.pictures?.length > 0 && count(project.pictures.length, "picture");
  if (project.onlyMakes) return [made, ...project.makes.map((make) => make.name)];
  if (pictures && run?.kind === "image") return [pictures, pictureSizes(project), run.engineName, made].filter(Boolean);
  return [run?.seconds && duration(Math.round(run.seconds)), height(run), run?.engineName, made].filter(Boolean);
};

/** Loads when it comes near the screen. */
const watcher = new IntersectionObserver((entries) => {
  for (const { isIntersecting, target } of entries) if (isIntersecting) { watcher.unobserve(target); target.wake?.(); }
}, { rootMargin: "400px" });
export function lazy(node, wake) {
  node.wake = wake;
  watcher.observe(node);
  return node;
}

export function picture(source, path, alt = "", { shrink = false, front = false } = {}) {
  const box = h("div.picture");
  if (!path) return box;
  return lazy(box, async () => {
    try {
      const image = h("img", { alt, decoding: "async", referrerpolicy: "no-referrer", src: await source.url(path) });
      await image.decode();
      let shown = image;
      const cell = front ? frontOf(image.naturalWidth, image.naturalHeight) : null;
      if (front) box.classList.add(cell ? "front" : "whole");
      if (cell) {
        const side = Math.min(640, cell.side);
        shown = h("canvas", { width: side, height: side, role: "img", "aria-label": alt });
        shown.getContext("2d").drawImage(image, cell.x, cell.y, cell.side, cell.side, 0, 0, side, side);
      }
      if (shrink && image.naturalWidth > 1400) { // a frame weighs megabytes once decoded: keep a small copy
        const scale = 640 / Math.max(image.naturalWidth, image.naturalHeight);
        shown = h("canvas", { width: Math.round(image.naturalWidth * scale), height: Math.round(image.naturalHeight * scale), role: "img", "aria-label": alt });
        shown.getContext("2d").drawImage(image, 0, 0, shown.width, shown.height);
      }
      if (image.naturalHeight > image.naturalWidth) box.classList.add("tall");
      box.append(shown);
      requestAnimationFrame(() => box.classList.add("on"));
    } catch {
      box.classList.add("missing");
    }
  });
}

/** Deleting needs a decision that a stray click cannot make: hold, or type the word. */
export function holdButton(label, word, done) {
  let timer = null;
  const button = h("button.hold", { type: "button", "aria-describedby": "hold-help" }, h("span.hold-fill"), h("span.hold-text", {}, icon("broom"), label));
  const start = (event) => {
    if (event.type === "keydown" && (event.repeat || ![" ", "Enter"].includes(event.key))) return;
    if (event.button > 0 || button.disabled) return;
    event.preventDefault();
    button.focus();
    button.classList.add("holding");
    clearTimeout(timer);
    timer = setTimeout(() => { button.classList.remove("holding"); done(); }, 2000);
  };
  const stop = () => { clearTimeout(timer); button.classList.remove("holding"); };
  for (const name of ["pointerdown", "keydown"]) button.addEventListener(name, start);
  for (const name of ["pointerup", "pointerleave", "pointercancel", "keyup", "blur"]) button.addEventListener(name, stop);
  button.addEventListener("contextmenu", (event) => event.preventDefault());
  const input = h("input", { type: "text", id: "typed", autocomplete: "off", spellcheck: "false", size: "8", placeholder: word });
  const typed = h("form.typed", { onsubmit: (event) => { event.preventDefault(); if (input.value.trim().toLowerCase() === word) done(); } },
    h("label", { htmlFor: "typed" }, `or type “${word}” and press Enter`), input);
  return h("div.confirm", {}, button, h("p", { id: "hold-help" }, "Hold for two seconds."), typed);
}

export function segmented(label, options, value, onPick) {
  const group = h("div.segmented", { role: "group", "aria-label": label });
  const draw = (now) => fill(group, options.map(([id, name]) => h("button", { type: "button", "aria-pressed": String(id === now), onclick: () => { draw(id); onPick(id); } }, name)));
  draw(value);
  return group;
}

export const money = (project) => (project.unpriced ? `${usd(project.cost)}+` : usd(project.cost));

/** Two prices that must not be taken for one another: the film or the pictures as they are now, and all that the project spent. */
export const FILM_COST = "As it is now: each frame of the film and each picture once, whichever run made it, and the run that finished it";
export const ALL_COST = "Everything the project spent: earlier versions, stills, animatics, drafts, estimates, failed runs";
export const MADE_COST = "All their takes. Those made on a Space, until December 2026, cost no money";
const finished = (project) => project.films.length + project.pictures.length > 0 || project.onlyMakes;
export const filmName = (project) => [project.films.length > 1 ? `${project.films.length} films` : project.films.length ? "Film" : "", project.pictures.length > 0 && "pictures"].filter(Boolean).join(", ").replace(/^p/, "P");
export const filmMoney = (project) => (!finished(project) ? "–" : project.resultCost === null ? "not known" : usd(project.resultCost));
export function costs(project) {
  if (project.onlyMakes) return h("div.card-numbers", {}, h("p.film-cost", { "data-tip": MADE_COST }, h("b", {}, usd(project.resultCost))), h("p", {}, "all takes"));
  return h("div.card-numbers", {},
    h("p.film-cost", { "data-tip": finished(project) ? FILM_COST : undefined }, finished(project) ? [h("span", {}, filmName(project)), " ", h("b", {}, filmMoney(project))] : h("span", {}, project.drafts.length ? "Draft, no film yet" : project.pictureDraft ? "Draft, no picture yet" : "Nothing finished yet")),
    h("p", { "data-tip": ALL_COST }, `${money(project)} ${finished(project) ? "with all tests" : project.live.length ? "so far" : "in tests"}`));
}

// ---- assets and songs, one alone

export const row = (name, value, note) => value && h("div", {}, h("dt", {}, name), h("dd", {}, value, note && h("small", {}, note)));
export const warnings = (all) => all.map((text) => h("p.problem", {}, icon("warn"), h("span", {}, text)));

/** The take in use says so; for another one, the line that takes it. */
export function choice(make, take, use) {
  if (take.chosen) return h("p.fine.in-use", {}, icon("check"), `This is the take in use: ${make.folder.split("/").slice(1).join("/")}`);
  return take.file ? command(use, "Take this one instead, free") : h("p.fine", {}, "Its files were deleted: it can no longer be chosen.");
}

/** What made a take: rows of a <dl>. */
export function originRows(project, take) {
  const onSpace = take.place === "space", run = take.run && project.runs.find((one) => one.id === take.run);
  const place = [take.place && `on a ${onSpace ? "Space" : take.place === "job" ? "Job" : take.place}`, take.hardware].filter(Boolean).join(", ");
  return [
    row("Preset", take.preset),
    row("Models", take.models.length > 0 && take.models.map((id) => h("span.model", {}, /^[\w.-]+\/[\w.-]+$/.test(id) ? h("a", { href: `https://huggingface.co/${id}` }, id) : id)), "Check the licence of each one for your use."),
    row("Seed", take.seed !== null && String(take.seed)),
    row("GPU", take.gpuSeconds !== null && duration(Math.round(take.gpuSeconds)), place),
    row("Price", take.usd !== null && usd(take.usd), onSpace ? "It used the GPU quota of the day, not money" : run && run.cost !== null && `Its run, with all it made: ${usd(run.cost)}`),
    row("Made", take.made && ago(take.made)),
  ];
}
