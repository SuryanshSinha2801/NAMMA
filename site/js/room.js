// The room on the start page: points of a real NAMMA tour, drawn with plain WebGL 2 (no library). Pure drawing: it knows the
// room, the walk the phone filmed, the route the tour's own planner gave to the door, and the pictures captured along it.
// What is on screen is a function of one number per thing (film, solid, route, frame ...) and a camera; js/story.js moves them.
// Data: scripts/room_points.py.

const VERT = `#version 300 es
precision highp float;
layout(location=0) in vec3 a_p; layout(location=1) in vec3 a_c; layout(location=2) in float a_s; layout(location=3) in float a_t;
uniform mat4 u_view; uniform vec4 u_lens; uniform vec3 u_lo, u_span, u_eye; uniform float u_fill, u_film, u_solid, u_cut, u_big, u_top;
uniform vec3 u_walk[40]; uniform vec3 u_wall[4];
out vec3 v_c; out float v_a;
float hash(float n) { return fract(sin(n * 12.9898) * 43758.5453); }
void main() {
  vec3 q = u_lo + a_p * u_span;
  float id = float(gl_VertexID % 65536), r1 = hash(id), r2 = hash(id + 7.3), r3 = hash(id + 3.1);
  float at = a_t * 0.9 + r1 * 0.04;
  float k = clamp((u_film - at) / 0.06, 0.0, 1.0); float e = 1.0 - pow(1.0 - k, 3.0);
  float w = a_t * 39.0; int i = int(min(floor(w), 38.0));
  vec3 phone = mix(u_walk[i], u_walk[i + 1], w - float(i));
  vec3 arc = vec3(r1 - 0.5, r2 * 0.7, r3 - 0.5) * sin(e * 3.14159) * 0.7;
  vec3 p = mix(phone, q, e) + arc;
  float keep = 1.0 - u_cut * smoothstep(u_top - 0.92, u_top - 0.84, q.y);
  for (int j = 0; j < 4; j++) {
    float eye = dot(u_eye.xz, u_wall[j].xy) - u_wall[j].z, me = dot(q.xz, u_wall[j].xy) - u_wall[j].z;
    keep *= 1.0 - u_cut * smoothstep(0.0, 0.8, -eye) * (1.0 - smoothstep(0.22, 0.34, me)) * smoothstep(0.1, 0.35, q.y);
  }
  vec4 v = u_view * vec4(p, 1.0); float d = -v.z;
  gl_Position = vec4(v.x * u_lens.x + u_lens.z * d, v.y * u_lens.y + u_lens.w * d, (d - 0.05) / 30.0 * 2.0 * d - d, d);
  float size = mix(0.016, (0.034 + a_s * 0.022) * u_fill, u_solid) * mix(0.8, 1.0, e);
  gl_PointSize = keep < 0.02 || k <= 0.0 ? 0.0 : clamp(size * keep * u_big / max(d, 0.05), 1.2, 90.0);
  if (keep < 0.02 || k <= 0.0) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
  vec3 c = pow(a_c, vec3(0.8)); c = mix(vec3(dot(c, vec3(0.3, 0.6, 0.1))), c, 1.25);
  v_c = mix(vec3(0.97, 0.45, 0.2), c, smoothstep(0.35, 1.0, k)); v_a = 1.0;
}`;
const FRAG = `#version 300 es
precision mediump float;
in vec3 v_c; in float v_a; out vec4 o;
void main() { vec2 q = gl_PointCoord * 2.0 - 1.0; float r = dot(q, q); if (r > 1.0) discard; o = vec4(v_c * (1.0 - 0.1 * r), 1.0); }`;

const HOT = '#ff5a1f';
const PIC = { w: 1152, h: 720, tan: Math.tan((71.4 / 2) * (Math.PI / 180)) };      // the captured pictures: their shape and half field of view

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };

/** A file's bytes. A data: address is unpacked here: a page's own rules may forbid fetching it. */
async function read(url) {
  if (url.startsWith('data:')) return Uint8Array.from(atob(url.slice(url.indexOf(',') + 1)), (c) => c.charCodeAt(0)).buffer;
  const r = await fetch(url); if (!r.ok) throw new Error(`${url} ${r.status}`); return r.arrayBuffer();
}

/** Walls as [nx, nz, d]: n points into the room, n.p - d is the distance from the wall. */
function wallPlanes(outline) {
  const mid = [0, 1].map((k) => outline.reduce((s, p) => s + p[k], 0) / outline.length);
  return outline.slice(0, 4).map((a, i) => {
    const b = outline[(i + 1) % outline.length], l = Math.hypot(b[0] - a[0], b[1] - a[1]);
    let n = [-(b[1] - a[1]) / l, (b[0] - a[0]) / l];
    if (n[0] * (mid[0] - a[0]) + n[1] * (mid[1] - a[1]) < 0) n = n.map((v) => -v);
    return [...n, n[0] * a[0] + n[1] * a[1]];
  });
}

/** The route every 4 cm with its direction, so the band can be drawn on piece by piece. */
function routeLine(pts) {
  const out = []; let s = 0;
  for (let i = 1; i < pts.length; i++) {
    const [ax, az] = pts[i - 1], [bx, bz] = pts[i], l = Math.hypot(bx - ax, bz - az), n = Math.ceil(l / 0.04);
    for (let k = i === 1 ? 0 : 1; k <= n; k++) out.push({ x: ax + ((bx - ax) * k) / n, z: az + ((bz - az) * k) / n, tx: (bx - ax) / l, tz: (bz - az) / l, s: s + (l * k) / n });
    s += l;
  }
  return out;
}

/**
 * const room = await openRoom({ gl: canvas, top: canvas, base: 'media/', lite: true })
 * room.draw({ eye, aim, zoom, shift: [x, y], film, solid, cut, walk, phone, route, frame, photo })
 * `base` is a folder, or a function from a file's name to its address (data: addresses work too).
 * Resolves to null where WebGL 2 is missing: the page then keeps its still picture.
 */
export async function openRoom({ gl: canvas, top, base = 'media/', lite = false, maxDpr = 1.75 }) {
  const gl = canvas.getContext('webgl2', { alpha: true, antialias: true, powerPreference: 'high-performance' });
  if (!gl) return null;
  const at = typeof base === 'function' ? base : (f) => base + f;
  const [info, buf] = await Promise.all([
    read(at('room.json')).then((b) => JSON.parse(new TextDecoder().decode(b))),
    read(at(lite ? 'room-lite.bin' : 'room.bin')),
  ]);
  if (gl.isContextLost()) return null;                  // the visitor left the page, or the graphics card gave up, while it loaded
  const count = Math.floor(buf.byteLength / 11);
  const program = gl.createProgram();
  for (const [type, src] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, FRAG]]) {
    const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || 'shader');
    gl.attachShader(program, s);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || 'link');
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  // 11-byte records are not aligned for the u16 positions: repack to 12
  const src = new Uint8Array(buf), packed = new Uint8Array(count * 12);
  for (let i = 0; i < count; i++) for (let k = 0; k < 11; k++) packed[i * 12 + k] = src[i * 11 + k];
  gl.bufferData(gl.ARRAY_BUFFER, packed, gl.STATIC_DRAW);
  gl.vertexAttribPointer(0, 3, gl.UNSIGNED_SHORT, true, 12, 0);
  gl.vertexAttribPointer(1, 3, gl.UNSIGNED_BYTE, true, 12, 6);
  gl.vertexAttribPointer(2, 1, gl.UNSIGNED_BYTE, true, 12, 9);
  gl.vertexAttribPointer(3, 1, gl.UNSIGNED_BYTE, true, 12, 10);
  for (let i = 0; i < 4; i++) gl.enableVertexAttribArray(i);
  gl.enable(gl.DEPTH_TEST);
  const u = {}; for (const n of ['view', 'fill', 'lens', 'lo', 'span', 'eye', 'film', 'solid', 'cut', 'big', 'top', 'walk', 'wall']) u[n] = gl.getUniformLocation(program, `u_${n}`);
  const walk = info.walk, at40 = [];
  for (let i = 0; i < 40; i++) at40.push(...walkAt(i / 39).p);
  gl.uniform3fv(u.walk, at40); gl.uniform3fv(u.wall, wallPlanes(info.outline).flat());
  gl.uniform3fv(u.lo, info.lo); gl.uniform3fv(u.span, sub(info.hi, info.lo)); gl.uniform1f(u.top, info.height); gl.uniform1f(u.fill, lite ? 2 : 1.12);

  function walkAt(t) {
    const f = Math.max(0, Math.min(1, t)) * (walk.length - 1), i = Math.min(walk.length - 2, Math.floor(f)), k = f - i;
    const m = walk[i].map((v, j) => v + (walk[i + 1][j] - v) * k);
    return { p: m.slice(0, 3), f: unit(m.slice(3)) };
  }

  const g = top.getContext('2d'), line = routeLine(info.route), pics = [];
  let W = 0, H = 0, dpr = 1, lens = null, loading = null;

  function size() {
    const r = canvas.getBoundingClientRect(); dpr = Math.min(window.devicePixelRatio || 1, maxDpr);
    W = Math.max(1, r.width); H = Math.max(1, r.height);
    for (const c of [canvas, top]) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    gl.viewport(0, 0, canvas.width, canvas.height);
  }

  /** A point of the room on the page (CSS pixels), or null when it is behind the camera. */
  function project(q) {
    const d = sub(q, lens.eye), depth = dot(d, lens.f);
    if (depth < 0.12) return null;
    return { x: lens.cx + (lens.focal * dot(d, lens.r)) / depth, y: lens.cy - (lens.focal * dot(d, lens.u)) / depth, depth };
  }

  function path(points, close) {
    g.beginPath(); let on = false;
    for (const p of points) { if (!p) { if (!close) on = false; continue; } if (on) g.lineTo(p.x, p.y); else { g.moveTo(p.x, p.y); on = true; } }
    if (close) g.closePath();
  }

  function drawWalk(t, phone, alpha) {
    g.globalAlpha = alpha;
    const n = 160, pts = []; for (let i = 0; i <= n * t; i++) pts.push(project(walkAt(i / n).p));
    pts.push(project(walkAt(t).p));
    g.lineJoin = g.lineCap = 'round'; g.strokeStyle = HOT; g.lineWidth = 3; path(pts); g.stroke(); g.globalAlpha = 1;
    if (!phone) return;
    // the phone, as the picture it is taking: a small frame in front of the lens
    const { p, f } = walkAt(t), r = unit(cross(f, [0, 1, 0])), up = cross(r, f), far = 0.62, hw = 0.2, hh = 0.36;
    const at = (a, b) => project([0, 1, 2].map((k) => p[k] + f[k] * far + r[k] * a * hw + up[k] * b * hh)), c = project(p);
    const quad = [at(-1, 1), at(1, 1), at(1, -1), at(-1, -1)];
    if (!c || quad.some((q) => !q)) return;
    g.lineWidth = 1.5; g.globalAlpha = 0.9 * alpha; for (const q of quad) { path([c, q]); g.stroke(); }
    g.globalAlpha = 0.28 * alpha; g.fillStyle = HOT; path(quad, true); g.fill(); g.globalAlpha = alpha; g.lineWidth = 3; g.stroke();
    g.beginPath(); g.arc(c.x, c.y, 6, 0, 7); g.fillStyle = '#fff'; g.fill(); g.stroke(); g.globalAlpha = 1;
  }

  /** The way on the floor from `a` metres on, `drawn` (0 to 1) of what is left of it. */
  function drawRoute(drawn, a, alpha) {
    const b = a + (info.length - a) * drawn, on = line.filter((q) => q.s >= a && q.s <= b);
    if (on.length < 2) return;
    const side = (q, k) => project([q.x + q.tz * 0.25 * k, 0.01, q.z - q.tx * 0.25 * k]);
    const L = on.map((q) => side(q, 1)), R = on.map((q) => side(q, -1));
    g.globalAlpha = 0.82 * alpha; g.fillStyle = HOT; path([...L, ...R.slice().reverse()].filter(Boolean), true); g.fill();
    g.globalAlpha = alpha; g.fillStyle = '#fff';
    for (let d = 0.5; d < info.length - 0.2; d += 0.62) {
      if (d < a + 0.2 || d > b - 0.1) continue;
      const q = line.reduce((m, n) => (Math.abs(n.s - d) < Math.abs(m.s - d) ? n : m)), tip = (f, w) => project([q.x + q.tx * f + q.tz * w, 0.01, q.z + q.tz * f - q.tx * w]);
      path([tip(-0.1, 0.15), tip(0.1, 0), tip(-0.1, -0.15), tip(-0.19, -0.15), tip(0.01, 0), tip(-0.19, 0.15)].filter(Boolean), true); g.fill();
    }
    g.globalAlpha = 1;
  }

  function label(q, text, alpha) {
    const p = project(q); if (!p || alpha <= 0) return;
    g.globalAlpha = alpha; g.font = '700 15px "Plus Jakarta Sans", sans-serif'; g.textBaseline = 'middle'; g.textAlign = 'center';
    const w = g.measureText(text).width + 24, x = Math.max(w / 2 + 12, Math.min(W - w / 2 - 12, p.x)), y = p.y - 34;
    g.fillStyle = '#1b1917'; g.beginPath(); g.roundRect(x - w / 2, y - 16, w, 32, 8); g.fill(); g.fillStyle = '#fff'; g.fillText(text, x, y + 1);
    g.beginPath(); g.arc(p.x, p.y, 7, 0, 7); g.fillStyle = HOT; g.fill(); g.lineWidth = 3; g.strokeStyle = '#fff'; g.stroke(); g.globalAlpha = 1;
  }

  /** Fetch the pictures of the walk to the door (about 1.4 MB, half of them on phones). Call it when the visitor gets near. */
  function loadWalk(onPicture) {
    if (loading) return loading;
    const step = lite ? 2 : 1, want = []; for (let i = 0; i < info.cams.length; i += step) want.push(i);
    const one = (i) => new Promise((done) => {
      const im = new Image(); im.onload = () => { pics[i] = im; onPicture?.(i); done(); }; im.onerror = () => done();
      im.src = at(`walk/${String(i).padStart(2, '0')}.webp`);
    });
    loading = (async () => { for (let i = 0; i < want.length; i += 6) await Promise.all(want.slice(i, i + 6).map(one)); })();
    return loading;
  }

  function picture(frame) {
    const at = Math.round(frame);
    for (let d = 0; d < info.cams.length; d++) { const im = pics[at - d] || pics[at + d]; if (im) return im; }
    return null;
  }

  function draw(s) {
    if (!W) size();
    const f = unit(sub(s.aim, s.eye)), r = unit(cross(f, Math.abs(f[1]) > 0.999 ? [1, 0, 0] : [0, 1, 0])), up = cross(r, f);
    const cover = Math.max(W, H * (PIC.w / PIC.h)) / 2 / PIC.tan, focal = cover * (s.zoom ?? 1), [sx, sy] = s.shift || [0, 0];
    lens = { eye: s.eye, f, r, u: up, focal, cx: W / 2 + (sx * W) / 2, cy: H / 2 - (sy * H) / 2 };
    const pic = s.photo > 0 ? picture(s.frame || 0) : null;
    gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    if (!(pic && s.photo >= 1)) {
      gl.uniformMatrix4fv(u.view, false, [r[0], up[0], -f[0], 0, r[1], up[1], -f[1], 0, r[2], up[2], -f[2], 0, -dot(r, s.eye), -dot(up, s.eye), dot(f, s.eye), 1]);
      gl.uniform4f(u.lens, (2 * focal) / W, (2 * focal) / H, sx, sy); gl.uniform3fv(u.eye, s.eye);
      gl.uniform1f(u.film, s.film); gl.uniform1f(u.solid, s.solid); gl.uniform1f(u.cut, s.cut); gl.uniform1f(u.big, focal * dpr);
      gl.drawArrays(gl.POINTS, 0, count);
    }
    g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
    if (pic) {
      const k = Math.max(W / PIC.w, H / PIC.h); g.globalAlpha = Math.min(1, s.photo);
      g.drawImage(pic, (W - PIC.w * k) / 2, (H - PIC.h * k) / 2, PIC.w * k, PIC.h * k); g.globalAlpha = 1;
    }
    if (s.walk > 0 && (s.walkAlpha ?? 1) > 0) drawWalk(Math.min(1, s.walk), s.phone, s.walkAlpha ?? 1);
    if (s.route > 0) drawRoute(Math.min(1, s.route), s.from || 0, s.routeAlpha ?? 1);
    if (s.door > 0) label([-3.3, s.doorY ?? 1.35, -0.36], s.doorText || 'Door', s.door);
  }

  return { info, draw, size, cover: () => Math.max(W, H * (PIC.w / PIC.h)) / 2 / PIC.tan, box: () => [W, H], project, walkAt, loadWalk, camAt(i) { const c = info.cams[Math.max(0, Math.min(info.cams.length - 1, Math.round(i)))]; return { p: c.slice(0, 3), f: c.slice(3, 6), s: c[6] }; } };
}
