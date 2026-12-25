// Assets: on the page one tile each, then one alone: its sides, its moves, in 3D, what it was made from, its takes.
import { bytes, command, count, duration, fill, h, icon, lines, toast } from "./dom.js";
import { large, readImage, showFull } from "./large.js";
import { sceneOf } from "./makes.js";
import { meshView } from "./mesh.js";
import { choice, originRows, picture, row, segmented, warnings } from "./parts.js";
import { download } from "./player.js";

const HEAVY = 80e6; // a file that a phone should not open by surprise
const movesOf = ({ clips, scene }) => (clips.length ? `Moves: ${clips.slice(0, 3).map((clip) => clip.name).join(", ")}${clips.length > 3 ? ` and ${clips.length - 3} more` : ""}` : scene.length ? "Moves by the lines of its scene" : "Does not move yet");

export function assetsSection(source, project, commands) {
  const assets = project.makes.filter((make) => make.kind === "asset");
  if (!assets.length) return null;
  const tile = (make, index) => {
    const { take } = make, wrong = (take?.warnings.length ?? 0) + make.warnings.length;
    return h("button.asset", { type: "button", "aria-label": `Open ${make.name}`, onclick: () => lookAsset(source, project, assets, index, commands) },
      h("div.sheet.paper", {}, take?.sides ? picture(source, take.sides, make.name, { front: true }) : h("div.picture.blank", {}, h("span", {}, make.broken ? "Its record cannot be read" : "No preview"))),
      h("span.print-text", {}, h("b", {}, make.name), h("span", {}, movesOf(make)), h("span", {}, [make.takes.length > 1 && count(make.takes.length, "take"), take?.bytes && bytes(take.bytes)].filter(Boolean).join(", ")),
        wrong > 0 && h("span.wrong", {}, icon("warn"), `${count(wrong, "thing")} to look at`)));
  };
  return h("section.gallery-top", { id: "assets" }, h("h2", {}, count(assets.length, "asset")), h("p.lead", {}, "Ready for a scene. Open one to see every side, turn it in 3D, and compare its takes."), h("div.assets", {}, assets.map(tile)));
}

const VIEWS = [["sides", "Sides"], ["strip", "Moves"], ["file", "3D"], ["input", "Made from"]];

function lookAsset(source, project, assets, start, commands) {
  let index = start, take = assets[start].take, view = "sides", full = false, turn = 0, stop = () => {};
  const step = (by) => { if (assets.length < 2) return; index = (index + by + assets.length) % assets.length; take = assets[index].take; full = false; draw(); };
  const { box, stage, side, arrows, focus, open } = large("Asset", { step, free: () => !full && view !== "file", full: () => full, onclose: () => { turn += 1; stop(); } });
  box.classList.add("on-paper");

  async function show() {
    const mine = ++turn, make = assets[index], path = take?.[view];
    stop();
    stop = () => {};
    stage.className = "look-stage";
    fill(stage, h("div.wait", {}, h("div.spinner"), view === "file" && take?.bytes && h("span", {}, `Reading ${bytes(take.bytes)}`)));
    try {
      if (!path) throw new Error(make.broken ? "The record of this asset cannot be read: asset.json." : "The file of this take was deleted.");
      if (view === "file") {
        if (take.bytes > HEAVY) throw new Error(`${bytes(take.bytes)} is much for a page. Download it to see it.`);
        const answer = await fetch(await source.url(path), { credentials: "omit", referrerPolicy: "no-referrer" });
        if (!answer.ok) throw new Error("This file could not be read. Try again.");
        const data = await answer.arrayBuffer();
        if (mine !== turn) return;
        const mesh = await meshView(data, take.front);
        if (mine !== turn) return mesh.stop();
        stop = mesh.stop;
        for (const [key, value] of Object.entries({ tabindex: "0", role: "img", "aria-label": `${make.name} in 3D. The arrow keys turn it.` })) mesh.node.setAttribute(key, value);
        stage.classList.add("mesh");
        return void fill(stage, mesh.node, h("p.fine", {}, `Drag to turn, pinch or scroll to come closer.${make.clips.length ? " It does not move here." : ""}`));
      }
      const image = await readImage(source, path, `${make.name}, ${VIEWS.find(([id]) => id === view)[1].toLowerCase()}`);
      if (mine !== turn) return;
      if (full) return showFull(stage, [image]);
      fill(stage, h("div.look-picture", { style: { "--ratio": image.naturalWidth / image.naturalHeight } }, image));
    } catch (error) {
      if (mine !== turn) return;
      fill(stage, h("p.no-film", {}, error.message || "This does not open here. Download it instead."));
    }
    if (assets.length > 1) arrows("asset");
  }

  function draw() {
    const make = assets[index], views = VIEWS.filter(([id]) => take?.[id]);
    if (views.length && !views.some(([id]) => id === view)) view = views[0][0];
    const pick = (change) => () => { change(); full = false; draw(); };
    fill(side,
      h("header", {}, h("p.fine", {}, assets.length > 1 ? `${index + 1} of ${assets.length}` : "\u00a0"), h("h2", {}, make.name), h("p", {}, [take?.faces && count(take.faces, "face"), take?.bytes && bytes(take.bytes)].filter(Boolean).join(", "))),
      views.length > 1 && segmented("What to see", views, view, (id) => pick(() => { view = id; })()),
      h("div.row", {}, take?.file && h("button.button", { type: "button", onclick: () => download(source, take.file).catch((error) => toast(error.message, true)) }, icon("down"), `GLB, ${bytes(take.bytes ?? 0)}`),
        view !== "file" && take?.[view] && h("button.button", { type: "button", "aria-pressed": String(full), onclick: () => { full = !full; draw(); } }, icon(full ? "fit" : "full"), full ? "Fit" : "Full size")),
      make.takes.length > 1 && h("div.look-versions", {}, h("h3", {}, count(make.takes.length, "take")),
        segmented("Take", make.takes.map((one) => [one.number, one.chosen ? `${one.number}, chosen` : String(one.number)]), take.number, (number) => pick(() => { take = make.takes.find((one) => one.number === number); })())),
      make.takes.length > 1 && choice(make, take, commands.use(make, take)),
      warnings([...(take?.warnings ?? []), ...(take?.chosen ? make.warnings : [])]),
      take?.chosen && make.clips.length > 0 && h("div.moves", {}, h("h3", {}, count(make.clips.length, "move")),
        h("ul", {}, make.clips.map((clip) => h("li", {}, h("b", {}, clip.name), [clip.seconds !== null && `${clip.seconds.toFixed(1)} s`, clip.loop && "loop"].filter(Boolean).join(", ")))), make.why && h("p.fine", {}, make.why)),
      take?.chosen && lines(sceneOf(make), "In build(ctx) of a scene"),
      take && h("dl", {}, row("From", take.from), row("Shape", take.shape?.map((one) => one.toFixed(2)).join(" × "), "wide, high, deep"), originRows(project, take)));
    focus();
    show();
  }
  open();
  draw();
}
