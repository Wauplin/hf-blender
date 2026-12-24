// Before the first paint: no flash of the other theme.
(() => {
  let theme = null;
  try { theme = localStorage.getItem("studio.theme"); } catch { /* storage refused: follow the system */ }
  document.documentElement.dataset.theme = theme === "light" || theme === "dark" ? theme : matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
})();
