// One thing on the whole page: a stage, a panel beside it, and how one goes to the next. For pictures and assets.
import { h, icon } from "./dom.js";

/** step(by): shows another one. free(): arrows and swipes go to the next one. full(): the mouse pushes the picture. */
export function large(label, { step, free, full, onclose = () => {} }) {
  const stage = h("div.look-stage", { tabindex: "-1", autofocus: true }), side = h("aside.look-side");
  const box = h("dialog.look", { "aria-label": label, onclose: () => { onclose(); box.remove(); }, onkeydown: (event) => {
    if (event.target.matches("input") || event.ctrlKey || event.metaKey || event.altKey || !free()) return;
    if (event.key === "ArrowLeft") step(-1);
    else if (event.key === "ArrowRight") step(1);
    else return;
    event.preventDefault();
  } }, stage, side, h("button.icon-button.look-close", { type: "button", "aria-label": "Close", title: "Close", onclick: () => box.close() }, icon("close")));
  const arrow = (by, name) => h(`button.look-step.${by < 0 ? "before" : "after"}`, { type: "button", "aria-label": name, title: name, onclick: () => step(by) }, icon(by < 0 ? "previous" : "chevron"));

  // a swipe with one finger, sideways. Two fingers zoom, as everywhere
  let from = null;
  stage.addEventListener("touchstart", (event) => { from = event.touches.length === 1 && free() ? event.touches[0] : null; }, { passive: true });
  stage.addEventListener("touchend", (event) => {
    if (!from || (globalThis.visualViewport?.scale ?? 1) > 1.05) return;
    const { clientX, clientY } = event.changedTouches[0], x = clientX - from.clientX;
    if (Math.abs(x) > 45 && Math.abs(x) > 1.6 * Math.abs(clientY - from.clientY)) step(x < 0 ? 1 : -1);
    from = null;
  }, { passive: true });
  // at full size, the mouse pushes the picture
  stage.addEventListener("pointerdown", (event) => {
    if (!full() || event.pointerType !== "mouse" || event.button) return;
    const at = [event.clientX + stage.scrollLeft, event.clientY + stage.scrollTop];
    const move = (now) => stage.scrollTo(at[0] - now.clientX, at[1] - now.clientY);
    event.preventDefault();
    stage.addEventListener("pointermove", move);
    addEventListener("pointerup", () => stage.removeEventListener("pointermove", move), { once: true });
  });
  return {
    box, stage, side,
    arrows: (what) => stage.append(arrow(-1, `Previous ${what}`), arrow(1, `Next ${what}`)),
    /** What had the focus was drawn again: keep the keys working. */
    focus: () => { if (!side.contains(document.activeElement) && !stage.contains(document.activeElement)) stage.focus({ preventScroll: true }); },
    open: () => { document.body.append(box); box.showModal(); },
  };
}

/** An <img> of a file of the bucket, ready to show. Its signed address may have ended: then it asks once for another. */
export async function readImage(source, path, alt) {
  const load = async () => { const image = h("img", { src: await source.url(path), alt, draggable: "false", referrerpolicy: "no-referrer" }); await image.decode(); return image; };
  return load().catch(() => { source.forget(path); return load(); });
}

export function showFull(stage, images, clear = "") {
  for (const image of images) image.style.setProperty("width", `${image.naturalWidth / devicePixelRatio}px`); // one pixel of the picture on one of the screen
  stage.classList.add("full");
  stage.replaceChildren(h("div.whole", { class: clear }, images));
  stage.scrollTo((stage.scrollWidth - stage.clientWidth) / 2, (stage.scrollHeight - stage.clientHeight) / 2);
}
