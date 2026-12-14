// Real-photo detail (11 Dec). When the visitor stops, every pixel's surface point (from the room mesh, collision.glb) is
// projected into the three filmed frames nearest to the view (photos.json, photos/*.jpg), checked against each frame's own
// view of the mesh so a wall in between hides it, and the frames' colours are blended by how close each frame's ray is to the
// visitor's ray. This is the training-free core of Sample&Fuse (arXiv 2612.13496, which learns the blend) and of unstructured
// lumigraph rendering (Buehler et al., SIGGRAPH 2001). The splat model stays underneath; the layer fades out while moving, at
// frame borders and wherever no frame saw the point, so it only ever adds real pixels. Off unless the tour has photos.json;
// ?photo=1 turns it on (off by default since 12 Dec, see below); the chip turns it off. Own WebGL2 canvas over the viewer's, pointer-events none.
{
  // Off unless ?photo=1 (12 Dec, run 7): within 3 degrees of a filmed view the model already shows what the frame shows, and
// further off no frame applies, so on the switch room it added nothing visible; whole photos also made white walls blotchy.
const PH = { cams: null, meta: null, gl: null, cv: null, mesh: null, n: 0, tex: new Map(), fade: 0, want: 1, still: 0,
    last: null, dirty: true, on: /[?&]photo=1/.test(location.search) || localStorage.getItem('nm-photo') === '1', chip: null };
  const phCam = () => { const a = window.app; const c = a && a.root ? a.root.findComponents('camera')[0] : null; return c; };

  function phGLB(buf) {                                   // positions and triangles of every mesh in a GLB, node transforms applied
    const dv = new DataView(buf); let off = 12, J = null, B = null;
    while (off < buf.byteLength) { const len = dv.getUint32(off, true), ty = dv.getUint32(off + 4, true);
      if (ty === 0x4E4F534A) J = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, off + 8, len))); else if (ty === 0x004E4942) B = buf.slice(off + 8, off + 8 + len);
      off += 8 + len; }
    const T = { 5126: Float32Array, 5125: Uint32Array, 5123: Uint16Array, 5121: Uint8Array }, C = { SCALAR: 1, VEC3: 3, VEC4: 4 };
    const acc = (i) => { const a = J.accessors[i], v = J.bufferViews[a.bufferView], A = T[a.componentType], k = C[a.type], st = v.byteStride || 0;
      const o = (v.byteOffset || 0) + (a.byteOffset || 0);
      if (!st || st === k * A.BYTES_PER_ELEMENT) return new A(B.slice(o, o + a.count * k * A.BYTES_PER_ELEMENT));
      const out = new A(a.count * k), src = new DataView(B);                                 // interleaved (not what trimesh writes)
      for (let n = 0; n < a.count; n++) for (let j = 0; j < k; j++) out[n * k + j] = src.getFloat32(o + n * st + j * 4, true);
      return out; };
    const mul = (a, b) => { const o = new Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k]; o[c * 4 + r] = s; } return o; };
    const local = (nd) => { if (nd.matrix) return nd.matrix.slice(); const t = nd.translation || [0, 0, 0], q = nd.rotation || [0, 0, 0, 1], s = nd.scale || [1, 1, 1];
      const [x, y, z, w] = q; return [(1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + z * w) * s[0], 2 * (x * z - y * w) * s[0], 0,
        2 * (x * y - z * w) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + x * w) * s[1], 0,
        2 * (x * z + y * w) * s[2], 2 * (y * z - x * w) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0, t[0], t[1], t[2], 1]; };
    const P = [], I = []; let base = 0;
    const addMesh = (mi, M) => { for (const pr of J.meshes[mi].primitives) { if (pr.mode !== undefined && pr.mode !== 4) continue;
      const p = acc(pr.attributes.POSITION), n = p.length / 3;
      for (let i = 0; i < n; i++) { const x = p[3 * i], y = p[3 * i + 1], z = p[3 * i + 2];
        P.push(M[0] * x + M[4] * y + M[8] * z + M[12], M[1] * x + M[5] * y + M[9] * z + M[13], M[2] * x + M[6] * y + M[10] * z + M[14]); }
      if (pr.indices !== undefined) { const ix = acc(pr.indices); for (let i = 0; i < ix.length; i++) I.push(ix[i] + base); } else for (let i = 0; i < n; i++) I.push(i + base);
      base += n; } };
    const walk = (ni, M) => { const nd = J.nodes[ni], W = mul(M, local(nd)); if (nd.mesh !== undefined) addMesh(nd.mesh, W); (nd.children || []).forEach((c) => walk(c, W)); };
    const id = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
    if (J.nodes && J.nodes.length) ((J.scenes && J.scenes[J.scene || 0] && J.scenes[J.scene || 0].nodes) || J.nodes.map((_, i) => i)).forEach((i) => walk(i, id));
    else (J.meshes || []).forEach((_, i) => addMesh(i, id));
    return { pos: new Float32Array(P), idx: new Uint32Array(I) };
  }

  const VS_D = `#version 300 es
in vec3 aP; uniform mat4 uVP; void main() { gl_Position = uVP * vec4(aP, 1.0); }`;
  const FS_D = `#version 300 es
precision highp float; out vec4 o; void main() { o = vec4(1.0); }`;
  const VS_Q = `#version 300 es
out vec2 vUv; void main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); vUv = p; gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }`;
  const FS_Q = `#version 300 es
precision highp float; precision highp sampler2D;
in vec2 vUv; out vec4 o;
uniform sampler2D uDepth, uI0, uI1, uI2, uS0, uS1, uS2; uniform mat4 uInv; uniform vec3 uEye; uniform int uN; uniform float uFade;
uniform mat3 uR[3]; uniform vec3 uC[3]; uniform vec4 uK[3]; uniform float uA, uB;
vec4 take(int i, vec3 P, vec3 vd, sampler2D img, sampler2D sd) {
  vec3 x = uR[i] * (P - uC[i]); if (x.z < 0.05) return vec4(0.0);
  vec2 uv = vec2(uK[i].x * x.x / x.z + uK[i].z, uK[i].y * x.y / x.z + uK[i].w);
  if (uv.x < 0.0 || uv.y < 0.0 || uv.x > 1.0 || uv.y > 1.0) return vec4(0.0);
  float edge = smoothstep(0.0, 0.06, min(min(uv.x, 1.0 - uv.x), min(uv.y, 1.0 - uv.y)));
  float zs = uB / ((texture(sd, uv).r * 2.0 - 1.0) - uA);           // the frame's own nearest surface along this ray
  if (x.z > zs * 1.03 + 0.04) return vec4(0.0);                      // something stood between the frame and this point
  float ang = acos(clamp(dot(vd, normalize(P - uC[i])), -1.0, 1.0));
  float w = exp(-pow(ang / 0.05, 2.0)) * edge;                       // 0.05 rad: about 3 degrees between the two rays; wider ghosts
                                                                      // wherever the room mesh is off (tested 12 Dec at 0.12)
  vec3 hi = texture(img, uv).rgb, lo = texture(img, uv, 2.5).rgb;  // fine detail only: the frame minus its own blur (12 Dec, run 7:
  float dl = dot(hi - lo, vec3(0.299, 0.587, 0.114));                // whole photos made white walls blotchy, each frame having its own
  return vec4(vec3(dl) * w, w);                                      // exposure); brightness and colour stay the model's
}
void main() {
  float d = texture(uDepth, vUv).r; if (d >= 0.99999 || uN == 0) { o = vec4(0.0); return; }
  vec4 h = uInv * vec4(vUv * 2.0 - 1.0, d * 2.0 - 1.0, 1.0); vec3 P = h.xyz / h.w; vec3 vd = normalize(P - uEye);
  vec4 s = take(0, P, vd, uI0, uS0);
  if (uN > 1) s += take(1, P, vd, uI1, uS1);
  if (uN > 2) s += take(2, P, vd, uI2, uS2);
  if (s.a < 1e-3) { o = vec4(0.0); return; }
  float a = clamp(s.a * 1.5, 0.0, 1.0) * uFade; o = vec4(clamp(vec3(0.5) + s.rgb / s.a * 2.0, 0.0, 1.0) * a, a);   // 0.5 = no change (CSS overlay)
}`;
  const SN = 0.05, SF = 60.0, SA = (SF + SN) / (SF - SN), SB = -2 * SF * SN / (SF - SN);   // the frames' own depth: near, far

  function phProg(gl, vs, fs) { const p = gl.createProgram(); for (const [t, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); gl.attachShader(p, s); }
    gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p)); return p; }
  function phTarget(gl, w, h) { const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.DEPTH_COMPONENT24, w, h, 0, gl.DEPTH_COMPONENT, gl.UNSIGNED_INT, null);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    const f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, t, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); return { t, f, w, h }; }
  function phDepth(T, vp) { const gl = PH.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, T.f); gl.viewport(0, 0, T.w, T.h); gl.enable(gl.DEPTH_TEST);
    gl.depthMask(true); gl.colorMask(false, false, false, false); gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT); gl.disable(gl.CULL_FACE);
    gl.useProgram(PH.pD); gl.uniformMatrix4fv(PH.uVP, false, vp); gl.bindVertexArray(PH.vao); gl.drawElements(gl.TRIANGLES, PH.n, gl.UNSIGNED_INT, 0);
    gl.colorMask(true, true, true, true); gl.bindFramebuffer(gl.FRAMEBUFFER, null); }
  function phSrcVP(c) {                                   // GL clip matrix of a filmed frame (OpenCV camera: x right, y down, z forward)
    const m = PH.meta, W = m.w, H = m.h, R = c.slice(3), p = c.slice(0, 3);
    const v = [0, 1, 2].map((r) => [R[r], R[3 + r], R[6 + r]]);   // rows of R^T (world -> camera)
    const t = v.map((row) => -(row[0] * p[0] + row[1] * p[1] + row[2] * p[2]));
    const a = 2 * m.fx / W, b = 2 * m.cx / W - 1, e = 2 * m.fy / H, f = 2 * m.cy / H - 1;
    const row = [[a * v[0][0] + b * v[2][0], a * v[0][1] + b * v[2][1], a * v[0][2] + b * v[2][2], a * t[0] + b * t[2]],
      [-(e * v[1][0] + f * v[2][0]), -(e * v[1][1] + f * v[2][1]), -(e * v[1][2] + f * v[2][2]), -(e * t[1] + f * t[2])],
      [SA * v[2][0], SA * v[2][1], SA * v[2][2], SA * t[2] + SB], [v[2][0], v[2][1], v[2][2], t[2]]];
    const M = new Float32Array(16); for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) M[k * 4 + r] = row[r][k]; return M; }
  function phInv(m) { const a = m, o = new Float32Array(16);
    const b00 = a[0] * a[5] - a[1] * a[4], b01 = a[0] * a[6] - a[2] * a[4], b02 = a[0] * a[7] - a[3] * a[4], b03 = a[1] * a[6] - a[2] * a[5],
      b04 = a[1] * a[7] - a[3] * a[5], b05 = a[2] * a[7] - a[3] * a[6], b06 = a[8] * a[13] - a[9] * a[12], b07 = a[8] * a[14] - a[10] * a[12],
      b08 = a[8] * a[15] - a[11] * a[12], b09 = a[9] * a[14] - a[10] * a[13], b10 = a[9] * a[15] - a[11] * a[13], b11 = a[10] * a[15] - a[11] * a[14];
    let det = b00 * b11 - b01 * b10 + b02 * b09 + b03 * b08 - b04 * b07 + b05 * b06; if (!det) return null; det = 1 / det;
    o[0] = (a[5] * b11 - a[6] * b10 + a[7] * b09) * det; o[1] = (a[2] * b10 - a[1] * b11 - a[3] * b09) * det; o[2] = (a[13] * b05 - a[14] * b04 + a[15] * b03) * det;
    o[3] = (a[10] * b04 - a[9] * b05 - a[11] * b03) * det; o[4] = (a[6] * b08 - a[4] * b11 - a[7] * b07) * det; o[5] = (a[0] * b11 - a[2] * b08 + a[3] * b07) * det;
    o[6] = (a[14] * b02 - a[12] * b05 - a[15] * b01) * det; o[7] = (a[8] * b05 - a[10] * b02 + a[11] * b01) * det; o[8] = (a[4] * b10 - a[5] * b08 + a[7] * b06) * det;
    o[9] = (a[1] * b08 - a[0] * b10 - a[3] * b06) * det; o[10] = (a[12] * b04 - a[13] * b02 + a[15] * b00) * det; o[11] = (a[9] * b02 - a[8] * b04 - a[11] * b00) * det;
    o[12] = (a[5] * b07 - a[4] * b09 - a[6] * b06) * det; o[13] = (a[0] * b09 - a[1] * b07 + a[2] * b06) * det; o[14] = (a[13] * b01 - a[12] * b03 - a[14] * b00) * det;
    o[15] = (a[8] * b03 - a[9] * b01 + a[10] * b00) * det; return o; }
  function phMul(a, b) { const o = new Float32Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k]; o[c * 4 + r] = s; } return o; }

  function phFrame(i) {                                   // a filmed frame as a texture plus its own depth of the mesh (cached, 9 kept)
    let e = PH.tex.get(i); if (e) { e.used = performance.now(); return e.ready ? e : null; }
    const gl = PH.gl; e = { ready: false, used: performance.now() }; PH.tex.set(i, e);
    const im = new Image(); im.crossOrigin = 'anonymous';
    im.onload = () => { if (!PH.tex.has(i)) return; e.img = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, e.img);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, im); gl.generateMipmap(gl.TEXTURE_2D); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      try { e.sd = phTarget(gl, 512, Math.max(2, Math.round(512 * PH.meta.h / PH.meta.w))); phDepth(e.sd, phSrcVP(PH.cams[i])); e.ready = true; }
      catch (err) { e.failed = String(err); } PH.dirty = true; };
    im.onerror = () => { e.failed = true; }; im.src = PH.meta.files[i];
    if (PH.tex.size > 9) { const old = [...PH.tex.entries()].filter(([k]) => k !== i).sort((x, y) => x[1].used - y[1].used)[0];
      if (old) { const [k, o] = old; if (o.img) gl.deleteTexture(o.img); if (o.sd) { gl.deleteTexture(o.sd.t); gl.deleteFramebuffer(o.sd.f); } PH.tex.delete(k); } }
    return null; }

  function phPick(eye, fwd) {                             // the 3 nearest frames looking the same way (unstructured lumigraph's choice)
    const sc = []; for (let i = 0; i < PH.cams.length; i++) { const c = PH.cams[i];
      const dot = c[5] * fwd[0] + c[8] * fwd[1] + c[11] * fwd[2]; if (dot < 0.5) continue;           // R's third column: the frame's forward
      const d = Math.hypot(c[0] - eye[0], c[1] - eye[1], c[2] - eye[2]); sc.push([d + 1.5 * (1 - dot), i]); }
    sc.sort((a, b) => a[0] - b[0]); return sc.slice(0, 3).filter((s) => s[0] < 2.5).map((s) => s[1]); }

  function phChip() { if (PH.chip) return; const c = document.createElement('button'); c.id = 'nm-phchip'; c.type = 'button';
    c.title = 'Real filmed photos are blended in where the camera saw the room. Tap to turn off.';
    c.style.cssText = 'position:fixed;left:50%;top:calc(env(safe-area-inset-top,0px) + 62px);transform:translateX(-50%);z-index:30;font:600 12px/1 system-ui,sans-serif;'
      + 'padding:7px 11px;border-radius:999px;border:1px solid rgba(255,255,255,.25);background:rgba(20,20,24,.72);color:#fff;opacity:0;transition:opacity .25s;pointer-events:none;cursor:pointer';
    c.onclick = () => { PH.on = false; localStorage.setItem('nm-photo', '0'); PH.fade = 0; PH.dirty = true; c.style.opacity = 0; c.style.pointerEvents = 'none'; };
    document.body.appendChild(c); PH.chip = c; }

  function phTick() {
    requestAnimationFrame(phTick); const cam = phCam(), vc = window.app && window.app.graphicsDevice && window.app.graphicsDevice.canvas;
    if (!cam || !vc || !PH.gl) return; const gl = PH.gl, cv = PH.cv, now = performance.now();
    const r = vc.getBoundingClientRect(), dpr = Math.min(window.devicePixelRatio || 1, 1.5), W = Math.max(2, Math.round(r.width * dpr)), H = Math.max(2, Math.round(r.height * dpr));
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; PH.dirty = true; if (PH.vt) { gl.deleteTexture(PH.vt.t); gl.deleteFramebuffer(PH.vt.f); } PH.vt = phTarget(gl, W, H); }
    Object.assign(cv.style, { left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px' });
    const VP = phMul(cam.projectionMatrix.data, cam.viewMatrix.data), key = Array.from(VP).map((x) => x.toFixed(5)).join(',');
    const ep0 = cam.entity.getPosition(), fw0 = cam.entity.forward, pose = [ep0.x, ep0.y, ep0.z, fw0.x, fw0.y, fw0.z, cam.projectionMatrix.data[5]];
    if (key !== PH.last) { PH.last = key; PH.dirty = true;                  // redraw on any change; "moving" only past 2 mm or ~0.1 deg
      const q = PH.pose, mv = !q || Math.hypot(pose[0] - q[0], pose[1] - q[1], pose[2] - q[2]) > 0.002
        || 1 - (pose[3] * q[3] + pose[4] * q[4] + pose[5] * q[5]) > 2e-6 || Math.abs(pose[6] - q[6]) > 1e-3;
      if (mv) { PH.pose = pose; PH.still = now; } }
    const target = PH.on && now - PH.still > 350 ? 1 : 0, f0 = PH.fade;
    PH.fade = target ? Math.min(1, PH.fade + 0.08) : 0;                     // in over ~0.2 s once still, out at once on any move
    if (PH.chip) { const show = PH.fade > 0.5 && PH.used; PH.chip.style.opacity = show ? 1 : 0; PH.chip.style.pointerEvents = show ? 'auto' : 'none'; }
    if (!PH.dirty && f0 === PH.fade) return; PH.dirty = false;
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, W, H); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
    if (!PH.fade) { PH.used = 0; return; }
    const ep = cam.entity.getPosition(), fw = cam.entity.forward, eye = [ep.x, ep.y, ep.z];
    const pick = phPick(eye, [fw.x, fw.y, fw.z]).map((i) => [i, phFrame(i)]).filter((x) => x[1]);
    PH.used = pick.length; if (!pick.length) return;
    phDepth(PH.vt, VP); const inv = phInv(VP); if (!inv) return;
    gl.disable(gl.DEPTH_TEST); gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, W, H); gl.useProgram(PH.pQ);
    const u = PH.uQ; gl.uniformMatrix4fv(u.uInv, false, inv); gl.uniform3fv(u.uEye, eye); gl.uniform1i(u.uN, pick.length); gl.uniform1f(u.uFade, PH.fade);
    gl.uniform1f(u.uA, SA); gl.uniform1f(u.uB, SB); const m = PH.meta, Rs = [], Cs = [], Ks = [];
    pick.forEach(([i]) => { const c = PH.cams[i]; Rs.push(...c.slice(3)); Cs.push(c[0], c[1], c[2]); Ks.push(m.fx / m.w, m.fy / m.h, m.cx / m.w, m.cy / m.h); });
    while (Rs.length < 27) Rs.push(0); while (Cs.length < 9) Cs.push(0); while (Ks.length < 12) Ks.push(0);
    gl.uniformMatrix3fv(u.uR, false, Rs); gl.uniform3fv(u.uC, Cs); gl.uniform4fv(u.uK, Ks);       // row-major R read as column-major = R^T
    const bind = (unit, tex, name) => { gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(u[name], unit); };
    bind(0, PH.vt.t, 'uDepth');
    for (let k = 0; k < 3; k++) { const e = (pick[k] || pick[0])[1]; bind(1 + k, e.img, 'uI' + k); bind(4 + k, e.sd.t, 'uS' + k); }
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.bindVertexArray(PH.vq); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.disable(gl.BLEND);
    window.nammaPhoto = { frames: pick.map((p) => p[0]), fade: PH.fade };
  }

  (async function phStart() {
    if (!PH.on) return;                                     // off: nothing fetched, no canvas
    let meta; try { const r = await fetch('./photos.json', { cache: 'no-cache' }); if (!r.ok) return; meta = await r.json(); } catch (e) { return; }
    if (!meta || !meta.cams || !meta.cams.length) return;
    const cv = document.createElement('canvas'); cv.id = 'nm-photo';
    cv.style.cssText = 'position:fixed;pointer-events:none;left:0;top:0;mix-blend-mode:overlay';   // detail over the model's own picture; right after the viewer's canvas: under every control
    const gl = cv.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false });
    if (!gl) return;
    let mesh; try { const cu = (document.documentElement.innerHTML.match(/"collisionUrl":\s*"([^"]+)"/) || [])[1] || './collision.glb';
      mesh = phGLB(await (await fetch(cu)).arrayBuffer()); } catch (e) { console.warn('photo layer: no room mesh', e); return; }
    if (!mesh.idx.length) return;
    PH.meta = meta; PH.cams = meta.cams; PH.gl = gl; PH.cv = cv; window.nammaPhotoLayer = PH;   // for the live check and tests
    try { PH.pD = phProg(gl, VS_D, FS_D); PH.pQ = phProg(gl, VS_Q, FS_Q); } catch (e) { console.warn('photo layer: shaders', e); return; }
    PH.uVP = gl.getUniformLocation(PH.pD, 'uVP'); PH.uQ = {};
    for (const n of ['uDepth', 'uI0', 'uI1', 'uI2', 'uS0', 'uS1', 'uS2', 'uInv', 'uEye', 'uN', 'uFade', 'uR', 'uC', 'uK', 'uA', 'uB']) PH.uQ[n] = gl.getUniformLocation(PH.pQ, n);
    PH.vao = gl.createVertexArray(); gl.bindVertexArray(PH.vao);
    const vb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, vb); gl.bufferData(gl.ARRAY_BUFFER, mesh.pos, gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(PH.pD, 'aP'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 0, 0);
    const ib = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, mesh.idx, gl.STATIC_DRAW);
    PH.n = mesh.idx.length; gl.bindVertexArray(null); PH.vq = gl.createVertexArray();
    const vc = () => window.app && window.app.graphicsDevice && window.app.graphicsDevice.canvas;
    const put = () => { const v = vc(); if (!v) return setTimeout(put, 300); v.insertAdjacentElement('afterend', cv); phChip(); PH.chip.textContent = 'Real photo'; phTick(); };
    put();
  })();
}
