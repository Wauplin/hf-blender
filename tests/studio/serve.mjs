// The studio on this machine, with sample data: node tests/studio/serve.mjs [port], then sign in (no account needed).
// It serves studio/ as it is, and replaces two files: the API of the Hub (hub.js) and signing in (auth.js).
import { readFile } from "node:fs/promises";
import http from "node:http";
import path from "node:path";

const HERE = import.meta.dirname, STUDIO = path.join(HERE, "..", "..", "studio"), port = Number(process.argv[2] ?? 8000);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".webp": "image/webp", ".ogg": "audio/ogg", ".glb": "model/gltf-binary" };
const REPLACED = { "/js/hub.js": "hub.js", "/js/auth.js": "auth.js" };

http.createServer(async (request, response) => {
  const asked = path.posix.normalize(new URL(request.url, "http://localhost").pathname), name = asked === "/" ? "/index.html" : asked;
  const file = REPLACED[name] ? path.join(HERE, REPLACED[name]) : name.startsWith("/sample/") ? path.join(HERE, name.slice(8)) : path.join(STUDIO, name);
  try {
    let body = await readFile(file);
    if (name === "/index.html") body = Buffer.from(String(body).replace("media-src ", "media-src 'self' ")); // the songs of the sample data are on this machine
    const headers = { "Content-Type": TYPES[path.extname(file)] ?? "text/plain", "Cache-Control": "no-store", "Accept-Ranges": "bytes" };
    const [, from, to] = request.headers.range?.match(/^bytes=(\d+)-(\d*)$/) ?? []; // without ranges, a browser cannot jump inside a song
    const last = Math.min(Number(to || Infinity), body.length - 1);
    if (from === undefined || Number(from) > last) response.writeHead(200, headers).end(body);
    else response.writeHead(206, { ...headers, "Content-Range": `bytes ${from}-${last}/${body.length}` }).end(body.subarray(Number(from), last + 1));
  } catch {
    response.writeHead(404).end("Not found");
  }
}).listen(port, "127.0.0.1", () => console.log(`http://localhost:${port}/`));
