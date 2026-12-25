// What runs now, and what it has cost so far.
import { path } from "./app.js";
import { picturesOnAir, shotsOnAir } from "./arrivals.js";
import * as auth from "./auth.js";
import { command, count, duration, fill, h, icon, toast, usd } from "./dom.js";
import { LABELS } from "./hub.js";
import { progressOf } from "./model.js";

const EVERY = 10000;

export function liveView({ library }) {
  const { source } = library, root = h("div.live"), jobsBox = h("section.jobs");
  const arrivals = new Map(); // {run id: its shots}, kept from one drawing to the next
  let timer = null;

  function draw() {
    const live = library.list.filter((project) => project.ready).flatMap((project) => project.live.map((run) => ({ project, run })));
    const lonely = library.jobs.filter((job) => !live.some(({ run }) => run.id === job.labels?.run));
    fill(root, h("h1", {}, "Live"),
      h("p.lead", {}, library.state === "loading" ? "Reading your projects…" : live.length ? "From the reports that the runs write in your bucket every few seconds." : "Nothing is running. A run appears here as soon as your agent starts it."),
      live.map(({ project, run }) => card(project, run)),
      lonely.length > 0 && h("section.jobs", {}, h("h2", {}, "Other hf-scene jobs"), h("ul.job-list", {}, lonely.map((job) => h("li", {}, h("b", {}, job.labels?.project ?? job.labels?.group ?? "no project"), h("span", {}, [job.labels?.role === "run" && "own command", job.labels?.run ?? job.id, job.flavor].filter(Boolean).join(", ")), h("button.button.quiet", { type: "button", onclick: () => stop([job]) }, icon("stop"), "Stop"))))),
      jobsBox);
    if (!live.length && !library.jobs.length && library.state === "ready") root.append(command("hf scene status", "In the terminal"));
    drawJobs(live.length);
  }

  function card(project, run) {
    const { progress, guess } = run, elapsed = Date.now() / 1000 - run.launched;
    const jobs = library.jobs.filter((job) => job.labels?.run === run.id);
    const own = run.kind === "run"; // somebody's own command: it says nothing of its frames
    if (!arrivals.has(run.id)) arrivals.set(run.id, shotsOnAir(source));
    const share = progress.total ? progress.done / progress.total : 0;
    const silent = progress.updated && Date.now() / 1000 - progress.updated > 180;
    const number = (value, name, note) => h("div.figure", {}, h("b", {}, value), h("span", {}, name), note && h("small", {}, note));
    return h("article.run-card", {},
      h("header", {}, h("i.dot"), h("h2", {}, h("a", { href: path(source.bucket, project.name) }, project.name)), run.draft && h("span.badge.draft", {}, "Draft"), h("span", {}, own ? "own command" : progress.stage), h("span.fine", {}, run.id)),
      h("div.figures", {},
        !own && number(`${Math.floor(100 * share)}%`, progress.total ? progressOf(run) : run.ofPictures ? "no picture yet" : "no frame yet"),
        number(usd(run.cost), "so far", run.cap ? `stops at ${usd(run.cap)}` : guess && `announced ${usd(guess.usd)}`),
        number(duration(Math.round(elapsed)), "since launch", guess && `announced ${duration(guess.time)}`),
        own ? number(String(jobs.length || run.fleet.reduce((sum, one) => sum + one.count, 0) || "–"), "jobs") : number(progress.left === null ? "–" : duration(Math.round(progress.left)), "left, about", `${count(progress.workers, "machine")} at work`)),
      !own && h("div.meter.big", { role: "progressbar", "aria-label": `${run.ofPictures ? "Pictures" : "Frames"} of ${project.name}`, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": Math.floor(100 * share) }, h("i", { style: { width: `${100 * share}%` } })),
      run.ofPictures ? picturesOnAir(run) : arrivals.get(run.id)(run),
      silent && h("p.problem", {}, icon("warn"), `Its last report is ${duration(Date.now() / 1000 - progress.updated)} old. Look at its jobs.`),
      h("div.row", {}, jobs.length > 0 ? h("button.button", { type: "button", onclick: () => stop(jobs) }, icon("stop"), `Stop its ${count(jobs.length, "job")}`) : command(`hf scene stop ${run.id}`, "Stop it"),
        h("p.fine", {}, `Finished ${run.ofPictures ? "pictures" : "frames"} are kept: the same command goes on from there.`)));
  }

  function drawJobs() {
    const token = auth.held("jobs");
    if (library.active) return fill(jobsBox, h("p.fine", {}, `${count(library.jobs.length, "job")} at work now, according to the Jobs API.`));
    fill(jobsBox, h("h2", {}, "See the jobs, and stop them from here"),
      h("p", {}, "Progress and spend above come from your bucket: they need no other permission. With access to Jobs, this page lists the machines and can stop them."),
      h("p.fine", {}, "Hugging Face has no permission that only stops jobs: this one could also start them, which costs money. The studio never does, and forgets the permission when you close or reload the page."),
      h("button.button", { type: "button", onclick: () => connect(token) }, token ? "Show the jobs" : "Allow access to Jobs"));
  }

  async function connect(held) {
    try {
      await library.readJobs(held ?? (await auth.grant("jobs")));
      draw();
    } catch (error) {
      toast(error.message, true);
    }
  }

  async function stop(jobs) {
    const token = auth.held("jobs");
    if (!token) return toast("The access to Jobs has ended. Allow it again.", true);
    if (!confirm(`Stop ${count(jobs.length, "job")}? Finished frames are kept.`)) return;
    // workers last: without its coordinator a worker leaves by itself
    const results = await Promise.allSettled(jobs.map((job) => (LABELS.some((label) => job.labels?.[label] === "1") ? source.cancel(job, token) : null)));
    const failed = results.filter((result) => result.status === "rejected").length;
    toast(failed ? `${count(failed, "job")} could not be stopped. In the terminal: hf scene stop` : "Stopped. Nothing more is billed after this minute.", failed > 0);
    await library.readJobs(token);
    await library.refreshLive();
  }

  async function tick() {
    if (!document.hidden && library.state === "ready") {
      const token = auth.held("jobs");
      await Promise.allSettled([library.refreshLive(), library.active && token ? library.readJobs(token) : null]);
    }
    timer = setTimeout(tick, EVERY);
  }
  let waiting = false;
  const later = () => { if (!waiting) { waiting = true; requestAnimationFrame(() => { waiting = false; if (!root.contains(document.activeElement) || document.activeElement.tagName !== "BUTTON") draw(); }); } };
  library.addEventListener("change", later);
  draw();
  timer = setTimeout(tick, 1500);
  return { node: root, title: "Live", stop: () => { clearTimeout(timer); library.removeEventListener("change", later); } };
}
