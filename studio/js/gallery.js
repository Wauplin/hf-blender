// Finished pictures: on the page like prints on a light table, then one at a time, large.
import { ago, bytes, count, duration, fill, h, icon, toast, usd, when } from "./dom.js";
import { engineName } from "./model.js";
import { picture as frame, segmented } from "./parts.js";
import { dimensions, scenesOf, shapeOf, sizesOf } from "./pictures.js";
import { download } from "./player.js";

const FIRST = 60; // tiles on the page before one asks for more
const spent = (picture) => (picture.usd !== null ? usd(picture.usd) : picture.seconds !== null ? duration(picture.seconds) : null);

/** One picture of the wall. `label`: what tells it from its neighbours. */
export function print(source, picture, label, onOpen) {
  return h("button.print", { type: "button", style: { "--ratio": picture.ratio }, "aria-label": `Open ${picture.name}`, onclick: onOpen },
    picture.small ? h("div.sheet", { class: picture.transparent ? "clear" : "" }, frame(source, picture.small, picture.name)) : h("div.sheet", {}, h("div.picture.blank", {}, h("span", {}, picture.path ? picture.format : "File deleted"))),
    h("span.print-text", {}, h("b", {}, label), h("span", {}, [label !== shapeOf(picture) && picture.size && shapeOf(picture), dimensions(picture)].filter(Boolean).join(", ")), h("span", {}, [picture.format, spent(picture)].filter(Boolean).join(", "))));
}

/** The pictures of a list: one line for each take that has several sizes, the others together. */
function wall(source, pictures) {
  const scenes = scenesOf(pictures), ordered = [], blocks = [];
  let left = FIRST;
  for (const scene of scenes) {
    const lines = scene.takes.filter((take) => take.pictures.length > 1), alone = scene.takes.filter((take) => take.pictures.length === 1);
    const all = [...lines.map((take) => ({ name: scene.takes.length > 1 || scenes.length === 1 ? take.label : null, rows: take.pictures.map((one) => [one, shapeOf(one)]) })), ...(alone.length ? [{ name: null, rows: alone.map((take) => [take.pictures[0], take.label]) }] : [])];
    blocks.push(h("div.scene", {}, scenes.length > 1 && h("h3", {}, scene.name || "Other pictures"), all.map(({ name, rows }) => {
      const tiles = rows.map(([one, label]) => {
        const index = ordered.push(one) - 1;
        return print(source, one, label, () => look(source, ordered, index));
      });
      const shown = Math.max(0, left);
      left -= tiles.length;
      const strip = h("div.strip", {}, tiles.slice(0, shown));
      const rest = tiles.slice(shown);
      const more = rest.length > 0 && h("button.button.quiet", { type: "button", onclick: () => { strip.append(...rest); more.remove(); } }, `Show ${count(rest.length, "more picture")}`);
      return h("div.take", {}, name && h("h4", {}, name), strip, more);
    })));
  }
  return blocks;
}

export function gallery(source, project) {
  const { pictures, pictureDraft: draft } = project;
  if (!pictures.length && !draft) return null;
  const root = h("section.gallery-top", { id: "gallery" }), scenes = scenesOf(pictures);
  const sizes = sizesOf(pictures);
  const from = [...new Set(pictures.map((one) => one.source).filter(Boolean))];
  const draw = (side) => {
    const rough = side === "draft", made = rough ? draft.images : pictures;
    const words = rough
      ? [h("b", {}, `Draft, ${ago(draft.launched)}.`), " Judge the framing, the light and the choice. It is small and noisy on purpose: the finished pictures come at full size."]
      : [[from.length === 1 ? `From ${from[0]}` : from.length ? `From ${count(from.length, "scene")}` : "", sizes > 1 && `in ${sizes} sizes`].filter(Boolean).join(", ") || `From ${count(scenes.length, "scene")}`, project.pictureCost !== null && `. ${usd(project.pictureCost)} as they are now.`];
    const sheet = rough && !made.some((one) => one.small) && draft.poster;
    fill(root, h("div.gallery-head", {}, h("div", {}, h("h2", {}, rough ? count(made.length, "picture") + " in a draft" : count(made.length, "picture")), h("p.lead", {}, words)),
      pictures.length > 0 && draft && segmented("Pictures or draft", [["pictures", "Pictures"], ["draft", "Newer draft"]], side, draw)),
      h("div.wall", { class: [rough ? "is-draft" : made.length === 1 ? "one" : made.length < 4 && "few"].filter(Boolean).join(" ") }, rough && h("span.badge.draft", {}, "Draft"), sheet ? h("div.sheet.whole", {}, frame(source, sheet, "Contact sheet of the draft")) : wall(source, made)));
  };
  draw(pictures.length ? "pictures" : "draft");
  return root;
}

/** One picture on the whole page. Arrows, swipe, full size, settings, and what it was before. */
export function look(source, list, start) {
  let index = start, version = 0, full = false, comparing = false, turn = 0;
  const stage = h("div.look-stage", { tabindex: "-1", autofocus: true }), side = h("aside.look-side");
  const close = h("button.icon-button.look-close", { type: "button", "aria-label": "Close", title: "Close", onclick: () => box.close() }, icon("close"));
  const step = (by) => { if (list.length < 2) return; index = (index + by + list.length) % list.length; version = 0; full = comparing = false; draw(); };
  const arrow = (by, name) => h(`button.look-step.${by < 0 ? "before" : "after"}`, { type: "button", "aria-label": name, title: name, onclick: () => step(by) }, icon(by < 0 ? "previous" : "chevron"));
  const box = h("dialog.look", { "aria-label": "Picture", onclose: () => box.remove(), onkeydown: (event) => {
    if (event.target.matches("input") || event.ctrlKey || event.metaKey || event.altKey) return;
    if (!full && event.key === "ArrowLeft") step(-1);
    else if (!full && event.key === "ArrowRight") step(1);
    else return;
    event.preventDefault();
  } }, stage, side, close);

  // a swipe with one finger, sideways. Two fingers zoom, as everywhere
  let from = null;
  stage.addEventListener("touchstart", (event) => { from = event.touches.length === 1 && !full && !comparing ? event.touches[0] : null; }, { passive: true });
  stage.addEventListener("touchend", (event) => {
    if (!from || (globalThis.visualViewport?.scale ?? 1) > 1.05) return;
    const { clientX, clientY } = event.changedTouches[0], x = clientX - from.clientX;
    if (Math.abs(x) > 45 && Math.abs(x) > 1.6 * Math.abs(clientY - from.clientY)) step(x < 0 ? 1 : -1);
    from = null;
  }, { passive: true });
  // at full size, the mouse pushes the picture
  stage.addEventListener("pointerdown", (event) => {
    if (!full || event.pointerType !== "mouse" || event.button) return;
    const at = [event.clientX + stage.scrollLeft, event.clientY + stage.scrollTop];
    const move = (now) => stage.scrollTo(at[0] - now.clientX, at[1] - now.clientY);
    event.preventDefault();
    stage.addEventListener("pointermove", move);
    addEventListener("pointerup", () => stage.removeEventListener("pointermove", move), { once: true });
  });

  async function show() {
    const mine = ++turn, picture = list[index], versions = picture.versions ?? [picture], now = versions[version];
    const sides = comparing ? [versions.find((one, place) => place > 0 && place === (version || 1)), versions[0]] : [now];
    fill(stage, h("div.wait", {}, h("div.spinner"), full && now.bytes && h("span", {}, `Reading ${bytes(now.bytes)}`)));
    stage.className = "look-stage";
    try {
      const images = await Promise.all(sides.map(async (one) => {
        const path = full ? one.path : one.small;
        if (!path) throw new Error(one.path ? `No preview of this ${one.format}. Download it instead.` : "The file of this picture was deleted.");
        const load = async () => { const image = h("img", { src: await source.url(path), alt: one.name, draggable: "false", referrerpolicy: "no-referrer" }); await image.decode(); return image; };
        const image = await load().catch(() => { source.forget(path); return load(); }); // its signed address may have ended
        if (full) image.style.setProperty("width", `${image.naturalWidth / devicePixelRatio}px`); // one pixel of the picture on one of the screen
        return image;
      }));
      if (mine !== turn) return;
      const clear = picture.transparent ? "clear" : "";
      if (full) {
        stage.classList.add("full");
        fill(stage, h("div.whole", { class: clear }, images));
      } else {
        const shape = h("div.look-picture", { class: `${clear}${comparing ? " wipe" : ""}`, style: { "--ratio": images.at(-1).naturalWidth / images.at(-1).naturalHeight } }, images);
        const edge = comparing && h("input.edge", { type: "range", min: "0", max: "100", value: "50", "aria-label": "Edge between the two versions", oninput: () => shape.style.setProperty("--edge", `${edge.value}%`) });
        if (edge) shape.append(h("span.look-tag", {}, "Before"), h("span.look-tag.new", {}, "Now"), edge);
        fill(stage, shape);
      }
      if (full) stage.scrollTo((stage.scrollWidth - stage.clientWidth) / 2, (stage.scrollHeight - stage.clientHeight) / 2);
    } catch (error) {
      if (mine === turn) fill(stage, h("p.no-film", {}, error.message || "This picture does not open here. Download it instead."));
    }
    if (mine !== turn) return;
    if (list.length > 1 && !full && !comparing) stage.append(arrow(-1, "Previous picture"), arrow(1, "Next picture"));
    for (const by of [1, -1]) { // the neighbours, ready before one asks
      const next = list[(index + by + list.length) % list.length];
      if (next.small) source.url(next.small).then((url) => { new Image().src = url; }, () => {});
    }
  }

  function draw() {
    const picture = list[index], versions = picture.versions ?? [picture], now = versions[version], { run } = now;
    const row = (name, value, note) => value && h("div", {}, h("dt", {}, name), h("dd", {}, value, note && h("small", {}, note)));
    const params = Object.entries(now.params).map(([key, value]) => row(key, typeof value === "string" ? value : JSON.stringify(value)));
    const old = versions.filter((one) => one.small);
    fill(side,
      h("header", {}, h("p.fine", {}, list.length > 1 ? `${index + 1} of ${list.length}` : "\u00a0", run?.draft && h("span.badge.draft", {}, "Draft")), h("h2", {}, now.name), h("p", {}, [now.size && shapeOf(now), dimensions(now)].filter(Boolean).join(", "))),
      h("div.row", {},
        now.path && now.shown && h("button.button", { type: "button", "aria-pressed": String(full), onclick: () => { full = !full; comparing = false; draw(); } }, icon(full ? "fit" : "full"), full ? "Fit" : "Full size"),
        now.path && h("button.button", { type: "button", onclick: () => download(source, now.path).catch((error) => toast(error.message, true)) }, icon("down"), [now.format, now.bytes && bytes(now.bytes)].filter(Boolean).join(", "))),
      !now.shown && h("p.fine", {}, `A browser cannot show ${now.format}: this is its preview.`),
      old.length > 1 && h("div.look-versions", {}, h("h3", {}, count(versions.length, "version")),
        segmented("Version", versions.map((one, place) => [place, place ? when(one.run.launched) : "Now"]), version, (place) => { version = place; comparing = full = false; draw(); }),
        h("button.button.quiet", { type: "button", "aria-pressed": String(comparing), onclick: () => { comparing = !comparing; full = false; draw(); } }, icon(comparing ? "close" : "split"), comparing ? "Stop comparing" : "Compare")),
      h("dl", {},
        params,
        row("Camera", now.camera), row("Frame", now.frame !== null && now.frame !== 1 && String(now.frame)),
        row("Look", [engineName(now.engine), now.samples && `${now.samples} samples`].filter(Boolean).join(", ")),
        row("Colour", now.depth && `${now.depth} bits`, now.transparent && "Transparent background"),
        row("Rendered", now.seconds !== null && `${duration(now.seconds)}${now.gpu ? ` on ${now.gpu}` : ""}`, now.usd !== null && usd(now.usd)),
        row("Made", run && when(run.launched), run && ago(run.launched)),
        row("Source", now.source, [now.blender && `Blender ${now.blender}`, now.seed !== null && `seed ${now.seed}`].filter(Boolean).join(", "))));
    if (!side.contains(document.activeElement)) stage.focus({ preventScroll: true }); // what had the focus was drawn again: keep the keys working
    show();
  }

  document.body.append(box);
  box.showModal();
  draw();
  return box;
}
