// The screen of a project: one version, one format; or two versions, played together.
import { ago, bytes, fill, h, icon, when } from "./dom.js";
import { segmented } from "./parts.js";

const ratio = (label, run) => {
  const named = label.match(/(\d+):(\d+)$/);
  return named ? named[1] / named[2] : run.width && run.height ? run.width / run.height : 16 / 9;
};
export const versionName = (run, all) => {
  const number = all.length - all.indexOf(run);
  if (run.draft) return all.length > 1 ? `Draft ${number}` : "Draft";
  return `Version ${number}${run.current ? "" : ", replaced"}`;
};

/** A <video> on a file of the bucket. When its signed address ends, it asks for a new one and goes on from there. */
function film(source, video, run, extra = {}) {
  const message = h("p.no-film", { hidden: true });
  const node = h("video", { playsInline: true, preload: "metadata", ...extra });
  const box = h("div.film", { style: { "--ratio": ratio(video.label, run) } }, node, message);
  let renewed = 0;
  const load = async (at = 0) => {
    try {
      const url = await source.url(video.path);
      message.hidden = true;
      node.src = url;
      if (at) node.currentTime = at;
    } catch (error) {
      message.hidden = false;
      message.textContent = error.message;
    }
  };
  node.addEventListener("error", () => {
    if (!node.getAttribute("src") || Date.now() - renewed < 20000) {
      message.hidden = false;
      message.textContent = "This video does not play here. Download it instead.";
      return;
    }
    renewed = Date.now();
    source.forget(video.path);
    load(node.currentTime);
  });
  load();
  return { box, node };
}

export function player(source, project) {
  // a draft is never one of the versions: it has its own side of the switch, and its own mark on the picture
  const films = project.versions.length || project.drafts.length ? project.versions : project.runs.filter((run) => run.videos.length);
  let versions = films.length ? films : project.drafts;
  if (!versions.length) return null;
  const root = h("div.player");
  let run = project.lead?.videos.length ? project.lead : versions[0], video = run.videos[0], comparing = false;

  const choice = (value, name, onPick) => {
    const box = h("select", { "aria-label": name, onchange: () => onPick(versions[Number(box.value)]) }, versions.map((one, index) => h("option", { value: String(index) }, `${versionName(one, versions)} · ${one.slug}${one.engineName ? ` · ${one.engineName}` : ""} · ${when(one.launched)}`)));
    box.value = String(versions.indexOf(value));
    return box;
  };

  const modes = films.length > 0 && project.drafts.length > 0 ? () => segmented("Film or draft", [["film", "Film"], ["draft", project.ahead ? "Newer draft" : "Draft"]], run.draft ? "draft" : "film", (id) => {
    versions = id === "draft" ? project.drafts : films;
    run = id === "draft" ? versions[0] : project.lead;
    video = run.videos[0];
    single();
  }) : () => null;

  function single() {
    const { box } = film(source, video, run, { controls: true });
    const file = project.byPath.get(video.path);
    fill(root, h("div.stage", { class: run.draft ? "is-draft" : "" }, box, run.draft && h("span.badge.draft", {}, "Draft")),
      run.draft && h("p.draft-note", {}, h("b", {}, `Draft, ${ago(run.launched)}.`), " Judge the order, the rhythm, the words, the music and the framing. It is small and rough on purpose: fine light, fog, blur and sharpness come with the film."),
      h("div.player-tools", {}, modes(),
        versions.length > 1 && choice(run, "Version", (one) => { run = one; video = one.videos.find((other) => other.label === video.label) ?? one.videos[0]; single(); }),
        run.videos.length > 1 && segmented("Format", run.videos.map((one, index) => [index, one.label]), run.videos.indexOf(video), (index) => { video = run.videos[index]; single(); }),
        h("div.end", {}, versions.length > 1 && h("button.button.quiet", { type: "button", onclick: () => { comparing = true; compare(); } }, icon("split"), "Compare"),
          h("button.button.quiet", { type: "button", onclick: () => download(source, video.path) }, icon("down"), file ? bytes(file.size) : "Download"))));
  }

  function compare() {
    const older = versions.find((one) => one !== run && one.videos.some((other) => other.label === video.label)) ?? versions.find((one) => one !== run);
    const sides = [older, run];
    let wipe = false;
    const draw = () => {
      const films = sides.map((one) => {
        const same = one.videos.find((other) => other.label === video.label) ?? one.videos[0];
        return { ...film(source, same, one, { muted: true }), run: one, video: same };
      });
      const [left, right] = films;
      const same = Math.abs(ratio(left.video.label, left.run) - ratio(right.video.label, right.run)) < 0.02;
      const bar = h("input", { type: "range", min: "0", max: "1000", value: "0", "aria-label": "Position", oninput: () => { for (const { node } of films) if (node.duration) node.currentTime = (bar.value / 1000) * node.duration; } });
      const play = h("button.icon-button.play", { type: "button", "aria-label": "Play or pause both", onclick: () => {
        const paused = left.node.paused && right.node.paused;
        for (const { node } of films) paused ? node.play().catch(() => {}) : node.pause();
      } }, icon("play"));
      left.node.addEventListener("play", () => fill(play, icon("stop")));
      left.node.addEventListener("pause", () => fill(play, icon("play")));
      left.node.addEventListener("timeupdate", () => {
        if (left.node.duration && document.activeElement !== bar) bar.value = String((1000 * left.node.currentTime) / left.node.duration);
        if (!left.node.paused && Math.abs(right.node.currentTime - left.node.currentTime) > 0.12) right.node.currentTime = left.node.currentTime;
      });
      left.node.addEventListener("ended", () => right.node.pause());
      const pair = h("div.pair", { class: wipe && same ? "wipe" : "" }, films.map(({ box, run: one }, index) => h("figure", {}, box, h("figcaption", {}, choice(one, index ? "Right side" : "Left side", (next) => { sides[index] = next; draw(); }), h("span", {}, [one.engineName, one.samples && `${one.samples} samples`].filter(Boolean).join(", "))))));
      const edge = h("input.edge", { type: "range", min: "0", max: "100", value: "50", "aria-label": "Edge between the two versions", oninput: () => pair.style.setProperty("--edge", `${edge.value}%`) });
      fill(root, h("div.stage.compare", {}, pair, wipe && same && edge),
        h("div.player-tools", {}, play, bar, same && segmented("Comparison", [[false, "Side by side"], [true, "Wipe"]], wipe, (value) => { wipe = value; draw(); }),
          run.videos.length > 1 && segmented("Format", run.videos.filter((one) => !one.small).map((one) => [one.path, one.label]), video.path, (id) => { video = run.videos.find((one) => one.path === id); draw(); }),
          h("button.button.quiet", { type: "button", onclick: () => { comparing = false; single(); } }, icon("close"), "Stop comparing")));
    };
    draw();
  }
  if (comparing) compare();
  else single();
  return { node: root, compare, versions };
}

export async function download(source, path) {
  const url = await source.url(path, { download: true });
  h("a", { href: url, download: path.split("/").pop() }).click();
}
