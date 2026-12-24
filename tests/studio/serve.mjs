// The studio on this machine, with sample data: node tests/studio/serve.mjs [port], then sign in (no account needed).
// It serves studio/ as it is, and replaces two files: the API of the Hub (hub.js) and signing in (auth.js).
import { readFile } from "node:fs/promises";
import http from "node:http";
import path from "node:path";

const HERE = import.meta.dirname, STUDIO = path.join(HERE, "..", "..", "studio"), port = Number(process.argv[2] ?? 8000);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".webp": "image/webp" };
const REPLACED = { "/js/hub.js": "hub.js", "/js/auth.js": "auth.js" };

http.createServer(async (request, response) => {
  const asked = path.posix.normalize(new URL(request.url, "http://localhost").pathname), name = asked === "/" ? "/index.html" : asked;
  const file = REPLACED[name] ? path.join(HERE, REPLACED[name]) : name.startsWith("/sample/") ? path.join(HERE, name.slice(8)) : path.join(STUDIO, name);
  try {
    const body = await readFile(file);
    response.writeHead(200, { "Content-Type": TYPES[path.extname(file)] ?? "text/plain", "Cache-Control": "no-store" }).end(body);
  } catch {
    response.writeHead(404).end("Not found");
  }
}).listen(port, "127.0.0.1", () => console.log(`http://localhost:${port}/`));
