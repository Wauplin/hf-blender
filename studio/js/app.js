// The frame of the page: who you are, which bucket, which view.
import * as auth from "./auth.js";
import { bytes, command, copy, count, dialog, fill, h, icon, toast, tooltips } from "./dom.js";
import { Demo } from "./demo.js";
import { cache, Hub } from "./hub.js";
import { Library } from "./library.js";
import { cleanView } from "./clean.js";
import { homeView } from "./home.js";
import { liveView } from "./live.js";
import { projectView } from "./project.js";

export const app = { session: null, library: null, buckets: null };
const main = document.getElementById("main"), bar = document.getElementById("bar");
let leave = () => {}; // stops the view on screen

export const path = (bucket, ...rest) => `#/${[...bucket.split("/"), ...rest].map(encodeURIComponent).join("/").replaceAll("%7E", "~")}`;

function route() {
  const [place, query] = location.hash.replace(/^#\/?/, "").split("?");
  let parts = [];
  try { parts = place.split("/").filter(Boolean).map(decodeURIComponent); } catch { /* a broken link leads home */ }
  const demo = parts[0] === "~demo";
  const [page, ...rest] = parts.slice(demo ? 1 : 2);
  return { bucket: demo ? "~demo" : parts.length >= 2 ? parts.slice(0, 2).join("/") : null, page, rest, query: new URLSearchParams(query) };
}

const NAME = /^[\w.-]{1,96}\/[\w.-]{1,96}$/;

async function show() {
  leave();
  leave = () => {};
  document.querySelectorAll("dialog").forEach((box) => box.close());
  const { bucket, page, query } = route();
  if (!bucket && !app.session) return open("~demo", () => homeView(app, { hero: true }));
  if (!bucket) return choose();
  if (bucket !== "~demo" && !NAME.test(bucket)) return gone("This address does not name a bucket.");
  if (bucket !== "~demo" && !app.session) return gate(bucket, page);
  return open(bucket, () => (!page ? homeView(app, {}) : page === "~clean" ? cleanView(app, query) : page === "~live" ? liveView(app) : projectView(app, page)));
}

function open(bucket, view) {
  if (app.library?.source.bucket !== bucket) {
    const source = bucket === "~demo" ? new Demo() : new Hub(app.session, bucket);
    source.onExpired = expired;
    app.library = new Library(source);
    app.library.addEventListener("change", () => drawNumbers());
    app.library.load();
  }
  drawBar();
  const { node, stop, title } = view();
  leave = stop ?? leave;
  document.title = title ? `${title} · hf-blender studio` : "hf-blender studio";
  fill(main, node);
  main.classList.remove("enter");
  void main.offsetWidth;
  main.classList.add("enter");
  scrollTo(0, 0);
}

// ---- which bucket

async function findBuckets() {
  const { name, orgs } = app.session.user;
  app.buckets ??= await Hub.buckets(app.session, [name, ...orgs]);
  const score = (one) => (one.id === `${name}/blender-projects` ? 0 : one.id.endsWith("/blender-projects") ? 1 : one.id.split("/")[1].includes("blender") ? 2 : 3);
  return app.buckets.filter((one) => NAME.test(one.id ?? "")).map((one) => ({ ...one, score: score(one) })).sort((a, b) => a.score - b.score || b.size - a.size);
}

async function choose() {
  drawBar();
  fill(main, h("div.center", {}, h("div.spinner"), h("p", {}, "Looking for your Blender bucket")));
  const buckets = await findBuckets();
  if (route().bucket) return;
  const sure = buckets.filter((one) => one.score === 0), likely = buckets.filter((one) => one.score < 3);
  const pick = sure[0] ?? (likely.length === 1 && likely[0].score === 1 ? likely[0] : null);
  if (pick) return location.replace(path(pick.id));
  fill(main, likely.length ? h("div.center.wide", {}, h("h1", {}, "Which bucket?"), h("p", {}, "Several could hold Blender projects."), bucketList(likely)) : start());
}

const PROMPT = `Read https://raw.githubusercontent.com/Wauplin/hf-blender/main/skills/hf-blender/SKILL.md and follow it.
Make me a 10-second video: <what it shows, for whom, the mood, where it will be posted>.
Show me stills first. Tell me the price and the time before the final render. Stay under $3 in total.`;

function start() {
  return h("div.center.wide", {},
    h("h1", {}, "No Blender bucket yet"),
    h("p", {}, "The first video makes it. Ask your coding agent, or install the command line."),
    h("div.command.block", {}, h("span.command-label", {}, "For your agent"), h("pre", {}, PROMPT), h("button.icon-button", { type: "button", "aria-label": "Copy the prompt", onclick: () => copy(PROMPT) }, icon("copy"))),
    command("hf extensions install Wauplin/hf-blender && hf blender init my-film", "Or yourself"),
    h("p.row", {}, h("a.button", { href: "#/~demo" }, "See the demo"), h("button.button.quiet", { type: "button", onclick: pickBucket }, "My projects are in another bucket")));
}

const bucketList = (buckets) => h("ul.buckets", {}, buckets.map((one) => h("li", {}, h("a", { href: path(one.id) }, h("b", {}, one.id), h("span", {}, `${bytes(one.size ?? 0)}, ${count(one.totalFiles ?? 0, "file")}, ${one.private ? "private" : "public"}`)))));

function pickBucket() {
  const input = h("input", { type: "text", id: "bucket", placeholder: "owner/name", autocomplete: "off", spellcheck: "false" });
  const list = h("div", {}, h("div.spinner"));
  const box = dialog("Open a bucket", list,
    h("form.field", { onsubmit: (event) => { event.preventDefault(); const name = input.value.trim().replace(/^(hf:\/\/|https:\/\/huggingface\.co\/)buckets\//, ""); if (NAME.test(name)) { box.close(); location.hash = path(name); } else toast("A bucket is written owner/name.", true); } },
      h("label", { htmlFor: "bucket" }, "Another one, by its name"), h("div.row", {}, input, h("button.button", {}, "Open"))),
    h("p.fine", {}, "An organization is missing? Sign out, sign in again, and tick it on the page of Hugging Face."));
  box.addEventListener("click", (event) => event.target.closest("a[href^='#']") && box.close());
  findBuckets().then((buckets) => {
    const likely = buckets.filter((one) => one.score < 3), others = buckets.filter((one) => one.score === 3);
    fill(list, likely.length ? bucketList(likely) : h("p", {}, "No bucket with Blender in its name."), others.length > 0 && h("details", {}, h("summary", {}, `${others.length} other buckets`), bucketList(others)));
  });
}

// ---- signed out

export function signInButton(text = "Sign in with Hugging Face") {
  if (auth.framed()) return h("a.button.main", { href: `${auth.home()}${location.hash}` }, "Open the full page to sign in", icon("arrow"));
  return h("button.button.main", { type: "button", onclick: () => (auth.clientId() ? auth.signIn().catch((error) => toast(error.message, true)) : toast("Sign-in works on the published page only.", true)) }, text);
}

function gate(bucket, page) {
  drawBar();
  fill(main, h("div.center.wide", {}, h("h1", {}, page && !page.startsWith("~") ? page : bucket), h("p", {}, "Sign in to open it. The studio asks to read only, and nothing leaves your browser except to huggingface.co."),
    h("p.row", {}, signInButton(), h("a.button.quiet", { href: "#/~demo" }, "See the demo"))));
}

function gone(text) {
  drawBar();
  fill(main, h("div.center", {}, h("h1", {}, "Nothing here"), h("p", {}, text), h("a.button", { href: "#/" }, "Home")));
}

function expired() {
  if (!app.session) return;
  app.session = null;
  auth.signOut();
  cache.clear();
  dialog("Your session has ended", h("p", {}, "Sign in again to go on. Nothing that was running is lost: a cleanup starts again where it stopped."), h("p.row", {}, signInButton("Sign in again")));
}

async function signOut() {
  auth.signOut();
  await cache.clear();
  location.assign(auth.home());
}

// ---- the bar

const numbers = h("span.nav-count");
function drawNumbers() {
  const live = app.library?.list.filter((project) => project.ready).reduce((sum, project) => sum + project.live.length, 0) ?? 0;
  fill(numbers, live ? String(live) : "");
  numbers.classList.toggle("on", live > 0);
}

function drawBar() {
  const { bucket, page } = route();
  const open = bucket ?? (app.session ? null : "~demo");
  const link = (to, text, name, extra) => h("a", { href: path(open, ...(to ? [to] : [])), "aria-current": (to ? page === to : !page || !page.startsWith("~")) ? "page" : null }, icon(name), h("span", {}, text), extra);
  const theme = h("button.icon-button", { type: "button", "aria-label": "Light or dark", title: "Light or dark", onclick: () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("studio.theme", next); } catch { /* not kept */ }
    fill(theme, icon(next === "dark" ? "sun" : "moon"));
  } }, icon(document.documentElement.dataset.theme === "dark" ? "sun" : "moon"));
  fill(bar,
    h("header.bar", {},
      h("a.brand", { href: open ? path(open) : "#/", "aria-label": "hf-blender studio, home" }, h("svg", { viewBox: "0 0 32 24", "aria-hidden": "true" }, h("path.screen", { d: "M1 1h30v22H1z" }), h("path.hole", { d: "M12 6.5v11l9-5.500z" })), h("span", {}, "hf-blender ", h("b", {}, "studio"))),
      open === "~demo" ? h("span.where.demo", { title: "Sample data from public films" }, "Demo") : open && h("button.where", { type: "button", onclick: pickBucket, title: "Change bucket" }, h("span", {}, open), icon("chevron")),
      open && h("nav", { "aria-label": "Views" }, link("", "Projects", "grid"), link("~clean", "Clean up", "broom"), link("~live", "Live", "play", numbers)),
      h("div.end", {}, theme, app.session ? h("button.avatar", { type: "button", onclick: account, "aria-label": "Account and permissions" }, app.session.user.name.slice(0, 1).toUpperCase()) : signInButton("Sign in"))));
  drawNumbers();
}

function account() {
  const row = (kind, name, text) => h("li", {}, icon(kind === "read" || auth.held(kind) ? "check" : "lock"), h("div", {}, h("b", {}, name), h("span", {}, text)),
    kind !== "read" && auth.held(kind) && h("button.button.quiet", { type: "button", onclick: () => { auth.drop(kind); box.close(); toast("Given back"); } }, "Give back"));
  const box = dialog(app.session.user.name,
    h("ul.grants", {},
      row("read", "Read your buckets", `Until ${new Date(app.session.expires).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false })}, in this tab only.`),
      row("write", "Delete files", auth.held("write") ? "Held in memory until you close or reload the page." : "Asked when you clean. Never before."),
      row("jobs", "See and stop jobs", auth.held("jobs") ? "Held in memory until you close or reload the page." : "Optional. Asked from the Live page.")),
    h("p.fine", {}, "No server and no analytics: your browser talks to huggingface.co, and nobody else. Records of runs are kept in this browser to open faster, and erased when you sign out."),
    h("p.row", {}, h("button.button", { type: "button", onclick: signOut }, "Sign out"), h("a.button.quiet", { href: "https://huggingface.co/settings/connected-applications" }, "Permissions on Hugging Face"), h("a.button.quiet", { href: "https://github.com/Wauplin/hf-blender/tree/main/studio" }, "Source")));
}

// ---- start

tooltips();
addEventListener("hashchange", show);
document.querySelector(".skip").addEventListener("click", (event) => { event.preventDefault(); main.focus(); });
try {
  app.session = await auth.finish();
} catch (error) {
  toast(error.message, true);
}
if (!app.session) cache.clear();
show();
