import { useEffect, useMemo, useRef, useState } from 'react'
import { blockDisc, decodeNav, makeNav, route, snap, type Nav } from '../../../colab/real_scenes/final/poi_core.js'
import type { At } from './Deck'
import { LIVE } from './Ends'
import { Flow, Pick, type Edge, type Node } from './Flow'
import { asset } from '../asset'
import room from '../data/room.json'
import { Tour } from '../tour/Tour'
import { search } from './grid'
import { useRun } from './use'

const THREE = [
  { t: 'Places (POI)', d: 'Staff tap a thing, or Gemini names it from the video. Two views must agree on the spot.' },
  { t: 'AI assistant', d: 'Ask in 10 languages, typed or spoken. Gemini picks the action, our own code does it.' },
  { t: 'Navigation', d: 'A* plans on the floor squares, 25 cm clear of walls. Something in the way? It plans again.' },
]
/** The three things a visitor does, one press each: the product itself, the assistant, the route planner at work. */
export function Features({ step, go, on }: At) {
  return (
    <div className="body split features">
      <div className="split__text"><h2>Find, ask, walk</h2><Pick col label="Features" at={step} go={go} items={THREE} />
        <a className="btn" href={LIVE} target="_blank" rel="noopener">Open the live tour</a></div>
      <div className="features__stage" data-step={step}>{step === 0 ? on && <Tour /> : step === 1 ? <Assistant on={on} /> : <Routes on={on} />}</div>
    </div>
  )
}

/* ---- the assistant: from a question to something happening ---- */
const ASK_NODES: Node[] = [
  { id: 'q', x: 145, y: 62, w: 290, h: 110, t: 'Your question', d: 'Typed or spoken' }, { id: 'view', x: 145, y: 205, w: 290, h: 110, t: 'What you see', d: 'A picture of your view' }, { id: 'list', x: 145, y: 348, w: 290, h: 110, t: 'The places', d: 'How far, on which side' },
  { id: 'ai', x: 475, y: 205, w: 200, h: 124, t: 'Gemini', d: 'Picks an action' }, { id: 'tool', x: 800, y: 205, w: 270, h: 124, t: 'A tour tool', d: 'Our own code' },
]
const ASK_WAYS: Edge[] = [{ a: 'q', b: 'ai', via: [[330, 62], [330, 205]] }, { a: 'view', b: 'ai' }, { a: 'list', b: 'ai', via: [[330, 348], [330, 205]] }, { a: 'ai', b: 'tool' }]
const ASKED = [
  { t: 'Take me to the rubber mat', tool: 'go_to_place', did: 'It walks you there', note: '4.2 seconds after you asked' },
  { t: 'How wide is the window?', tool: 'open_ruler', did: 'It opens the ruler', note: 'Tap two points, read the size' },
  { t: 'Show me around', tool: 'start_tour', did: 'It starts a guided walk', note: 'Every place in turn, with a voice' },
]
function Assistant({ on }: { on: boolean }) {
  const [at, setAt] = useState(0), n = useRun(`${at}${on}`, 4, 480, on), q = ASKED[at]
  const lit = new Set([...['q', 'view', 'list'].slice(0, n === 0 ? 1 : 3), ...(n > 0 ? ['ai'] : []), ...(n > 1 ? ['tool'] : [])])
  const nodes = ASK_NODES.map((v) => (v.id === 'q' ? { ...v, d: q.t } : v.id === 'tool' ? { ...v, t: <code>{q.tool}</code> } : v))
  return (
    <div className="ask">
      <Pick label="Questions" at={at} go={setAt} items={ASKED.map((v) => ({ t: `“${v.t}”` }))} />
      <Flow w={940} h={410} label="From a question to an action" nodes={nodes} edges={ASK_WAYS} lit={lit} hot={['q', 'ai', 'tool'][n]} />
      <div className="ask__did" data-on={n > 2 || undefined}><b>{q.did}</b><span>{q.note}</span></div>
    </div>
  )
}

/* ---- the route engine at work on the real floor ---- */
type XZ = [number, number]
const F = room.floor, P = (x: number, z: number): XZ => [(x - F.x0) * F.px, (z - F.z0) * F.px], R = 0.4
const GOALS: { t: string; at: XZ; label: [number, number, 'start' | 'middle' | 'end'] }[] = [
  { t: 'Door', at: [-3.29, -0.27], label: [22, 46, 'start'] }, { t: 'Window', at: [2.22, -0.51], label: [-28, 10, 'end'] }, { t: 'Cable tray', at: [1.5, -2.06], label: [0, 48, 'middle'] }, { t: 'Light switch', at: [-3.32, -1.34], label: [28, 10, 'start'] },
]
const cellAt = (n: Nav, i: number) => {
  const [x, y] = P(n.x0 + (i % n.w) * n.cell, n.z0 + ((i / n.w) | 0) * n.cell), s = n.cell * F.px
  return `M${(x + 0.9).toFixed(1)} ${(y + 0.9).toFixed(1)}h${(s - 1.8).toFixed(1)}v${(s - 1.8).toFixed(1)}h${(1.8 - s).toFixed(1)}Z`
}
function Routes({ on }: { on: boolean }) {
  const [base, setBase] = useState<Nav | null>(null), [you, setYou] = useState<XZ>([1.35, -0.95]), [goal, setGoal] = useState(0), [block, setBlock] = useState<XZ>([-0.55, -0.62]), [held, setHeld] = useState<null | 'you' | 'block'>(null)
  const svg = useRef<SVGSVGElement>(null)
  useEffect(() => { decodeNav(room.nav).then(setBase) }, [])
  const out = useMemo(() => {
    if (!base) return null
    const g = Uint8Array.from(base.grid); blockDisc(base, g, block[0], block[1], R)
    const nav = makeNav(room.nav, g, null); nav.floor = base.floor
    const way = route(nav, you, GOALS[goal].at), a = snap(nav, you[0], you[1]), b = snap(nav, GOALS[goal].at[0], GOALS[goal].at[1], 3)
    return { nav, way, seen: a && b ? search(nav, a.iz * nav.w + a.ix, b.iz * nav.w + b.ix).seen : [] }
  }, [base, you, goal, block])
  const wave = useRun(`${goal}${on}`, 24, 60, on), all = out?.seen.length ?? 0, upTo = held ? all : Math.ceil((wave / 24) * all)
  const at = (e: React.PointerEvent): XZ => { const q = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current!.getScreenCTM()!.inverse()); return [Math.max(-3.2, Math.min(2.2, q.x / F.px + F.x0)), Math.max(-2.3, Math.min(0.85, q.y / F.px + F.z0))] }
  const grab = (w: 'you' | 'block') => ({
    tabIndex: 0, role: 'button', 'data-keys': '',
    onPointerDown: (e: React.PointerEvent) => { setHeld(w); (e.currentTarget as Element).setPointerCapture(e.pointerId); e.preventDefault() },
    onPointerMove: (e: React.PointerEvent) => { if (held === w) (w === 'you' ? setYou : setBlock)(at(e)) },
    onPointerUp: () => setHeld(null), onPointerCancel: () => setHeld(null),
    onKeyDown: (e: React.KeyboardEvent) => { const d = ({ ArrowLeft: [-0.1, 0], ArrowRight: [0.1, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] } as Record<string, XZ>)[e.key]; if (d) { e.preventDefault(); (w === 'you' ? setYou : setBlock)((q) => [q[0] + d[0], q[1] + d[1]]) } },
  })
  const free = useMemo(() => (base ? Array.from(base.grid).map((v, i) => (v ? cellAt(base, i) : '')).join('') : ''), [base])
  const ok = out?.way.ok ? out.way : null, line = ok && upTo >= all ? [P(...you), ...ok.points.slice(1).map((q) => P(q[0], q[2]))].map((q) => q.join(' ')).join('L') : ''
  const [yx, yy] = P(...you), [bx, by] = P(...block)
  return (
    <figure className="map">
      <svg ref={svg} viewBox={`20 10 ${F.w - 60} ${F.h - 20}`} data-drag="" role="group" aria-label="The real floor of our room with a walking route">
        <image href={asset('img/plan.webp')} width={F.w} height={F.h} opacity={0.42} />
        <path d={free} className="map__free" />
        {out && <path d={out.seen.slice(0, upTo).map((i) => cellAt(out.nav, i)).join('')} className="map__seen" />}
        <polygon points={room.outline.map(([x, z]) => P(x, z).join(',')).join(' ')} className="path__wall" />
        {line && <path d={`M${line}`} className="map__way" />}
        {GOALS.map((g, i) => { const [x, y] = P(...g.at); return <g key={g.t} className="map__goal" data-on={i === goal || undefined} onClick={() => setGoal(i)}><circle cx={x} cy={y} r={36} fill="transparent" /><circle cx={x} cy={y} r={i === goal ? 15 : 10} /><text x={x + g.label[0]} y={y + g.label[1]} textAnchor={g.label[2]}>{g.t}</text></g> })}
        <g className="map__block" aria-label="Obstacle. Drag it, or use the arrow keys" {...grab('block')}><circle cx={bx} cy={by} r={R * F.px} /></g>
        <g className="map__you" aria-label="You. Drag, or use the arrow keys" {...grab('you')}><circle cx={yx} cy={yy} r={40} fill="transparent" /><circle cx={yx} cy={yy} r={17} /><text x={yx} y={yy - 28} textAnchor="middle">You</text></g>
      </svg>
      <figcaption><span className="count">{ok ? <><b>{ok.length.toFixed(1)} m</b> after {Math.min(upTo, all).toLocaleString('en')} squares</> : <><b>No way</b> and it says so</>}</span><span>Our own room, planned live. Drag the red circle, or click a place.</span></figcaption>
    </figure>
  )
}
