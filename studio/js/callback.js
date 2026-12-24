// The popup of auth.js: hands the answer of Hugging Face to the page that opened it, then closes.
const query = new URLSearchParams(location.search);
if (query.has("state")) {
  const channel = new BroadcastChannel("studio-grant");
  channel.postMessage({ state: query.get("state"), code: query.get("code"), error: query.get("error") });
  history.replaceState(null, "", location.pathname);
  document.getElementById("text").textContent = "Done. You can close this window.";
  setTimeout(() => window.close(), 300);
}
