import type { ReactNode } from 'react'
import type { Hue } from './Deck'
import { useTall } from './use'

type Side = 'l' | 'r' | 't' | 'b'
/** Nodes. x and y: the middle of the box, in slide pixels. `ask`: a decision. `end`: a result. */
export type Node = { id: string; x: number; y: number; w?: number; h?: number; t: ReactNode; d?: ReactNode; hue?: Hue; ask?: boolean; end?: boolean }
/** `maybe`: a way that is only taken sometimes, drawn dashed and never lit. */
export type Edge = { a: string; b: string; out?: Side; in?: Side; via?: [number, number][]; say?: string; at?: [number, number]; maybe?: boolean }

const DIR: Record<Side, [number, number]> = { l: [-1, 0], r: [1, 0], t: [0, -1], b: [0, 1] }
/** Straight runs with rounded corners through the points. */
function bend(pts: [number, number][], r = 18) {
  let d = `M${pts[0].join(' ')}`
  for (let i = 1; i < pts.length - 1; i++) {
    const [p, q, n] = [pts[i - 1], pts[i], pts[i + 1]], a = Math.hypot(q[0] - p[0], q[1] - p[1]), b = Math.hypot(n[0] - q[0], n[1] - q[1]), k = Math.min(r, a / 2, b / 2)
    d += `L${q[0] + ((p[0] - q[0]) / a) * k} ${q[1] + ((p[1] - q[1]) / a) * k}Q${q[0]} ${q[1]} ${q[0] + ((n[0] - q[0]) / b) * k} ${q[1] + ((n[1] - q[1]) / b) * k}`
  }
  return `${d}L${pts[pts.length - 1].join(' ')}`
}

/** A flowchart that can be walked through: boxes in `lit` and the lines between them are done, `hot` is the one being explained. */
export function Flow({ w, h, nodes, edges, lit, hot, pick, label }: { w: number; h: number; nodes: Node[]; edges: Edge[]; lit: Set<string>; hot?: string; pick?: (id: string) => void; label: string }) {
  const tall = useTall(), by = Object.fromEntries(nodes.map((n) => [n.id, n]))
  const port = (n: Node, s: Side): [number, number] => [n.x + (DIR[s][0] * (n.w ?? 190)) / 2, n.y + (DIR[s][1] * (n.h ?? 96)) / 2]
  const paths = edges.map((e) => {
    const a = by[e.a], b = by[e.b], out = e.out ?? 'r', inn = e.in ?? 'l', p = port(a, out), z = port(b, inn), tip: [number, number] = [z[0] + DIR[inn][0] * 13, z[1] + DIR[inn][1] * 13]
    const pts: [number, number][] = [p, ...(e.via ?? (p[1] === z[1] || p[0] === z[0] ? [] : out === 'r' || out === 'l' ? [[(p[0] + z[0]) / 2, p[1]], [(p[0] + z[0]) / 2, z[1]]] as [number, number][] : [[p[0], (p[1] + z[1]) / 2], [z[0], (p[1] + z[1]) / 2]] as [number, number][])), tip]
    const [x, y] = tip, [dx, dy] = DIR[inn]
    return { e, d: bend(pts), head: `M${x + dx * 13 + dy * 9} ${y + dy * 13 + dx * 9}L${x} ${y}L${x + dx * 13 - dy * 9} ${y + dy * 13 - dx * 9}`, on: !e.maybe && lit.has(e.a) && lit.has(e.b) }
  })
  return (
    <div className="flow" role="group" aria-label={label} style={tall ? undefined : { width: `${w / 10}rem`, height: `${h / 10}rem` }}>
      {!tall && (
        <svg viewBox={`0 0 ${w} ${h}`} aria-hidden="true">
          {paths.map(({ e, d, head }) => <g key={`${e.a}${e.b}`} className="flow__way" data-maybe={e.maybe || undefined}><path d={d} /><path d={head} /></g>)}
          {paths.map(({ e, d, head, on }) => <g key={`${e.a}${e.b}on`} className="flow__way flow__way--on" data-on={on || undefined}><path d={d} pathLength={1} /><path d={head} /></g>)}
        </svg>
      )}
      {nodes.map((n) => {
        const Tag = pick ? 'button' : 'div'
        return (
          <Tag key={n.id} {...(pick ? { type: 'button' as const, onClick: () => pick(n.id), 'aria-pressed': hot === n.id } : {})} className="node" data-hue={n.hue} data-ask={n.ask || undefined} data-end={n.end || undefined} data-lit={lit.has(n.id) || undefined} data-hot={hot === n.id || undefined}
            style={tall ? undefined : { left: `${(n.x - (n.w ?? 190) / 2) / 10}rem`, top: `${(n.y - (n.h ?? 96) / 2) / 10}rem`, width: `${(n.w ?? 190) / 10}rem`, height: `${(n.h ?? 96) / 10}rem` }}>
            <b>{n.t}</b>{n.d && <span>{n.d}</span>}
          </Tag>
        )
      })}
      {!tall && edges.filter((e) => e.say && e.at).map((e) => <em key={`${e.a}${e.b}say`} style={{ left: `${e.at![0] / 10}rem`, top: `${e.at![1] / 10}rem` }}>{e.say}</em>)}
    </div>
  )
}

/** Choices under or beside a picture; the one on screen is lit. */
export function Pick({ items, at, go, label, col }: { items: { t: ReactNode; d?: ReactNode }[]; at: number; go: (i: number) => void; label: string; col?: boolean }) {
  return <div className="pick" data-col={col || undefined} role="group" aria-label={label}>{items.map((q, i) => <button key={i} type="button" aria-pressed={at === i} onClick={() => go(i)}><b>{q.t}</b>{q.d && <span>{q.d}</span>}</button>)}</div>
}
