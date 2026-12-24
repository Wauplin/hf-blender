// Sign in with Hugging Face, in the browser: OAuth with PKCE, no secret, no server.
// Reading, writing and jobs are three separate grants. Only the reading token is stored, in this tab (sessionStorage).

const HUB = "https://huggingface.co";
const KEY = "studio.session";
const PENDING = "studio.pending";
const GRANTS = {
  read: "openid profile read-repos",
  write: "openid profile write-repos",
  jobs: "openid profile jobs",
};
const memory = {}; // {write: {token, expires}, jobs: {...}}: gone when the page closes

export const clientId = () => globalThis.huggingface?.variables?.OAUTH_CLIENT_ID ?? null;
export const framed = () => { try { return window.top !== window.self; } catch { return true; } };
export const home = () => `${location.origin}${location.pathname.replace(/index\.html$/, "")}`; // the frame on huggingface.co shows index.html

const encode = (buffer) => btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const random = () => encode(crypto.getRandomValues(new Uint8Array(32)));

async function prepare(grant, redirect) {
  const verifier = random(), state = random();
  const challenge = encode(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
  const url = new URL(`${HUB}/oauth/authorize`);
  url.search = new URLSearchParams({
    client_id: clientId(), redirect_uri: redirect, response_type: "code", scope: GRANTS[grant], state,
    code_challenge: challenge, code_challenge_method: "S256",
  });
  return { url: url.href, verifier, state, redirect, grant };
}

async function exchange({ verifier, redirect }, code) {
  const body = new URLSearchParams({ client_id: clientId(), grant_type: "authorization_code", code, redirect_uri: redirect, code_verifier: verifier });
  const response = await fetch(`${HUB}/oauth/token`, { method: "POST", body, credentials: "omit" });
  if (!response.ok) throw new Error(`Hugging Face refused the sign-in (${response.status}). Try again.`);
  const answer = await response.json();
  return { token: answer.access_token, expires: Date.now() + (answer.expires_in ?? 28800) * 1000, scope: answer.scope ?? "" };
}

/** Whole page: leaves and comes back on `finish()`. */
export async function signIn() {
  const pending = await prepare("read", home());
  sessionStorage.setItem(PENDING, JSON.stringify({ ...pending, url: undefined, hash: location.hash }));
  location.assign(pending.url);
}

/** At load. Returns the session, or null. Throws when the sign-in was refused. */
export async function finish() {
  const query = new URLSearchParams(location.search);
  if (query.has("code") || query.has("error")) {
    const pending = JSON.parse(sessionStorage.getItem(PENDING) ?? "null");
    sessionStorage.removeItem(PENDING);
    history.replaceState(null, "", `${location.pathname}${pending?.hash ?? ""}`); // the code must not stay in the address
    if (query.has("error")) throw new Error(query.get("error") === "access_denied" ? "You did not accept. Nothing was read." : `Hugging Face said: ${query.get("error_description") ?? query.get("error")}`);
    if (!pending || pending.state !== query.get("state")) throw new Error("This sign-in did not start in this tab. Try again.");
    const session = await exchange(pending, query.get("code"));
    session.user = await whoami(session.token);
    sessionStorage.setItem(KEY, JSON.stringify(session));
  }
  return current();
}

export function current() {
  let session = null;
  try { session = JSON.parse(sessionStorage.getItem(KEY)); } catch { /* damaged: sign in again */ }
  if (session && !(session.expires > Date.now())) {
    sessionStorage.removeItem(KEY);
    return null;
  }
  return session?.token ? session : null;
}

async function whoami(token) {
  const response = await fetch(`${HUB}/oauth/userinfo`, { headers: { Authorization: `Bearer ${token}` }, credentials: "omit" });
  if (!response.ok) throw new Error("Signed in, but Hugging Face did not say who you are. Try again.");
  const info = await response.json();
  return { name: info.preferred_username, orgs: (info.orgs ?? []).map((org) => org.preferred_username ?? org.name).filter(Boolean) };
}

/**
 * One more permission, in a popup, so that the page keeps what it knows. The popup lands on callback.html, which hands the
 * code back through a BroadcastChannel: only pages of this origin hear it, and the code is useless without our verifier.
 * Must be called from a click.
 */
export async function grant(kind) {
  if (held(kind)) return held(kind);
  const popup = window.open("./callback.html#wait", "studio-grant", "popup,width=560,height=760");
  if (!popup) throw new Error("The browser blocked the window that asks for the permission. Allow popups for this page.");
  const pending = await prepare(kind, new URL("callback.html", home()).href);
  popup.location.replace(pending.url);
  const answer = await new Promise((resolve, reject) => {
    const channel = new BroadcastChannel("studio-grant");
    const timer = setTimeout(() => end(() => reject(new Error("No answer from Hugging Face after 5 minutes. Nothing was changed."))), 300000);
    const end = (then) => { clearTimeout(timer); channel.close(); then(); };
    channel.onmessage = ({ data }) => {
      if (data?.state !== pending.state) return;
      if (data.code) end(() => resolve(data.code));
      else end(() => reject(new Error("You did not accept. Nothing was changed.")));
    };
    grant.cancel = () => end(() => reject(new Error("Cancelled. Nothing was changed.")));
  });
  const given = await exchange(pending, answer);
  const user = await whoami(given.token);
  if (user.name !== current()?.user?.name) {
    revoke(given.token);
    throw new Error(`That window was signed in as ${user.name}, this page as ${current()?.user?.name}. Nothing was changed.`);
  }
  memory[kind] = given;
  return given.token;
}
export const held = (kind) => (memory[kind]?.expires > Date.now() ? memory[kind].token : null);
export function drop(kind) {
  if (memory[kind]) revoke(memory[kind].token);
  delete memory[kind];
}

function revoke(token) {
  const body = new URLSearchParams({ token, token_type_hint: "access_token", client_id: clientId() ?? "" });
  fetch(`${HUB}/oauth/revoke`, { method: "POST", body, credentials: "omit", keepalive: true }).catch(() => {});
}

export function signOut() {
  const session = current();
  if (session) revoke(session.token);
  drop("write");
  drop("jobs");
  sessionStorage.clear();
}
