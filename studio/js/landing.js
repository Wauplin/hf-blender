// What you see before you sign in, and before your first film.
import * as auth from "./auth.js";
import { command, copy, h, icon, toast } from "./dom.js";
import { calm } from "./parts.js";

const REPO = "https://github.com/Wauplin/hf-blender";
const FILM = "https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1";
const SIZES = { xl: [290, 48], lg: [246, 36] };

/** The official button of Hugging Face, unmodified: the white one on the dark page, the dark one on the light page (style.css). */
export function signInButton(size = "xl") {
  const [width, height] = SIZES[size];
  const faces = [["", "on-dark"], ["-dark", "on-light"]].map(([kind, where]) => h("img", { class: where, src: `./badges/sign-in-with-huggingface-${size}${kind}.svg`, alt: "Sign in with Hugging Face", width, height }));
  if (auth.framed()) return h("a.sign-in", { href: `${auth.home()}${location.hash}`, title: "Opens the full page first" }, faces); // Hugging Face refuses to sign in inside a frame
  return h("button.sign-in", { type: "button", onclick: () => (auth.clientId() ? auth.signIn().catch((error) => toast(error.message, true)) : toast("Signing in works on the published page only.", true)) }, faces);
}

const GIVES = [
  ["grid", "All your films in one place", "The studio finds your blender-projects bucket. Watch every project and compare the versions of a film."],
  ["price", "What each one cost", "Price and time of the film, of every test before it, and of each shot."],
  ["play", "What is rendering now", "Frames done, money spent so far, time left."],
  ["broom", "Space back when you are done", "Frames are heavy. See exactly what would go, then delete it. The latest version of each film always stays."],
];

const ASKS = [
  ["When you sign in", "To read. Hugging Face has no permission for a single bucket, so it covers all your repositories. The studio lists your buckets and opens the Blender one."],
  ["When you delete", "To write. Asked at the moment you confirm a cleanup, given back right after."],
  ["If you want", "To see your jobs and stop them. The rest works without it."],
];

/** problem: why the last sign-in did not work. place: what an address that was opened signed out names. */
export function landingView({ problem, place }) {
  const film = calm() ? null : h("video", { src: `${FILM}-small.mp4`, muted: true, loop: true, playsInline: true, autoplay: true, "aria-hidden": "true" });
  film?.addEventListener("playing", () => film.classList.add("on"), { once: true });
  return h("div.landing", {},
    h("section.hero", {},
      h("div", {}, h("h1", {}, "See your films. Know their price. Free the space."),
        h("p", {}, "The studio shows everything that you made in Blender with ", h("span.name", {}, "hf-blender"), "."),
        problem && h("div.notice.bad", { role: "alert" }, icon("warn"), h("div", {}, h("b", {}, "You are not signed in."), h("p", {}, problem))),
        h("div.sign-in-row", {}, signInButton()),
        h("p.fine", {}, place ? ["Next: ", h("b", {}, place), ". "] : null, "It asks to read. Nothing can be deleted until you allow it.")),
      h("a.hero-film", { href: `${FILM}.mp4`, "aria-label": "Watch Paper Plane, a film made with hf-blender" }, h("span.screen", {}, h("img", { src: `${FILM}-poster.jpg`, alt: "", width: 1920, height: 1080 }), film),
        h("span.hero-caption", {}, h("b", {}, "Paper Plane"), h("span", {}, "made with hf-blender")))),
    h("section", {}, h("h2", {}, "Once you are signed in"),
      h("ul.gives", {}, GIVES.map(([mark, name, text]) => h("li", {}, icon(mark), h("h3", {}, name), h("p", {}, text))))),
    h("section.trust", {}, h("div", {}, h("h2", {}, "What it asks for"),
      h("p", {}, "There is no server behind this page and no analytics. Your browser talks to Hugging Face, and to nobody else. It keeps the records of your runs to open faster, and erases them when you sign out.")),
      h("dl.asks", {}, ASKS.map(([when, text]) => h("div", {}, h("dt", {}, when), h("dd", {}, text))))),
    h("section.promo", {}, h("div", {}, h("h2", {}, "No film yet?"),
      h("p", {}, "With hf-blender, your coding agent makes a Blender video on Hugging Face Jobs, and tells you the price before you pay. No Blender and no GPU on your machine.")),
      h("div", {}, command("hf extensions install Wauplin/hf-blender", "Install it"),
        h("p.row", {}, h("a.button", { href: REPO }, "hf-blender on GitHub", icon("arrow"))))),
    h("section.again", {}, signInButton("lg")));
}

const PROMPT = `Read https://raw.githubusercontent.com/Wauplin/hf-blender/main/skills/hf-blender/SKILL.md and follow it.
Make me a 10-second video: <what it shows, for whom, the mood, where it will be posted>.
Show me stills first. Tell me the price and the time before the final render. Stay under $3 in total.`;

/** Signed in, and nothing to show yet: how to make the first film. */
export function firstFilm(title, text, ...more) {
  return h("div.center.wide", {}, h("h1", {}, title), h("p", {}, text),
    h("div.command.block", {}, h("span.command-label", {}, "For your agent"), h("pre", {}, PROMPT), h("button.icon-button", { type: "button", "aria-label": "Copy the prompt", onclick: () => copy(PROMPT) }, icon("copy"))),
    command("hf extensions install Wauplin/hf-blender && hf blender init my-film", "Or yourself"), more);
}
