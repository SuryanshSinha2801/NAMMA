import walk from '../data/walk.json'

// The camera of each captured frame of the real tour, and the projection that puts floor and place points on the picture.
// Frames: 1440 x 900, horizontal field of view 71.4 degrees, walked along the route the tour itself planned to the door.
export const FRAMES = walk.cams.length
export const ROUTE = walk.pts as [number, number][]
export const LENGTH = walk.L
export const PIC = { w: 1440, h: 900 }
const FOCAL = PIC.w / 2 / Math.tan((71.4 / 2) * (Math.PI / 180))

type V3 = [number, number, number]
export type Cam = { p: V3; f: V3; s: number }
export const camAt = (frame: number): Cam => {
  const c = walk.cams[Math.max(0, Math.min(FRAMES - 1, Math.round(frame)))]
  return { p: [c[0], c[1], c[2]], f: [c[3], c[4], c[5]], s: c[6] }
}

/** A point of the room on the picture, or null behind the camera. */
export function project(cam: Cam, q: V3): { x: number; y: number; depth: number } | null {
  const [fx, fy, fz] = cam.f
  const flat = Math.hypot(fx, fz)
  const right: V3 = [-fz / flat, 0, fx / flat]
  const up: V3 = [-fy * right[2], fz * right[0] * -1 + fx * right[2], fy * right[0]]
  const d: V3 = [q[0] - cam.p[0], q[1] - cam.p[1], q[2] - cam.p[2]]
  const depth = d[0] * fx + d[1] * fy + d[2] * fz
  if (depth < 0.12) return null
  const x = d[0] * right[0] + d[2] * right[2]
  const y = d[0] * up[0] + d[1] * up[1] + d[2] * up[2]
  return { x: PIC.w / 2 + (FOCAL * x) / depth, y: PIC.h / 2 - (FOCAL * y) / depth, depth }
}

// The route every 4 cm, with its direction, so the band can start at the visitor's feet and be drawn on piece by piece
const line = (() => {
  const out: { x: number; z: number; tx: number; tz: number; s: number }[] = []
  let s = 0
  for (let i = 1; i < ROUTE.length; i++) {
    const [ax, az] = ROUTE[i - 1], [bx, bz] = ROUTE[i], l = Math.hypot(bx - ax, bz - az), n = Math.ceil(l / 0.04)
    for (let k = i === 1 ? 0 : 1; k <= n; k++) out.push({ x: ax + ((bx - ax) * k) / n, z: az + ((bz - az) * k) / n, tx: (bx - ax) / l, tz: (bz - az) / l, s: s + (l * k) / n })
    s += l
  }
  return out
})()

const HALF = 0.275
const poly = (pts: ({ x: number; y: number } | null)[]) => pts.filter(Boolean).map((p) => `${p!.x.toFixed(1)},${p!.y.toFixed(1)}`).join(' ')

/** The route band and its arrows on the floor, as the tour draws them, from `drawn` (0 to 1) of the way. */
export function band(cam: Cam, drawn: number) {
  const from = cam.s + 0.5, to = cam.s + (LENGTH - cam.s) * drawn
  const on = line.filter((q) => q.s >= from && q.s <= to)
  if (on.length < 2) return null
  const side = (q: (typeof line)[number], k: number) => project(cam, [q.x + q.tz * HALF * k, 0, q.z - q.tx * HALF * k])
  const L = on.map((q) => side(q, 1)), R = on.map((q) => side(q, -1))
  const arrows: string[] = []
  for (let d = 0.9; d < LENGTH - 0.25; d += 0.85) {
    if (d < from + 0.25 || d > to - 0.1) continue
    const q = line.reduce((a, b) => (Math.abs(b.s - d) < Math.abs(a.s - d) ? b : a))
    const at = (f: number, w: number) => project(cam, [q.x + q.tx * f + q.tz * w, 0, q.z + q.tz * f - q.tx * w])
    arrows.push(poly([at(-0.11, 0.19), at(0.12, 0), at(-0.11, -0.19), at(-0.22, -0.19), at(0.01, 0), at(-0.22, 0.19)]))
  }
  return { fill: poly([...L, ...R.slice().reverse()]), left: poly(L), right: poly(R), arrows }
}
