// The shots of a run at work: each can be watched as soon as it is there, before the film is put together.
import { count, dialog, fill, h, icon } from "./dom.js";

/** The pictures of a run at work: which are done, which are to come. */
export function picturesOnAir(run) {
  if (!run.making.length) return null;
  const shown = run.making.slice(0, 40);
  return h("ul.making", { "aria-label": "Pictures of this run" }, shown.map(({ name, done }) => h("li", { class: done ? "done" : "" }, done && icon("check"), name)), run.making.length > shown.length && h("li", {}, `${run.making.length - shown.length} more`));
}

/** Gives a function (run) -> node or null. The node is the same from one call to the next: a new shot does not move the others. */
export function shotsOnAir(source) {
  const list = h("ul.arrivals"), title = h("p.fine"), box = h("div", {}, title, list), shown = new Map();
  let id = null;

  const play = async (run, clip) => {
    const media = h("div.lightbox");
    dialog(clip.shot, media, h("p.fine", {}, run.draft ? "One shot of a draft that is being made." : "One shot of a film that still renders: without its cuts, words and music."));
    try {
      media.append(h("video", { src: await source.url(clip.path), controls: true, autoplay: true, playsInline: true }));
    } catch (error) {
      media.append(h("p.no-film", {}, error.message));
    }
  };

  return (run) => {
    const names = Object.keys(run.shots);
    if (!run.clips.length) return null;
    if (run.id !== id) { shown.clear(); fill(list); id = run.id; }
    const order = (clip) => (names.indexOf(clip.shot) + names.length + 1) % (names.length + 1); // a name we do not know goes last
    for (const clip of run.clips) {
      if (!shown.has(clip.shot)) shown.set(clip.shot, { clip, node: h("li", {}, h("button.button", { type: "button", onclick: () => play(run, clip) }, icon("play"), clip.shot)) });
    }
    const wanted = [...shown.values()].sort((a, b) => order(a.clip) - order(b.clip)).map((one) => one.node);
    if (wanted.some((node, index) => list.children[index] !== node)) list.replaceChildren(...wanted);
    fill(title, `${run.clips.length} of ${count(Math.max(names.length, run.clips.length), "shot")} ready to watch, the others appear here.`);
    return box;
  };
}
