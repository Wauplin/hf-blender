// The bucket and the jobs, through the public API of the Hub. To work without them: tests/studio/serve.mjs.

const HUB = "https://huggingface.co";
const PAGE = 5000; // the most that the Hub lists at once
const LISTS = 10, READS = 24; // requests at the same time
export const BATCH = 1000; // files per deletion, about a second each

export const LABELS = ["hf-scene", "hf-blender"]; // every job of ours has one. The second is its old name, until 26 December 2026

export class HubError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/** At most `size` at once. */
export function pool(size) {
  const waiting = [];
  let free = size;
  return async (work) => {
    if (free > 0) free -= 1;
    else await new Promise((resolve) => waiting.push(resolve));
    try {
      return await work();
    } finally {
      if (waiting.length) waiting.shift()();
      else free += 1;
    }
  };
}

const encodePath = (path) => path.split("/").map(encodeURIComponent).join("/");
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class Hub {
  constructor(session, bucket) {
    this.session = session;
    this.bucket = bucket;
    this.lists = pool(LISTS);
    this.reads = pool(READS);
    this.urls = new Map(); // {path: {url, expires}}
    this.onExpired = () => {};
  }

  async request(path, { method = "GET", token = this.session?.token, body, type, headers = {}, tries = 4, signal } = {}) {
    for (let attempt = 1; ; attempt += 1) {
      let response = null, failure;
      try {
        response = await fetch(`${HUB}${path}`, {
          method, body, signal, credentials: "omit", referrerPolicy: "no-referrer",
          headers: { ...(token && { Authorization: `Bearer ${token}` }), ...(type && { "Content-Type": type }), ...headers },
        });
        if (response.ok) return response;
        failure = new HubError(response.status, explain(response.status));
      } catch (error) {
        if (error.name === "AbortError") throw error;
        failure = new HubError(0, "No answer from huggingface.co. Check your connection.");
      }
      if (response?.status === 401) this.onExpired();
      const again = !response || response.status === 429 || response.status >= 500;
      if (!again || attempt >= tries) throw failure;
      const asked = Number(response?.headers.get("RateLimit")?.match(/t=(\d+)/)?.[1]);
      await sleep(response?.status === 429 && asked ? Math.min(asked + 1, 120) * 1000 : 400 * 3 ** attempt);
    }
  }

  // ---- buckets

  static async buckets(session, namespaces) {
    const hub = new Hub(session, null);
    const lists = await Promise.allSettled(namespaces.map(async (name) => (await hub.request(`/api/buckets/${encodeURIComponent(name)}`)).json()));
    return lists.flatMap((list) => (list.status === "fulfilled" && Array.isArray(list.value) ? list.value : []));
  }

  async info() {
    return (await this.request(`/api/buckets/${this.bucket}`)).json();
  }

  async page(prefix, query) {
    const search = new URLSearchParams({ limit: PAGE, ...query });
    // the final slash is encoded: without it, `film` also lists `film-2`
    // and at the root there is no slash at all: the Hub answers it with a redirect that browsers refuse (no CORS header)
    const path = prefix ? `/${encodePath(prefix)}%2F` : "";
    const response = await this.lists(() => this.request(`/api/buckets/${this.bucket}/tree${path}?${search}`));
    const cursor = response.headers.get("Link")?.match(/[?&]cursor=([^&>]+)[^>]*>;\s*rel="next"/)?.[1];
    return { rows: await response.json(), cursor: cursor && decodeURIComponent(cursor) };
  }

  async folders(prefix = "") {
    const found = [];
    for (let cursor; ; ) {
      const page = await this.page(prefix, { recursive: "false", ...(cursor && { cursor }) });
      found.push(...page.rows.filter((row) => row.type === "directory").map((row) => ({ path: row.path, uploaded: Date.parse(row.uploadedAt) / 1000 || 0 })));
      if (!(cursor = page.cursor)) return found;
    }
  }

  /** Every file under a folder. The Hub gives pages one after the other: large folders are cut in ranges, listed at the same time. */
  async files(folder, onPage = () => {}) {
    const keep = (rows, end) => {
      const files = [];
      for (const row of rows) {
        if (row.type === "file" && row.path.startsWith(`${folder}/`) && (end === undefined || row.path < end))
          files.push({ path: row.path, size: row.size, hash: row.xetHash, uploaded: Date.parse(row.uploadedAt) / 1000 || null });
      }
      onPage(files.length);
      return files;
    };
    const first = await this.page(folder, { recursive: "true" });
    const found = keep(first.rows);
    if (!first.cursor) return found;
    const last = found.at(-1).path;
    const inside = (await Promise.all(["runs", "shots"].map((name) => this.folders(`${folder}/${name}`)))).flat().map((row) => row.path);
    const later = inside.filter((path) => path > last).sort();
    const step = Math.max(1, Math.ceil(later.length / 12));
    const starts = [last, ...later.filter((_, index) => index % step === 0 && index > 0)];
    const parts = await Promise.all(starts.map(async (start, index) => {
      const end = starts[index + 1], rows = [];
      for (let after = start; after; ) {
        const page = await this.page(folder, { recursive: "true", startAfter: after });
        rows.push(...keep(page.rows, end));
        const reached = page.rows.at(-1)?.path;
        after = page.cursor && reached && (end === undefined || reached < end) ? reached : null;
      }
      return rows;
    }));
    // the start of a range is a folder, never a file: nothing falls between two ranges
    return found.concat(...parts);
  }

  // ---- files

  resolve(path) {
    return `/buckets/${this.bucket}/resolve/${encodePath(path)}`;
  }

  async read(path, limit = 5e6) {
    const response = await this.reads(() => this.request(this.resolve(path)));
    if (Number(response.headers.get("Content-Length")) > limit) throw new HubError(0, "This file is too large to show here.");
    return response;
  }

  /** null when it is missing or not JSON. Kept in the browser by content hash, until you sign out. */
  async json(file) {
    const key = file.hash && `${this.bucket}@${file.hash}`;
    let text = key ? await cache.get(key) : undefined;
    if (text === undefined) {
      try {
        text = await (await this.read(file.path, 5e7)).text();
      } catch (error) {
        if (error.status === 404) return null;
        throw error;
      }
      if (key) cache.set(key, text);
    }
    try {
      return JSON.parse(text);
    } catch {
      return null;
    }
  }

  async text(path) {
    return (await this.read(path, 2e6)).text();
  }

  /**
   * An address that <video> and <img> can read by themselves. A private file needs the token, which a tag cannot send: we ask
   * for its first byte, and keep the address where the Hub sends us, signed for about an hour and for this file only.
   */
  async url(path, { download = false } = {}) {
    const place = `${this.resolve(path)}${download ? "?download=true" : ""}`; // the browser saves this one, instead of showing it
    const known = this.urls.get(place);
    if (known && known.expires > Date.now()) return known.url;
    const response = await this.reads(() => this.request(place, { headers: { Range: "bytes=0-0" } }));
    response.body?.cancel();
    const ends = Number(new URL(response.url).searchParams.get("Expires")) * 1000;
    this.urls.set(place, { url: response.url, expires: ends ? ends - 60000 : Date.now() + 600000 });
    return response.url;
  }

  /** The next call of url() asks for a new address. */
  forget(path) {
    this.urls.delete(this.resolve(path));
  }

  /** Deletes a batch. Returns the paths that are still there. */
  async remove(paths, token) {
    const body = paths.map((path) => JSON.stringify({ type: "deleteFile", path })).join("\n") + "\n";
    const response = await this.request(`/api/buckets/${this.bucket}/batch`, { method: "POST", token, body, type: "application/x-ndjson" });
    const answer = await response.json();
    return (answer.failed ?? []).map((one) => one.path ?? String(one));
  }

  // ---- jobs

  async jobs(token) {
    const owner = this.bucket.split("/")[0];
    const found = new Map();
    for (const name of new Set([this.session.user.name, owner])) {
      try {
        for (const label of LABELS) {
          const query = `label=${label}%3D1&stage=RUNNING&stage=SCHEDULING`;
          for (const job of await (await this.request(`/api/jobs/${name}?${query}`, { token })).json()) found.set(job.id, { ...job, namespace: name });
        }
      } catch (error) {
        if (name === this.session.user.name) throw error; // an organization without access to its jobs: skip it
      }
    }
    return [...found.values()];
  }

  async cancel(job, token) {
    await this.request(`/api/jobs/${encodeURIComponent(job.namespace)}/${encodeURIComponent(job.id)}/cancel`, { method: "POST", token });
  }
}

function explain(status) {
  if (status === 401) return "Your session has expired. Sign in again.";
  if (status === 403) return "Hugging Face refused: this account or this permission does not reach it.";
  if (status === 404) return "Not found, or not visible to you.";
  if (status === 429) return "Too many requests for now. Wait a minute, then try again.";
  return `Hugging Face answered with an error (${status}).`;
}

// ---- run.json and friends, by content hash. Erased at sign-out.

export const cache = {
  open() {
    this.db ??= new Promise((resolve) => {
      if (!globalThis.indexedDB) return resolve(null);
      const request = indexedDB.open("studio", 1);
      request.onupgradeneeded = () => request.result.createObjectStore("files");
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
    });
    return this.db;
  },
  async get(key) {
    const db = await this.open();
    if (!db) return undefined;
    return new Promise((resolve) => {
      const request = db.transaction("files").objectStore("files").get(key);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(undefined);
    });
  },
  async set(key, text) {
    const db = await this.open();
    try {
      db?.transaction("files", "readwrite").objectStore("files").put(text, key);
    } catch { /* no room: read it again next time */ }
  },
  async clear() {
    const db = await this.open();
    db?.transaction("files", "readwrite").objectStore("files").clear();
  },
};
