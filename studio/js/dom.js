// Small helpers. Everything shown goes through h(): text nodes and a short list of attributes, never HTML.

const SVG = "http://www.w3.org/2000/svg";
const SVG_TAGS = new Set(["svg", "path", "circle", "rect", "line", "g"]);
const LINKS = /^(https:\/\/|#|blob:|\.\/)/;

/** h("a.button", { href, onclick, class, style: {…}, "aria-label": … }, children…) */
export function h(tag, props, ...children) {
  if (props === null || typeof props !== "object" || props instanceof Node || Array.isArray(props)) {
    children.unshift(props);
    props = {};
  }
  const [name, ...classes] = tag.split(".");
  const node = SVG_TAGS.has(name) ? document.createElementNS(SVG, name) : document.createElement(name);
  if (classes.length) node.setAttribute("class", classes.join(" "));
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) {
      if (typeof value === "function") node.addEventListener(key.slice(2), value);
    } else if (key === "class") node.setAttribute("class", [...classes, value].join(" "));
    else if (key === "style") for (const [property, one] of Object.entries(value)) node.style.setProperty(property, String(one));
    else if (key === "href" || key === "src" || key === "poster") {
      if (LINKS.test(String(value))) node.setAttribute(key, value); // no javascript:, no data:
    } else if (["checked", "disabled", "muted", "value", "loop", "playsInline", "indeterminate", "controls", "autoplay", "open", "hidden", "crossOrigin", "htmlFor"].includes(key))
      node[key] = value;
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  if (name === "a" && String(props.href).startsWith("https:")) {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
  add(node, children);
  return node;
}

export function add(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false || child === "") continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export const fill = (node, ...children) => {
  node.replaceChildren();
  return add(node, children);
};

const PATHS = {
  play: "M7 4.5v15l12-7.5z",
  pause: "M8.5 5v14M15.5 5v14",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5 20 20",
  copy: "M9 9h10v11H9zM5 15V4h10",
  check: "M4.5 12.5l5 5 10-11",
  close: "M6 6l12 12M18 6 6 18",
  down: "M12 4v12M6.5 11 12 16.5 17.5 11M5 20h14",
  arrow: "M5 12h14M13 6l6 6-6 6",
  back: "M19 12H5M11 6l-6 6 6 6",
  chevron: "M9 6l6 6-6 6",
  previous: "M15 6l-6 6 6 6",
  full: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
  fit: "M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4",
  moon: "M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  list: "M4 6h16M4 12h16M4 18h16",
  split: "M4 5h16v14H4zM12 3v18",
  price: "M12 3v18M16.5 7.5C15.5 6 14 5.5 12 5.5c-2.5 0-4.5 1.2-4.5 3.2 0 4.3 9.2 2.3 9.2 6.6 0 2-2 3.2-4.7 3.2-2.2 0-3.9-.8-4.9-2.3",
  broom: "M14 4 9.5 11.5M6 12.5l8 4.6-2 3.4H5.5L4 18z",
  lock: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3",
  warn: "M12 4 2.8 20h18.4zM12 10v4.5M12 17.2v.3",
  file: "M6 3h8l4 4v14H6zM14 3v4h4",
  stop: "M7 7h10v10H7z",
  refresh: "M19.5 12a7.5 7.5 0 1 1-2.2-5.3L20 9.4M20 4.5v5h-5",
  more: "M5 12h.01M12 12h.01M19 12h.01",
};
export const icon = (name) =>
  h("svg.icon", { viewBox: "0 0 24 24", "aria-hidden": "true" }, h("path", { d: PATHS[name] }));

// ---- words

export function bytes(value) {
  if (value < 1000) return `${value} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let index = -1;
  do { value /= 1000; index += 1; } while (value >= 999.5 && index < 3);
  return `${value < 10 && index > 0 ? value.toFixed(1) : Math.round(value)} ${units[index]}`;
}
export function usd(value) {
  if (value === null || value === undefined) return "unknown";
  if (value === 0) return "$0";
  if (value < 0.01) return "under $0.01";
  return `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
export function duration(seconds) {
  if (seconds === null || seconds === undefined) return "unknown";
  if (seconds < 90) return `${seconds < 10 && seconds % 1 ? seconds.toFixed(1) : Math.round(seconds)} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min${Math.round(seconds % 60) ? ` ${Math.round(seconds % 60)} s` : ""}`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}
export const count = (value, one, many = `${one}s`) => `${value.toLocaleString("en-US")} ${value === 1 ? one : many}`;
export function ago(seconds, now = Date.now() / 1000) {
  const past = Math.max(0, now - seconds);
  if (past < 60) return "just now";
  if (past < 3600) return `${Math.floor(past / 60)} min ago`;
  if (past < 86400) return `${Math.floor(past / 3600)} h ago`;
  if (past < 86400 * 14) return `${Math.floor(past / 86400)} d ago`;
  return new Date(seconds * 1000).toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric" });
}
export const when = (seconds) =>
  new Date(seconds * 1000).toLocaleString("en-US", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false });

// ---- things on top of the page

export function toast(text, bad = false) {
  const node = h("div.toast", { role: "status", class: bad ? "bad" : "" }, text);
  document.getElementById("toasts").append(node);
  setTimeout(() => node.remove(), bad ? 9000 : 3500);
}

export async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied");
  } catch {
    toast("The browser refused to copy. Select the text instead.", true);
  }
}

/** A command that can be copied. Control characters are removed: a pasted line must not run by itself. */
export function command(text, label) {
  // eslint-disable-next-line no-control-regex
  const safe = String(text).replace(/[\u0000-\u001f\u007f]+/g, " ").trim();
  return h("div.command", {},
    label && h("span.command-label", {}, label),
    h("code", {}, safe.split(" ").flatMap((word, index) => [index > 0 && " ", h("span", {}, word)])), // where it goes to the line, no word is cut
    h("button.icon-button", { type: "button", "aria-label": `Copy: ${label ?? safe}`, title: "Copy", onclick: () => copy(safe) }, icon("copy")));
}

/** Lines for a file. A long one goes on under itself: nothing is hidden. */
export function lines(all, label) {
  // eslint-disable-next-line no-control-regex
  const safe = all.map((line) => String(line).replace(/[\u0000-\u001f\u007f]+/g, " ").trimEnd());
  return h("div.command.lines", {}, h("span.command-label", {}, label), h("pre", {}, safe.map((line) => h("code", {}, line ? line.split(/(?<=[(,])/).flatMap((part) => [part, h("wbr")]) : "\u00a0"))),
    h("button.icon-button", { type: "button", "aria-label": `Copy: ${label}`, title: "Copy", onclick: () => copy(safe.join("\n")) }, icon("copy")));
}

export function dialog(title, ...children) {
  const box = h("dialog.dialog", { "aria-label": title, onclose: () => box.remove(), onclick: (event) => event.target === box && box.close() },
    h("div.dialog-body", {},
      h("header", {}, h("h2", {}, title), h("button.icon-button", { type: "button", "aria-label": "Close", onclick: () => box.close() }, icon("close"))),
      children));
  document.body.append(box);
  box.showModal();
  return box;
}

export function save(name, text, type = "application/json") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  h("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// One tooltip for every chart mark: data-tip on the mark, shown on hover and on focus.
export function tooltips() {
  const tip = document.getElementById("tip");
  const show = (event) => {
    const mark = event.target.closest?.("[data-tip]");
    if (!mark) return tip.classList.remove("on");
    const [value, ...label] = mark.dataset.tip.split("\n");
    fill(tip, h("b", {}, value), label.map((line) => h("span", {}, line)));
    const box = mark.getBoundingClientRect();
    tip.classList.add("on");
    const x = Math.min(Math.max(8, box.left + box.width / 2 - tip.offsetWidth / 2), innerWidth - tip.offsetWidth - 8);
    tip.style.setProperty("translate", `${x}px ${box.top > 70 ? box.top - tip.offsetHeight - 8 : box.bottom + 8}px`);
  };
  document.addEventListener("pointerover", show);
  document.addEventListener("focusin", show);
  addEventListener("scroll", () => tip.classList.remove("on"), { passive: true, capture: true });
}
