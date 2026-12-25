// A small viewer for one GLB: one textured mesh that one turns. WebGL 2, no library, no animation.
// The file comes from a bucket: every number is checked against its size, and what we do not know is refused, never guessed.

const TYPES = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 }, BYTES = { 5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4 };
const LENS = Math.tan((12.5 * Math.PI) / 180); // half of 25 degrees, as in the previews
const refuse = (why) => { throw new Error(`${why}. Download the file to see it.`); };

/** The parts of a GLB that we draw: {attributes, index, images, colour, matrix, min, max}. Each part points into the file. */
export function readGlb(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength < 28 || view.getUint32(0, true) !== 0x46546c67 || view.getUint32(4, true) !== 2) refuse("This is not a GLB");
  const length = view.getUint32(12, true), start = 28 + length;
  if (start > buffer.byteLength) refuse("This GLB is cut");
  const gltf = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 20, length))), size = Math.min(view.getUint32(20 + length, true), buffer.byteLength - start);
  const primitives = (gltf.meshes ?? []).flatMap((mesh) => mesh.primitives);
  if (primitives.length !== 1 || (primitives[0].mode ?? 4) !== 4) refuse("This view shows one mesh with one material");
  if (gltf.extensionsRequired?.length) refuse("This GLB is compressed in a way that this view does not read");

  const part = (id, offset = 0, wanted = null) => {
    const { byteOffset = 0, byteLength } = gltf.bufferViews[id], bytes = wanted ?? byteLength;
    if (![byteOffset, byteLength, offset, bytes].every((one) => Number.isInteger(one) && one >= 0) || offset + bytes > byteLength || byteOffset + byteLength > size) refuse("This GLB is broken");
    return new Uint8Array(buffer, start + byteOffset + offset, bytes);
  };
  const accessor = (id, type) => {
    const one = gltf.accessors[id], item = TYPES[one.type] * BYTES[one.componentType];
    if (one.type !== type || !item || one.sparse || !Number.isInteger(one.count) || one.count < 1) refuse("This GLB is written in a way that this view does not read");
    const stride = gltf.bufferViews[one.bufferView].byteStride || item;
    return { data: part(one.bufferView, one.byteOffset, stride * (one.count - 1) + item), stride, count: one.count, size: TYPES[type], type: one.componentType, normalized: one.normalized === true, min: one.min, max: one.max };
  };
  const { attributes, indices, material } = primitives[0], look = gltf.materials?.[material] ?? {}, paint = look.pbrMetallicRoughness ?? {};
  const position = accessor(attributes.POSITION, "VEC3");
  if (![position.min, position.max].every((corner) => corner?.length === 3 && corner.every(Number.isFinite))) refuse("This GLB does not say how large it is");
  const image = (slot) => {
    const found = slot && gltf.images?.[gltf.textures?.[slot.index]?.source];
    if (!found || !["image/jpeg", "image/png", "image/webp"].includes(found.mimeType)) return null;
    return new Blob([part(found.bufferView)], { type: found.mimeType });
  };
  return {
    position, normal: attributes.NORMAL === undefined ? null : accessor(attributes.NORMAL, "VEC3"), uv: attributes.TEXCOORD_0 === undefined ? null : accessor(attributes.TEXCOORD_0, "VEC2"),
    index: indices === undefined ? null : accessor(indices, "SCALAR"),
    images: [image(paint.baseColorTexture), image(paint.metallicRoughnessTexture), image(look.normalTexture)],
    colour: paint.baseColorFactor?.every?.(Number.isFinite) ? paint.baseColorFactor.slice(0, 3) : [1, 1, 1],
    matrix: placeOf(gltf), min: position.min, max: position.max,
  };
}

const times = (a, b) => Array.from({ length: 16 }, (_, i) => [0, 1, 2, 3].reduce((sum, k) => sum + a[k * 4 + (i % 4)] * b[(i >> 2) * 4 + k], 0));

/** Where the mesh stands: the places of its node and of all above it. A mesh with a skeleton stands where its bones do: at rest. */
function placeOf({ nodes = [] }) {
  let at = nodes.findIndex((node) => node.mesh !== undefined), matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  if (nodes[at]?.skin !== undefined) return matrix;
  for (let steps = 0; at >= 0 && steps < 64; steps += 1) {
    const { translation: [x, y, z] = [0, 0, 0], rotation: [a, b, c, w] = [0, 0, 0, 1], scale: [i, j, k] = [1, 1, 1], matrix: own } = nodes[at];
    matrix = times(own ?? [i * (1 - 2 * (b * b + c * c)), i * 2 * (a * b + c * w), i * 2 * (a * c - b * w), 0, j * 2 * (a * b - c * w), j * (1 - 2 * (a * a + c * c)), j * 2 * (b * c + a * w), 0,
      k * 2 * (a * c + b * w), k * 2 * (b * c - a * w), k * (1 - 2 * (a * a + b * b)), 0, x, y, z, 1], matrix);
    const child = at;
    at = nodes.findIndex((node) => node.children?.includes(child));
  }
  return matrix;
}

const VERTEX = `#version 300 es
in vec3 position, normal; in vec2 uv;
uniform mat4 place; uniform mat3 eye; uniform vec3 centre; uniform vec4 lens; // far away, zoom x, zoom y, radius
out vec3 at, facing; out vec2 spot;
void main() {
  at = ((place * vec4(position, 1.0)).xyz - centre) * eye; facing = mat3(place) * normal * eye; spot = uv;
  float depth = lens.x - at.z, near = max(lens.x - lens.w * 1.1, lens.w * 0.01), far = lens.x + lens.w * 1.1;
  gl_Position = vec4(at.x * lens.y, at.y * lens.z, ((far + near) * depth - 2.0 * far * near) / (far - near), depth);
}`;
const FRAGMENT = `#version 300 es
precision highp float;
in vec3 at, facing; in vec2 spot; uniform sampler2D colours, rough, bumps; uniform vec3 colour; uniform float distance_; out vec4 pixel;
void main() {
  vec3 x = dFdx(at), y = dFdy(at), flat_ = normalize(cross(x, y)), n = dot(facing, facing) > 0.0 ? normalize(facing) : flat_;
  vec2 u = dFdx(spot), v = dFdy(spot);
  float turn = u.x * v.y - v.x * u.y;
  if (abs(turn) > 1e-12) { // the small relief, from the way the texture lies on the screen
    vec3 bump = texture(bumps, spot).xyz * 2.0 - 1.0, side = (x * v.y - y * u.y) / turn, up = (y * u.x - x * v.x) / turn;
    side = normalize(side - n * dot(n, side)); up = normalize(up - n * dot(n, up));
    n = normalize(side * bump.x - up * bump.y + n * max(bump.z, 0.2));
  }
  vec3 eye = normalize(vec3(0.0, 0.0, distance_) - at), paint = texture(colours, spot).rgb * colour, key = normalize(vec3(0.45, 0.75, 0.6)), fill_ = normalize(vec3(-0.8, 0.25, 0.45));
  vec2 matter = texture(rough, spot).gb;
  float shine = exp2(9.0 * (1.0 - matter.x) + 1.0), light = 0.42 + 0.14 * n.y + 0.75 * max(dot(n, key), 0.0) + 0.3 * max(dot(n, fill_), 0.0);
  vec3 gloss = mix(vec3(0.04), paint, matter.y) * (shine + 8.0) * 0.12 * pow(max(dot(n, normalize(key + eye)), 0.0), shine);
  pixel = vec4(pow(min(paint * light + gloss * max(dot(n, key), 0.0), 1.0), vec3(1.0 / 2.2)), 1.0);
}`;

/** Draws the mesh in a canvas. front: where it looks, in degrees. Returns {node, stop}. */
export async function meshView(buffer, front = 0) {
  const mesh = readGlb(buffer), node = document.createElement("canvas"), gl = node.getContext("webgl2", { antialias: true, alpha: true });
  if (!gl) refuse("This browser has no WebGL 2");
  const program = gl.createProgram();
  for (const [kind, code] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(kind);
    gl.shaderSource(shader, code);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) refuse("This device cannot draw it");
  gl.useProgram(program);
  const uniform = (name) => gl.getUniformLocation(program, name);
  for (const [name, one] of [["position", mesh.position], ["normal", mesh.normal], ["uv", mesh.uv]]) {
    const place = gl.getAttribLocation(program, name);
    if (!one || place < 0) continue;
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, one.data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(place);
    gl.vertexAttribPointer(place, one.size, one.type, one.normalized, one.stride, 0);
  }
  if (mesh.index) {
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.index.data, gl.STATIC_DRAW);
  }
  const plain = [[255, 255, 255, 255], [255, 200, 0, 255], [128, 128, 255, 255]]; // white, not shiny, no relief
  await Promise.all(mesh.images.map(async (blob, unit) => {
    const image = blob && await createImageBitmap(blob, { colorSpaceConversion: "none" }), format = unit ? gl.RGBA8 : gl.SRGB8_ALPHA8;
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    if (image) gl.texImage2D(gl.TEXTURE_2D, 0, format, gl.RGBA, gl.UNSIGNED_BYTE, image);
    else gl.texImage2D(gl.TEXTURE_2D, 0, format, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(plain[unit]));
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    image?.close();
    gl.uniform1i(uniform(["colours", "rough", "bumps"][unit]), unit);
  }));
  const m = mesh.matrix, corners = Array.from({ length: 8 }, (_, i) => [0, 1, 2].map((axis) => (i & (1 << axis) ? mesh.max : mesh.min)[axis]))
    .map(([x, y, z]) => [0, 1, 2].map((row) => m[row] * x + m[4 + row] * y + m[8 + row] * z + m[12 + row]));
  const low = [0, 1, 2].map((axis) => Math.min(...corners.map((one) => one[axis]))), high = [0, 1, 2].map((axis) => Math.max(...corners.map((one) => one[axis])));
  const centre = low.map((one, axis) => (one + high[axis]) / 2), radius = Math.hypot(...low.map((one, axis) => high[axis] - one)) / 2 || 1;
  gl.uniformMatrix4fv(uniform("place"), false, m);
  gl.uniform3fv(uniform("centre"), centre);
  gl.uniform3fv(uniform("colour"), mesh.colour);
  gl.enable(gl.DEPTH_TEST);

  let turn = ((front + 25) * Math.PI) / 180, tilt = 0.2, near = 1, asked = 0;
  const eye = uniform("eye"), lens = uniform("lens"), away = uniform("distance_");
  const draw = () => {
    asked = 0;
    node.width = Math.max(1, Math.round(node.clientWidth * devicePixelRatio));
    node.height = Math.max(1, Math.round(node.clientHeight * devicePixelRatio));
    const [s, c, a, b] = [Math.sin(turn), Math.cos(turn), Math.sin(tilt), Math.cos(tilt)], ratio = node.width / node.height, far = (radius / LENS) * near * Math.max(1, 0.8 / ratio);
    gl.viewport(0, 0, node.width, node.height);
    gl.uniformMatrix3fv(eye, false, [c, 0, -s, -s * a, b, -c * a, s * b, a, c * b]); // right, up, towards us
    gl.uniform4f(lens, far, 1 / LENS / ratio, 1 / LENS, radius);
    gl.uniform1f(away, far);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (mesh.index) gl.drawElements(gl.TRIANGLES, mesh.index.count, mesh.index.type, 0);
    else gl.drawArrays(gl.TRIANGLES, 0, mesh.position.count);
  };
  const again = () => { asked ||= requestAnimationFrame(draw); };
  const move = (x, y, closer = 1) => { turn -= x; tilt = Math.min(1.5, Math.max(-1.5, tilt + y)); near = Math.min(1.6, Math.max(0.3, near * closer)); again(); };

  const held = new Map(), apart = () => { const [a, b] = [...held.values()]; return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY); };
  node.addEventListener("pointerdown", (event) => { node.setPointerCapture(event.pointerId); held.set(event.pointerId, event); });
  node.addEventListener("pointermove", (event) => {
    const last = held.get(event.pointerId);
    if (!last) return;
    const before = held.size === 2 ? apart() : 0;
    held.set(event.pointerId, event);
    if (held.size === 1) move((event.clientX - last.clientX) / 140, (event.clientY - last.clientY) / 180);
    else if (before) move(0, 0, before / Math.max(1, apart()));
  });
  for (const name of ["pointerup", "pointercancel"]) node.addEventListener(name, (event) => held.delete(event.pointerId));
  node.addEventListener("wheel", (event) => { event.preventDefault(); move(0, 0, Math.exp(event.deltaY / 700)); }, { passive: false });
  node.addEventListener("keydown", (event) => {
    const [x, y] = { ArrowLeft: [-0.2, 0], ArrowRight: [0.2, 0], ArrowUp: [0, 0.15], ArrowDown: [0, -0.15] }[event.key] ?? [];
    if (x === undefined) return;
    event.preventDefault();
    move(x, y);
  });
  const watch = new ResizeObserver(again);
  watch.observe(node);
  return { node, stop: () => { watch.disconnect(); cancelAnimationFrame(asked); gl.getExtension("WEBGL_lose_context")?.loseContext(); } };
}
