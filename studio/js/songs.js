// Songs: the takes under each other on one time scale, the words that follow the voice, what made them.
import { bytes, count, duration, fill, h, icon, lines, toast } from "./dom.js";
import { filmOf, heard, readScore } from "./makes.js";
import { choice, lazy, originRows, row, warnings } from "./parts.js";
import { download } from "./player.js";

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
const EMPTY = readScore(null, null);
let playing = null; // one song at a time

export async function scoreOf(source, project, take) {
  const read = (path) => (path ? source.json(project.byPath.get(path)).catch(() => null) : null);
  const [captions, beats] = await Promise.all([read(take.captions), read(take.beats)]);
  return readScore(captions, beats);
}

/** Words as blocks, beats as ticks, the first of each bar higher. `end`: seconds of the whole width. */
export function drawScore(score, end) {
  const x = (time) => Math.min(1000, Math.max(0, (1000 * time) / end)).toFixed(2), gap = 1.2;
  const ticks = (times, from) => times.map((time) => `M${x(time)} ${from}V100`).join("");
  return h("svg.score", { viewBox: "0 0 1000 100", preserveAspectRatio: "none", "aria-hidden": "true" },
    h("path.words", { d: score.words.map((word) => `M${x(word.start)} 38H${Math.max(Number(x(word.start)) + 0.8, x(word.end) - gap).toFixed(2)}V66H${x(word.start)}z`).join("") }),
    h("path.beats", { d: ticks(score.beats, 91) }), h("path.bars", { d: ticks(score.downbeats, 82) }));
}

export function songsSection(source, project, commands) {
  const songs = project.makes.filter((make) => make.kind === "song");
  if (!songs.length) return null;
  const views = songs.map((make) => songView(source, project, make, commands)), several = songs.some((make) => make.takes.length > 1);
  const lead = several ? "Change takes while it plays: the next one goes on from the same second. Listen before you decide: the first choice is made on what can be measured, not by ear." : "Listen before you use it: it was checked by measures, not by ear.";
  return { node: h("section.gallery-top", { id: "songs" }, h("h2", {}, count(songs.length, "song")), h("p.lead", {}, lead), views.map((view) => view.node)), stop: () => views.forEach((view) => view.stop()) };
}

function songView(source, project, make, commands) {
  if (make.broken) return { node: h("article.song", {}, h("h3", {}, make.name), h("p.fine", {}, "The record of this song cannot be read: song.json.")), stop: () => {} };
  const end = Math.max(1, ...make.takes.map((take) => take.seconds ?? 0));
  const scores = new Map(), rows = new Map(); // by number of take
  let take = make.take, sound = null, wanted = false, at = 0, asked = 0, drawn = null, spans = [];

  const play = h("button.play-song", { type: "button", onclick: () => (wanted ? pause() : start()) });
  const now = h("b", {}, "0:00"), all = h("span"), words = h("div.lyrics"), side = h("div.song-side"), sounds = h("div", { hidden: true });
  const tracks = h("div.tracks", { style: { "--at": "0%" } }, make.takes.map((one) => {
    const chart = h("div.chart"), seek = h("input", { type: "range", min: "0", max: String(end), step: "0.1", value: "0", "aria-label": `Take ${one.number}, position`, oninput: () => { choose(one); go(Number(seek.value)); } });
    const label = h("button.take-name", { type: "button", onclick: () => choose(one) }, h("b", {}, `Take ${one.number}`), one.chosen && make.takes.length > 1 && h("span.chosen", {}, "chosen"),
      h("small", {}, [one.file ? one.seconds && duration(Math.round(one.seconds)) : "File deleted", one.bpm && `${Math.round(one.bpm)} bpm`, heard(one), one.warnings.length > 0 && count(one.warnings.length, "warning")].filter(Boolean).join(", ")));
    const node = h("div.track", {}, label, h("div.lane", {}, chart, seek));
    rows.set(one.number, { node, chart, seek, label });
    return node;
  }));
  const node = lazy(h("article.song", {}, h("header", {}, play, h("div", {}, h("h3", {}, make.name), h("p.fine", {}, `${make.takes.some((one) => one.words) ? "Sung" : "Instrumental"}${make.takes.length > 1 ? `, ${make.takes.length} takes` : ""}`)), h("p.clock", {}, now, all)),
    tracks, h("div.song-more", {}, words, side), sounds), () => make.takes.forEach(readTake));

  async function readTake(one) {
    if (one.file) source.url(one.file).catch(() => {}); // asked before the click: a phone plays only what answers a finger at once
    const score = await scoreOf(source, project, one);
    scores.set(one.number, score);
    fill(rows.get(one.number).chart, h("div.names", {}, score.sections.filter((section) => section.start < end).map((section) => h("span", { style: { left: `${(100 * section.start) / end}%` } }, section.name))), drawScore(score, end), h("div.past", {}, drawScore(score, end)));
    if (one === take) drawWords();
  }

  // ---- the sound

  const soundOf = (one) => [...sounds.children].find((audio) => audio.dataset.take === String(one.number)) ?? newSound(one);
  const resume = (audio) => { if (wanted && audio === sound) audio.play().catch(() => {}); };

  /** One <audio> for each take that was heard: coming back to it is instant. Its signed address may end: then a new one, once. */
  function newSound(one) {
    const audio = h("audio", { preload: "auto", "data-take": one.number });
    let renewed = false;
    const load = () => source.url(one.file).then((url) => { audio.src = url; resume(audio); }, (error) => { audio.remove(); if (one === take) { pause(); toast(error.message, true); } });
    audio.addEventListener("loadedmetadata", () => { if (one === take) audio.currentTime = Math.min(at, audio.duration || at); });
    audio.addEventListener("playing", () => { renewed = false; });
    audio.addEventListener("error", () => {
      if (!renewed) { renewed = true; source.forget(one.file); return void load(); }
      audio.remove();
      if (one === take) { pause(); toast("This song does not play here. Download it instead.", true); }
    });
    audio.addEventListener("ended", () => { if (one === take) { pause(); go(0); } });
    sounds.append(audio);
    load();
    return audio;
  }

  function start() {
    if (!take.file) return toast("The file of this take was deleted.", true);
    if (playing && playing !== pause) playing();
    playing = pause;
    wanted = true;
    sound = soundOf(take); // the one before goes on until this one is ready: see tick()
    if (sound.readyState > 0) sound.currentTime = at;
    if (sound.getAttribute("src")) resume(sound);
    mark();
    asked ||= requestAnimationFrame(tick);
  }

  function pause() {
    wanted = false;
    for (const audio of sounds.children) audio.pause();
    if (playing === pause) playing = null;
    mark();
  }

  function tick() {
    asked = 0;
    if (!wanted) return;
    if (sound.readyState > 1 && !sound.paused && !sound.seeking) { at = sound.currentTime; for (const audio of sounds.children) if (audio !== sound) audio.pause(); }
    follow();
    asked = requestAnimationFrame(tick);
  }

  function go(time) {
    at = Math.min(Math.max(0, time), take.seconds ?? end);
    if (sound && sound.dataset.take === String(take.number) && sound.readyState > 0) sound.currentTime = at;
    follow();
  }

  function choose(one) {
    if (one === take) return;
    take = one;
    at = Math.min(at, one.seconds ?? at);
    drawTake();
    if (wanted) one.file ? start() : pause();
    follow();
  }

  // ---- what one sees

  function mark() {
    if (wanted === drawn) return;
    drawn = wanted;
    play.setAttribute("aria-label", wanted ? `Pause ${make.name}` : `Play ${make.name}`);
    fill(play, icon(wanted ? "pause" : "play"));
  }

  function follow() {
    tracks.style.setProperty("--at", `${(100 * at) / end}%`);
    if (now.textContent !== clock(at)) now.textContent = clock(at);
    if (document.activeElement !== rows.get(take.number).seek) rows.get(take.number).seek.value = String(at);
    for (const { span, word } of spans) {
      const state = word.start === null ? "" : at >= word.end ? "sung" : at >= word.start && at > 0 ? "now" : "";
      if (span.dataset.state !== state) span.dataset.state = state;
    }
  }

  function drawWords() {
    const score = scores.get(take.number) ?? EMPTY;
    spans = [];
    fill(words, score.lines.map((line) => [line.section && h("h4", {}, line.section), h("p", {}, line.words.map((word) => {
      const span = h(word.lost ? "s" : "span", { title: word.lost ? "Nobody heard this word" : undefined, onclick: word.start === null ? undefined : () => go(word.start) }, word.text);
      spans.push({ span, word });
      return [span, " "];
    }))]), !score.lines.length && scores.has(take.number) && h("p.fine", {}, take.words ? "The times of its words are missing: captions.json." : "Nobody sings in this one."));
    follow();
  }

  function drawTake() {
    for (const [number, { node: line, label }] of rows) { line.classList.toggle("on", number === take.number); label.setAttribute("aria-pressed", String(number === take.number)); }
    fill(all, ` / ${clock(Math.round(take.seconds ?? 0))}`);
    const get = (path, name, quiet) => path && h("button.button", { type: "button", class: quiet ? "quiet" : "", onclick: () => download(source, path).catch((error) => toast(error.message, true)) }, icon("down"), name);
    fill(side, make.takes.length > 1 && choice(make, take, commands.use(make, take)), warnings(take.warnings),
      h("dl", {}, row("Style", take.style), row("Length", take.seconds && duration(Math.round(take.seconds))), row("Tempo", take.bpm && `${Math.round(take.bpm)} bpm`, take.asked && (Math.abs(take.bpm / take.asked - 1) < 0.02 ? "as asked" : `${Math.round(take.asked)} asked`)),
        row("Words", take.words > 0 && `${take.words - take.missing} of ${take.words} heard`), originRows(project, take)),
      h("div.row", {}, get(take.file, `Song, ${bytes(take.bytes ?? 0)}`), get(take.beats, "Beats", true), get(take.captions, "Words", true)),
      lines(filmOf(make), make.takes.length > 1 ? "In film.toml, for the chosen take" : "In film.toml"));
    drawWords();
  }

  mark();
  drawTake();
  return { node, stop: () => { pause(); cancelAnimationFrame(asked); for (const audio of sounds.children) audio.removeAttribute("src"); } };
}
