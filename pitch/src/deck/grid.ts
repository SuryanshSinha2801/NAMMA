import type { Nav } from '../../../colab/real_scenes/final/poi_core.js'

/** The tour's own A* (poi_core.js, flat floor), written again only to keep what it normally throws away: the order in which it
 *  looked at the squares. Same moves, same costs (dearer within 4 squares of an obstacle), same estimate. */
export function search(nav: Pick<Nav, 'w' | 'h' | 'grid' | 'clear'>, s: number, g: number): { seen: number[]; way: number[] } {
  const { w, h, grid, clear } = nav, n = w * h, cost = new Float32Array(n).fill(Infinity), from = new Int32Array(n).fill(-1), shut = new Uint8Array(n)
  const dear = (i: number) => 1 + (1.5 * Math.max(0, 4 - clear[i])) / 4, gx = g % w, gz = (g / w) | 0
  const left = (i: number) => { const dx = Math.abs((i % w) - gx), dz = Math.abs(((i / w) | 0) - gz); return dx + dz - 0.5858 * Math.min(dx, dz) }
  const open: [number, number][] = [[left(s), s]], seen: number[] = []
  cost[s] = 0
  while (open.length) {
    let k = 0; for (let j = 1; j < open.length; j++) if (open[j][0] < open[k][0]) k = j
    const c = open.splice(k, 1)[0][1]
    if (c === g) break
    if (shut[c]) continue
    shut[c] = 1; seen.push(c)
    const cx = c % w, cz = (c / w) | 0
    for (let dz = -1; dz <= 1; dz++) for (let dx = -1; dx <= 1; dx++) {
      const x = cx + dx, z = cz + dz, i = z * w + x
      if ((!dx && !dz) || x < 0 || z < 0 || x >= w || z >= h || !grid[i] || shut[i] || (dx && dz && (!grid[cz * w + x] || !grid[z * w + cx]))) continue
      const t = cost[c] + (dx && dz ? 1.4142 : 1) * 0.5 * (dear(c) + dear(i))
      if (t < cost[i]) { cost[i] = t; from[i] = c; open.push([t + left(i), i]) }
    }
  }
  const way: number[] = []
  if (from[g] >= 0) for (let i = g; i >= 0; i = from[i]) { way.push(i); if (i === s) break }
  return { seen, way: way.reverse() }
}
