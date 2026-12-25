// Finished pictures: which ones a project has, and how they belong together. Pure: no network, no DOM.

const plain = (value) => (value !== null && typeof value === "object" && !Array.isArray(value) ? value : {});
const finite = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);
const text = (value) => (typeof value === "string" && value ? value : null);

/** One row of `actual.result.images`, with the addresses of its files. `prefix`: the out/ folder of its run. */
export function readPicture(row, prefix, has) {
  const file = `${prefix}${row.file}`, preview = text(row.preview) && `${prefix}${row.preview}`;
  const shown = /\.(jpe?g|png|webp)$/i.test(row.file);
  return {
    name: row.name, path: has(file) ? file : null, small: preview && has(preview) ? preview : shown && has(file) ? file : null, shown,
    width: finite(row.width), height: finite(row.height), ratio: finite(row.width / row.height) || 1,
    size: sizeName(text(row.size)), dpi: finite(row.dpi), bytes: finite(row.bytes), format: (text(row.format) ?? row.file.split(".").pop()).toUpperCase(), depth: finite(row.color_depth),
    transparent: Boolean(row.transparent), camera: text(row.camera), frame: finite(row.frame), params: plain(row.params), samples: finite(row.samples), engine: text(row.engine),
    seconds: finite(row.seconds), gpu: text(row.flavor), key: text(row.shot), source: text(row.source), blender: text(row.blender), seed: finite(row.seed),
  };
}

/** a3 -> A3, square -> Square, 16x9 -> 16:9, a1-150dpi -> A1. null when no size was asked for, or when it only repeats the pixels. */
function sizeName(size) {
  const [, wide, high] = size?.match(/^(\d{1,2}(?:-\d+)?)x(\d{1,2}(?:-\d+)?)$/) ?? [];
  if (wide) return `${wide}:${high}`.replaceAll("-", ".");
  if (!size || /^\d+x\d+$/.test(size)) return null;
  const words = size.replace(/-\d+dpi$/, "").replace("-", " ");
  return /^(a\d|\dk|hd)\b/.test(words) ? words.replace(/^\w+/, (word) => word.toUpperCase()) : words[0].toUpperCase() + words.slice(1);
}

/** The pictures as they are now, in the order in which they were first asked for, each with its versions, the newest first. */
export function currentPictures(runs) {
  const found = new Map();
  for (const run of runs.filter((one) => one.film && one.kind === "image").sort((a, b) => a.launched - b.launched || (a.id < b.id ? -1 : 1)))
    for (const picture of run.images) found.set(picture.name, [picture, ...(found.get(picture.name) ?? [])]);
  return [...found.values()].map((versions) => ({ ...versions[0], versions }));
}

const say = (value) => (typeof value === "string" ? value : JSON.stringify(value));

/**
 * One scene gives many pictures: a take is what one sees (which variant, from which camera, at which moment), and its sizes
 * are the same take in other shapes. [{name, last, takes: [{label, pictures}]}], the scene of the latest run first.
 */
export function scenesOf(pictures) {
  const scenes = new Map();
  for (const picture of pictures) {
    const name = picture.source?.split("/").pop().replace(/\.(blend|py)$/, "") ?? "";
    if (!scenes.has(name)) scenes.set(name, []);
    scenes.get(name).push(picture);
  }
  return [...scenes].map(([name, all]) => {
    const takes = new Map();
    for (const picture of all) {
      const id = JSON.stringify([Object.entries(picture.params).sort(), picture.camera, picture.frame, picture.transparent]);
      if (!takes.has(id)) takes.set(id, []);
      takes.get(id).push(picture);
    }
    const firsts = [...takes.values()].map(([picture]) => picture);
    const params = [...new Set(firsts.flatMap((picture) => Object.keys(picture.params)))].filter((key) => new Set(firsts.map((picture) => say(picture.params[key]))).size > 1);
    // a camera or a moment is worth a word when it is not that of most takes
    const rare = (key, value) => { const same = firsts.filter((picture) => picture[key] === value).length; return same < firsts.length && same <= firsts.length / 2; };
    const label = (picture) => [
      ...params.filter((key) => picture.params[key] !== undefined).map((key) => (typeof picture.params[key] === "string" ? picture.params[key] : `${key} ${say(picture.params[key])}`)),
      picture.camera && rare("camera", picture.camera) && picture.camera, picture.frame !== null && rare("frame", picture.frame) && `frame ${picture.frame}`, picture.transparent && "cut-out",
    ].filter(Boolean).join(", ") || name || picture.name;
    return {
      name, last: Math.max(...all.map((picture) => picture.run?.launched ?? 0)),
      takes: [...takes.values()].map((list) => ({ label: label(list[0]), pictures: list })),
    };
  }).sort((a, b) => b.last - a.last);
}

/** In how many shapes a take comes, at most */
export const sizesOf = (pictures) => Math.max(0, ...scenesOf(pictures).flatMap(({ takes }) => takes.map((take) => new Set(take.pictures.map(shapeOf)).size)));

/** Up to three pictures side by side in a frame of 16:9: different takes, each in the shape that fits best. */
export function coverOf(pictures, frame = 16 / 9) {
  const [scene] = scenesOf(pictures.filter((picture) => picture.small));
  if (!scene) return [];
  const takes = [...scene.takes].sort((a, b) => a.pictures[0].transparent - b.pictures[0].transparent || b.pictures.length - a.pictures.length).slice(0, 3);
  const far = (picture) => Math.abs(Math.log(picture.ratio / (frame / takes.length)));
  return takes.map(({ pictures: sizes }) => sizes.reduce((best, one) => (far(one) < far(best) ? one : best)));
}

export const dimensions = ({ width, height }) => (width && height ? `${width} × ${height}` : null);
/** "A3, 300 dpi", "16:9", or the pixels when no size was asked for by its name */
export const shapeOf = (picture) => (picture.size ? [picture.size, picture.dpi && `${picture.dpi} dpi`].filter(Boolean).join(", ") : dimensions(picture) ?? "");
