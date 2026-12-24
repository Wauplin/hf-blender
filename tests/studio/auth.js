// Stands for studio/js/auth.js in serve.mjs: signs in at once as "you", without Hugging Face and without a token.
const KEY = "sample.signed-in";
const given = new Set();
const session = () => ({ token: "sample", expires: Date.now() + 8 * 3600e3, scope: "", user: { name: "you", orgs: [] } });

export const clientId = () => "sample";
export const framed = () => false;
export const home = () => `${location.origin}${location.pathname}`;
export const current = () => (sessionStorage.getItem(KEY) ? session() : null);
export const finish = async () => current();
export const held = (kind) => (given.has(kind) ? "sample" : null);
export const drop = (kind) => given.delete(kind);
export async function grant(kind) {
  given.add(kind);
  return "sample";
}
export async function signIn() {
  sessionStorage.setItem(KEY, "1");
  location.reload();
}
export function signOut() {
  given.clear();
  sessionStorage.removeItem(KEY);
}
