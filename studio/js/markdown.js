// PROJECT.md as DOM nodes. A small part of Markdown, and no HTML: a tag in the text stays text.
import { h } from "./dom.js";

const INLINE = /(`[^`]+`)|\*\*([^*]+)\*\*|\*([^*\s][^*]*)\*|\[([^\]]*)\]\((https:\/\/[^\s)]+)\)|(https:\/\/[^\s<>)|]+)/g;

export function inline(text) {
  const nodes = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    nodes.push(text.slice(last, match.index));
    const [whole, code, bold, italic, label, link, bare] = match;
    nodes.push(code ? h("code", {}, code.slice(1, -1)) : bold ? h("strong", {}, bold) : italic ? h("em", {}, italic) : h("a", { href: link ?? bare }, label || link || bare));
    last = match.index + whole.length;
  }
  nodes.push(text.slice(last));
  return nodes;
}

const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());

export function markdown(text) {
  const root = h("div.prose", {}), lines = text.replace(/\r/g, "").split("\n").slice(0, 3000);
  for (let index = 0; index < lines.length; ) {
    const line = lines[index];
    const title = line.match(/^(#{1,4})\s+(.*)/);
    if (line.startsWith("```")) {
      const code = [];
      while (++index < lines.length && !lines[index].startsWith("```")) code.push(lines[index]);
      root.append(h("pre", {}, h("code", {}, code.join("\n"))));
      index += 1;
    } else if (title) {
      root.append(h(`h${Math.min(6, title[1].length + 2)}`, {}, inline(title[2])));
      index += 1;
    } else if (line.trim().startsWith("|") && /^\s*\|?[\s:|-]+$/.test(lines[index + 1] ?? "")) {
      const head = cells(line), rows = [];
      index += 2;
      while (lines[index]?.trim().startsWith("|")) rows.push(cells(lines[index++]));
      root.append(h("div.scroll", { tabindex: "0", role: "region", "aria-label": "Table" }, h("table", {}, h("thead", {}, h("tr", {}, head.map((cell) => h("th", {}, inline(cell))))),
        h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell) => h("td", {}, inline(cell)))))))));
    } else if (/^\s*[-*]\s+/.test(line)) {
      const list = h("ul", {});
      while (/^\s*[-*]\s+/.test(lines[index] ?? "")) list.append(h("li", {}, inline(lines[index++].replace(/^\s*[-*]\s+/, ""))));
      root.append(list);
    } else if (!line.trim()) index += 1;
    else {
      const words = [];
      while (lines[index]?.trim() && !/^(#{1,4}\s|```|\s*[-*]\s|\s*\|)/.test(lines[index])) words.push(lines[index++]);
      if (!words.length) words.push(lines[index++]);
      root.append(h("p", {}, inline(words.join(" "))));
    }
  }
  return root;
}

const TOKENS = /(#[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|\b(def|class|return|import|from|for|in|if|elif|else|while|with|as|lambda|not|and|or|is|None|True|False|true|false|null|try|except|raise|yield|pass)\b|(\b\d[\d._]*\b)|^(\[+[^\]\n]+\]+)/gm;

/** Colours for Python, TOML and JSON. */
export function code(text) {
  const root = h("code", {});
  let last = 0;
  for (const match of text.matchAll(TOKENS)) {
    root.append(text.slice(last, match.index));
    root.append(h("span", { class: ["c", "s", "k", "n", "t"][match.slice(1).findIndex(Boolean)] }, match[0]));
    last = match.index + match[0].length;
  }
  root.append(text.slice(last));
  return root;
}
