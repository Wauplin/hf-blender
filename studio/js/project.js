// One project: the film first, then what it took to make it.
import { path } from "./app.js";
import { assetsSection } from "./assets.js";
import { picturesOnAir, shotsOnAir } from "./arrivals.js";
import { ago, bytes, command, count, dialog, duration, fill, h, icon, toast, usd, when } from "./dom.js";
import { gallery, look, print } from "./gallery.js";
import { code, markdown } from "./markdown.js";
import { height, isPicture, isVideo, madeWords, PARTS, progressOf } from "./model.js";
import { filmMoney, lazy, legend, MADE_COST, money, picture, pictureSizes, reelBar, row, spendBar } from "./parts.js";
import { shapeOf } from "./pictures.js";
import { MAKES, total } from "./plan.js";
import { download, player } from "./player.js";
import { songsSection } from "./songs.js";

const quote = (text) => (/^[\w./:-]+$/.test(text) ? text : `'${text.replaceAll("'", "'\\''")}'`);
const KINDS = { still: "Stills", estimate: "Estimate", image: "Pictures", render: "Render", run: "Own command", assemble: "Assembly", asset: "Assets", motion: "Motion", song: "Song" };
/** "$0.04, usually under $0.05": once when both are written the same */
const said = ({ usd: price, usdMax: most }) => (most && usd(most) !== usd(price) ? `${usd(price)}, usually under ${usd(most)}` : usd(price));
const kindOf = (run) => (run.draft ? (run.ofPictures ? "Draft of pictures" : "Draft") : run.preview ? "Animatic" : run.film && run.kind !== "image" ? "Film" : KINDS[run.kind] ?? run.kind);

export function projectView({ library }, name) {
  const { source } = library, bucket = source.bucket, onAir = h("div", { id: "live" });
  const root = h("div.project", {}, h("div.stage.skeleton"));
  let drawn = null, shape = null, timer = null, songs = null;

  function draw() {
    const project = library.projects.get(name);
    if (!project) {
      if (library.state !== "loading") fill(root, h("div.center", {}, h("h1", {}, name), h("p", {}, library.state === "error" ? library.error.message : "This bucket has no project of that name."), h("a.button", { href: path(bucket) }, "All projects")));
      return;
    }
    if (project.error) return fill(root, h("div.center", {}, h("h1", {}, name), h("p", {}, project.error), h("button.button", { type: "button", onclick: () => library.read(project) }, icon("refresh"), "Try again")));
    if (!project.ready || drawn === project.runs) return;
    // a run in progress rewrites its numbers and publishes its shots: only its own part of the page changes for that
    drawLive(project);
    const now = project.runs.map((run) => `${run.id} ${run.live} ${run.videos.length} ${run.images.length}`).concat(project.makes.map((make) => `${make.folder} ${make.takes.length} ${make.take?.number}`)).join();
    if (now === shape || (shape !== null && [...root.querySelectorAll(".player video, .song audio")].some((one) => one.currentTime > 0))) return;
    shape = now;
    drawn = project.runs;
    library.details(project);
    fill(root, page(project));
  }

  const arrivals = shotsOnAir(source);
  function drawLive(project) {
    const live = project.live[0];
    onAir.hidden = !live;
    if (live) fill(onAir,
      h("a.on-air", { href: path(bucket, "~live") }, h("i.dot"), h("b", {}, live.draft ? "Draft" : live.slug), h("span", {}, progressOf(live)), h("span.meter", {}, h("i", { style: { width: `${live.progress.total ? (100 * live.progress.done) / live.progress.total : 3}%` } })), h("span", {}, `${usd(live.cost)} so far`)),
      live.ofPictures ? picturesOnAir(live) : arrivals(live));
  }

  function page(project) {
    const run = project.lead, prints = gallery(source, project);
    const screen = project.films.length || project.drafts.length || !prints ? player(source, project) : null, assets = assetsSection(source, project, commands);
    songs?.stop();
    songs = songsSection(source, project, commands);
    const pictures = prints && !screen; // no film: the page opens on the pictures, else on the assets and songs
    const made = !prints && !screen && (assets || songs);
    const makes = [["assets", "Assets", assets], ["songs", "Songs", songs?.node]];
    const shots = run && !run.ofPictures ? project.shots(run) : [];
    const film = () => h("section.top", { id: "film" }, screen ? screen.node : h("div.stage", {}, project.poster ? picture(source, project.poster, `A picture of ${project.name}`) : h("p.no-film", {}, project.runs.length ? "Nothing finished yet. Its stills are below." : "Nothing was rendered yet.")), facts(project, run));
    const sections = [
      ...(made ? [] : [pictures ? ["gallery", "Pictures", prints] : ["film", "Film", film()], ...(pictures ? [] : [["gallery", "Pictures", prints]])]),
      ...makes,
      ["price", "Price", (pictures || made) && h("section", { id: "price" }, h("h2", {}, "Price"), facts(project, run))],
      ["runs", "Runs", project.runs.length && runsSection(project)],
      ["shots", "Shots", shots.length && shotsSection(project, run, shots)],
      ["storage", "Storage", project.files.length && storageSection(project)],
      ["stills", "Stills", picturesSection(project)],
      ["files", "Source", project.files.length && filesSection(project)],
      ["commands", "Commands", commandsSection(project)],
    ].filter(([, , node]) => node);
    return [
      h("header.project-head", {},
        h("a.back", { href: path(bucket) }, icon("back"), "Projects"),
        h("h1", {}, project.name),
        h("nav.anchors", { "aria-label": "On this page" }, sections.map(([id, text]) => h("button", { type: "button", onclick: () => document.getElementById(id).scrollIntoView({ behavior: "smooth" }) }, text)))),
      onAir,
      sections.map(([, , node]) => node),
    ];
  }

  const results = ({ films, pictures }) => [films.length > 1 ? `the ${films.length} films` : films.length && "the film", pictures.length > 1 ? `the ${pictures.length} pictures` : pictures.length && "the picture"].filter(Boolean).join(" and ");

  function facts(project, run) {
    const made = madeWords(project.makes), cycles = run && [run.engineName, run.samples && `${run.samples} samples`].filter(Boolean).join(", ");
    return h("aside.facts", {},
      h("div.price", {}, project.onlyMakes ? [h("b", {}, usd(project.resultCost)), h("span", {}, `for ${made}`), h("small", {}, MADE_COST)] : results(project) && [h("b", {}, filmMoney(project)), h("span", {}, `for ${results(project)} as ${project.films.length + project.pictures.length > 1 ? "they are" : "it is"} now`), h("small", {}, project.resultCost === null ? "Some of the runs left no price" : `Each ${project.films.length ? "frame" : "picture"} once, whichever run made it, and the finishing`)],
        h("p", {}, h("strong", {}, money(project)), ` with all tests and versions, ${count(project.runs.length, "run")}`)),
      h("div.spent", {}, spendBar(project.spend)),
      h("dl", {},
        row(run?.draft ? "Draft" : "Film", run?.seconds && `${duration(run.seconds)}, ${[height(run), run.fps && `${run.fps} fps`].filter(Boolean).join(", ")}`),
        project.pictures.length > 0 && row("Pictures", String(project.pictures.length), pictureSizes(project)),
        row("Made", made),
        row("Look", cycles),
        row("Last render", run?.time && duration(run.time), run?.cost !== null && run?.cost !== undefined && usd(run.cost)),
        row("Stored", bytes(project.size), `${bytes(project.freeable)} can be freed`),
        row("Last activity", ago(project.last))),
      run?.problems?.length > 0 && h("p.problem", {}, icon("warn"), `Delivery check: ${run.problems.join("; ")}`),
      h("a.button", { href: `${path(bucket, "~clean")}?p=${encodeURIComponent(project.name)}` }, icon("broom"), "Clean up"));
  }

  // ---- runs

  function runsSection(project) {
    const costly = Math.max(...project.runs.map((run) => run.cost ?? 0));
    const row = (run) => {
      const { guess } = run;
      const over = guess?.usdMax && run.cost !== null && run.cost > guess.usdMax, late = guess?.timeMax && run.time && run.time > guess.timeMax;
      const status = run.live ? ["live", "Running"] : run.status === "done" ? ["", ""] : [run.status === "failed" ? "bad" : "", run.status === "failed" ? "Failed" : run.status === "stopped" ? "Stopped" : "Never ended"];
      const gpus = run.fleet.map(({ flavor, count: number }) => `${number > 1 ? `${number} × ` : ""}${flavor}`).join(" + ") || (run.cpu ? "CPU only" : "");
      return h("tr", { class: run.film && run.current ? "is-film" : "" },
        h("th", { scope: "row" }, h("span.kind", {}, h("b", {}, kindOf(run)), run.film && h("small", {}, run.current ? "current" : "replaced"), status[1] && h("small", { class: `state ${status[0]}` }, status[1])), h("time", {}, when(run.launched))),
        h("td", {}, gpus, h("small", {}, [run.rendered !== null && !MAKES.has(run.kind) && count(run.rendered, run.ofPictures ? "picture" : "frame"), run.reused > 0 && `${run.reused} reused`, madeBy(project, run)].filter(Boolean).join(", "))),
        h("td", {}, [run.engineName, height(run)].filter(Boolean).join(", "), run.samples && h("small", {}, `${run.samples} samples`)),
        h("td.number", {}, run.time ? duration(run.time) : "", guess && h("small", { class: late ? "over" : "" }, `announced ${duration(guess.time)}`)),
        h("td.number", {}, run.cost === null ? "not recorded" : usd(run.cost), guess && h("small", { class: over ? "over" : "" }, `announced ${said(guess)}`)),
        h("td.versus", {}, h("div.bullet", { tabindex: "0", "data-tip": `${usd(run.cost)}${guess ? `\nAnnounced ${said(guess)}` : "\nNo estimate recorded"}`, "aria-label": `${usd(run.cost)}${guess ? `, announced ${usd(guess.usd)}` : ""}` },
          h("i", { style: { width: `${costly ? (100 * (run.cost ?? 0)) / Math.max(costly, 0.01) : 0}%` } }), guess && h("em", { style: { left: `${Math.min(100, (100 * guess.usd) / Math.max(costly, 0.01))}%` } }))),
        h("td", {}, h("button.icon-button", { type: "button", "aria-label": `Details of ${run.id}`, title: "Details", onclick: () => runDialog(project, run) }, icon("more"))));
    };
    const important = project.runs.filter((run) => run.film || run.live || MAKES.has(run.kind) || run.kind === "estimate" || run.draft || run.status === "failed"), all = project.runs;
    const body = h("tbody", {}, (all.length > 12 && important.length ? important : all).map(row));
    const more = all.length > 12 && important.length && important.length < all.length ? h("button.button.quiet", { type: "button", onclick: () => { fill(body, all.map(row)); more.remove(); } }, `Show the ${all.length - important.length} others, stills and animatics`) : null;
    return h("section", { id: "runs" }, h("h2", {}, "Runs"), h("p.lead", {}, `${count(all.length, "run")} in ${duration(project.time)} of waiting. The bar is the real price, the line is what was announced before.`),
      h("div.scroll", { tabindex: "0", role: "region", "aria-label": "Runs" }, h("table.runs", {}, h("thead", {}, h("tr", {}, ["Run", "Machines", "Look", "Time", "Price", "", ""].map((text, index) => h("th", { scope: "col", class: index === 3 || index === 4 ? "number" : "" }, text)))), body)), more);
  }

  /** What a run of assets or songs made, or what it moved */
  const madeBy = (project, run) => MAKES.has(run.kind) && (project.makes.filter((make) => make.takes.some((take) => take.run === run.id)).map((make) => make.name).join(", ") || run.slug);

  function runDialog(project, run) {
    const pick = project.gallery().filter((item) => item.id === run.id);
    dialog(`${kindOf(run)}, ${when(run.launched)}`, h("p.fine", {}, run.id),
      run.reason && h("pre.reason", {}, run.reason), run.warnings.length > 0 && h("ul", {}, run.warnings.map((text) => h("li", {}, text))),
      run.images.length > 0 && h("div.strip.small", {}, run.images.slice(0, 40).map((one, index) => print(source, one, shapeOf(one), () => look(source, run.images, index)))),
      !run.images.length && pick.length > 0 && h("div.gallery", {}, pick.slice(0, 24).map((item) => shot(item))),
      run.command && command(run.command, "As it was typed"), command(`${prefix()}hf blender status ${quote(name)} ${quote(run.id)}`, "Its report"),
      command(`hf buckets sync ${quote(`hf://buckets/${bucket}/${name}/runs/${run.id}/out`)} ${quote(`./${name}-${run.slug}`)}`, "Its files"));
  }

  // ---- shots

  function shotsSection(project, run, shots) {
    const top = shots.reduce((best, one) => ((one.usd ?? 0) > (best?.usd ?? 0) ? one : best), null);
    const lead = top?.share && shots.length > 1 ? `${top.name} takes ${Math.round(100 * top.share)}% of the GPU money of this film: ${duration(top.seconds)} per frame.` : `${count(shots.length, "shot")} in this film.`;
    return h("section", { id: "shots" }, h("h2", {}, "Shots"), h("p.lead", {}, lead),
      h("ol.shots", {}, shots.map((one) => h("li", { class: one === top && shots.length > 1 ? "top-shot" : "" },
        one.picture ? picture(source, one.picture, one.name, { shrink: true }) : h("div.picture.blank", {}, h("span", {}, "Frames deleted")),
        h("div", {}, h("h3", {}, one.name), h("b", {}, one.usd === null ? "not recorded" : usd(one.usd))),
        h("span.meter", { "data-tip": one.share === null ? undefined : `${Math.round(100 * one.share)}% of the film\n${usd(one.usd)}` }, h("i", { style: { width: `${100 * (one.share ?? 0)}%` } })),
        h("p", {}, [count(one.frames, "frame"), one.seconds !== null && `${one.seconds.toFixed(1)} s each`, one.gpu].filter(Boolean).join(", "))))));
  }

  // ---- storage

  function storageSection(project) {
    const plan = project.analysis.hasFilm ? project.plan("films") : project.plan("tidy"), held = project.analysis.items.filter((item) => item.category === "takes_unused");
    const has = (kind) => project.makes.some((make) => make.kind === kind), stay = [project.films.length > 0 && "films", project.pictures.length > 0 && "pictures", has("asset") && "assets", has("song") && "songs"].filter(Boolean).join(", the ") || "films";
    return h("section", { id: "storage" }, h("h2", {}, "Storage"),
      h("p.lead", {}, plan.bytes ? `${bytes(plan.bytes)} of ${bytes(project.size)} can go, hatched below. The ${stay} and their source stay.` : `${bytes(project.size)}. Nothing to clean here${project.analysis.refusals.length ? ` for now: ${project.analysis.refusals[0].text}` : "."}`),
      reelBar(project.reel, { big: true }), legend(PARTS.filter(([id]) => project.reel[id].files).map(([id, text, slot]) => [text, slot, project.reel[id].bytes, count(project.reel[id].files, "file")]), bytes),
      held.length > 0 && h("p.fine", {}, `The takes you did not choose hold ${bytes(total(held))}. They stay, unless you tick them in Clean up.`),
      project.analysis.notes.filter((note) => !(project.onlyMakes && note.code === "nofilm")).map((note) => h("p.fine", {}, note.text)));
  }

  // ---- pictures

  const shot = (item) => h("button.shot", { type: "button", "aria-label": `Open ${item.path.split("/").pop()}`, onclick: () => open(item) }, isVideo(item.path) ? h("div.picture.blank", {}, icon("play"), h("span", {}, item.path.split("/").pop())) : picture(source, item.path), h("span", {}, item.path.split("/").pop()));

  function open(item) {
    const media = h("div.lightbox");
    dialog(item.path.split("/").pop(), media, h("p.row", {}, h("span.fine", {}, `${item.run ? `${kindOf(item.run)}, ${when(item.run.launched)}, ` : ""}${bytes(item.size)}`), h("button.button.quiet", { type: "button", onclick: () => download(source, item.path).catch((error) => toast(error.message, true)) }, icon("down"), "Download")));
    source.url(item.path).then((url) => media.append(isVideo(item.path) ? h("video", { src: url, controls: true, playsInline: true }) : h("img", { src: url, alt: item.path.split("/").pop(), referrerpolicy: "no-referrer" })), (error) => media.append(h("p.no-film", {}, error.message)));
  }

  function picturesSection(project) {
    const items = project.gallery().filter((item) => isPicture(item.path) || item.run?.test);
    if (!items.length) return null;
    const grid = h("div.gallery", {}, items.slice(0, 18).map(shot));
    const more = items.length > 18 ? h("button.button.quiet", { type: "button", onclick: () => { for (const item of items.slice(18, 300)) grid.append(shot(item)); more.remove(); } }, `Show ${items.length - 18} more`) : null;
    return h("section", { id: "stills" }, h("h2", {}, "Stills and drafts"), h("p.lead", {}, "Stills, posters, contact sheets, animatics and drafts, the latest first."), grid, more);
  }

  // ---- source and notes

  function filesSection(project) {
    const files = project.sources(), run = project.lead ?? project.runs[0], base = run && `${name}/runs/${run.id}/`;
    const of = (folder) => files.filter((file) => base && file.path.startsWith(`${base}${folder}/`));
    const film = of("film"), chosen = (film.length ? film : of("source")).slice(0, 400);
    const page = files.find((file) => file.path === `${name}/PROJECT.md`);
    const list = [...(page ? [page] : []), ...chosen, ...files.filter((file) => /^[^/]+\/(audio|assets)\//.test(file.path)).slice(0, 100), ...files.filter((file) => base && file.path === `${base}run.json`)];
    if (!list.length) return null;
    const view = h("div.viewer", { tabindex: "0", role: "region", "aria-label": "File" });
    const buttons = new Map();
    const show = async (file) => {
      for (const [one, button] of buttons) button.setAttribute("aria-current", String(one === file));
      const short = file.path.slice(name.length + 1);
      const head = h("header", {}, h("span", {}, short), h("button.icon-button", { type: "button", "aria-label": "Download", title: "Download", onclick: () => download(source, file.path).catch((error) => toast(error.message, true)) }, icon("down")));
      fill(view, head, h("p.fine", {}, "Reading…"));
      try {
        if (isPicture(short)) return fill(view, head, h("img", { src: await source.url(file.path), alt: short, referrerpolicy: "no-referrer" }));
        if (/\.(ogg|mp3|wav|flac|m4a)$/i.test(short)) return fill(view, head, h("audio", { src: await source.url(file.path), controls: true }));
        if (!/\.(md|py|toml|json|txt|csv|ya?ml|log|glsl|osl|srt|vtt)$/i.test(short)) return fill(view, head, h("p.fine", {}, `${bytes(file.size)}. This kind of file has no preview.`));
        const text = await source.text(file.path);
        fill(view, head, short.endsWith(".md") ? markdown(text) : h("pre", { tabindex: "0" }, code(text.slice(0, 300000))));
      } catch (error) {
        fill(view, head, h("p.fine", {}, error.message));
      }
    };
    const tree = h("div.tree", {}, list.map((file) => {
      const button = h("button", { type: "button", onclick: () => show(file) }, h("span", {}, file.path.slice(name.length + 1).replace(/^runs\/[^/]+\/(film|source)\//, "")), h("small", {}, bytes(file.size)));
      buttons.set(file, button);
      return button;
    }));
    return lazy(h("section", { id: "files" }, h("h2", {}, "Source"), h("p.lead", {}, run && !MAKES.has(run.kind) ? `Notes of the project, and the exact source of its last ${run.ofPictures ? "pictures" : "film"}.` : "Notes of the project, and its files."), h("div.files", {}, tree, view)), () => show(list[0]));
  }

  // ---- commands

  const prefix = () => (bucket.endsWith("/blender-projects") && bucket.split("/")[0] === library.source.session?.user.name ? "" : `HF_BLENDER_BUCKET=${bucket} `);

  /** Said beside a take that is not the chosen one */
  const commands = { use: (make, take) => `${prefix()}hf blender assets pick ${quote(make.name)} take-${take.number} --project ${quote(name)}${project.makes.some((other) => other.kind !== make.kind && other.name === make.name) ? ` --kind ${make.kind}` : ""}` };

  function commandsSection(project) {
    const run = project.lead, main = run?.videos[0];
    const folder = run && project.files.some((file) => file.path.startsWith(`${name}/runs/${run.id}/film/`)) ? "film" : "source";
    return h("section", { id: "commands" }, h("h2", {}, "Commands"), h("p.lead", {}, "For your terminal, or your agent."),
      project.pictures.length > 0 && command(`hf buckets sync ${quote(`hf://buckets/${bucket}/${name}/latest/images`)} ${quote(`./${name}-pictures`)}`, "Get the pictures"),
      [["asset", "assets"], ["song", "audio"]].filter(([kind]) => project.makes.some((make) => make.kind === kind)).map(([kind, folder]) => command(`hf buckets sync ${quote(`hf://buckets/${bucket}/${name}/${folder}`)} ${quote(`./${name}/${folder}`)} --exclude '*/takes/*'`, `Get the ${kind}s, without the other takes`)),
      main && command(`hf buckets cp ${quote(`hf://buckets/${bucket}/${main.path}`)} ${quote(`${name}${run.draft ? "-draft" : ""}.mp4`)}`, run.draft ? "Get the draft" : "Get the film"),
      run && command(`hf buckets sync ${quote(`hf://buckets/${bucket}/${name}/runs/${run.id}/${folder}`)} ${quote(`./${name}`)}`, "Get its source, to go on"),
      run && command(folder === "film" ? `${prefix()}hf blender render ${quote(`./${name}`)} --project ${quote(name)}` : run.command ?? `${prefix()}hf blender status ${quote(name)}`, folder === "film" ? "Render again: only what changed" : "As it was made"),
      command(`${prefix()}hf blender clean ${quote(name)} --level films --dry-run`, "The same cleanup, in the terminal"));
  }

  async function tick() {
    const project = library.projects.get(name);
    if (!document.hidden && project?.ready && project.live.length) await library.refreshLive([project]).catch(() => {});
    if (timer !== null) timer = setTimeout(tick, 10000);
  }
  library.addEventListener("change", draw);
  draw();
  timer = setTimeout(tick, 10000);
  return { node: root, title: name, stop: () => { songs?.stop(); clearTimeout(timer); timer = null; library.removeEventListener("change", draw); } };
}
