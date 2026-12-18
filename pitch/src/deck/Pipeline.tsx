import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { decodeNav, route, type Nav } from '../../../colab/real_scenes/final/poi_core.js'
import type { At } from './Deck'
import { Flow, type Edge, type Node } from './Flow'
import { Room } from './Room'
import { asset } from '../asset'
import room from '../data/room.json'
import match from '../data/match.json'
import { PIC, camAt, project } from '../tour/view'
import { useRun, useTall } from './use'

/** One stage of a pipeline: the boxes done by then, the one being explained, the words beside the picture. */
type Stage = { lit: string[]; hot: string; t: string; d: string; n: string; u: string }

function Pipe({ title, lead, w, h, nodes, edges, stages, step, go, children }: { title: string; lead: string; w: number; h: number; nodes: Node[]; edges: Edge[]; stages: Stage[]; step: number; go: At['go']; children: ReactNode }) {
  const q = stages[step]
  return (
    <div className="body pipe">
      <div className="pipe__head"><h2>{title}</h2><p>{lead}</p></div>
      <Flow w={w} h={h} label={title} nodes={nodes} edges={edges} lit={new Set(q.lit)} hot={q.hot} pick={(id) => { const k = stages.findIndex((s) => s.lit.includes(id)); go(k < 0 ? stages.length - 1 : k) }} />
      <div className="pipe__now">
        <div className="pipe__pic">{children}</div>
        <div className="pipe__text" key={step}><h3>{q.t}</h3><p>{q.d}</p><p className="count"><b>{q.n}</b> {q.u}</p></div>
      </div>
    </div>
  )
}
const boxes = (l: Partial<Node>[]): Node[] => l.map((n, i) => ({ x: 105 + i * 258, y: 58, w: 210, h: 104, ...n }) as Node)
const chain = (ids: string[]): Edge[] => ids.slice(1).map((b, i) => ({ a: ids[i], b }))

/* ---- 1: from a video to camera positions ---- */
const A_NODES = boxes([
  { id: 'film', t: 'Film', d: 'One video', hue: 'orange' }, { id: 'pick', t: 'Pick', d: 'Sharp pictures', hue: 'orange' }, { id: 'match', t: 'Match', d: 'Shared points', hue: 'orange' },
  { id: 'solve', t: 'Solve', d: 'Camera positions', hue: 'blue' }, { id: 'ask', t: '85% placed?', hue: 'blue', ask: true }, { id: 'ready', t: 'Cameras', d: 'Ready to train', end: true },
])
const A_WAYS: Edge[] = [...chain(['film', 'pick', 'match', 'solve', 'ask', 'ready']), { a: 'ask', b: 'pick', out: 'b', in: 'b', via: [[1137, 150], [363, 150]], say: 'No: add pictures, solve again', at: [750, 150], maybe: true }]
const A: Stage[] = [
  { lit: ['film', 'pick'], hot: 'pick', t: 'Keep only sharp pictures', d: 'The sharpest of each moment, and more of them where the phone turns.', n: '420', u: 'pictures from 69 seconds' },
  { lit: ['film', 'pick', 'match'], hot: 'match', t: 'Find the same points', d: 'ALIKED marks points. NetVLAD pairs pictures of the same place. LightGlue joins the points they share.', n: String(match.pairs.length), u: 'points joined in this pair, drawn with SIFT' },
  { lit: ['film', 'pick', 'match', 'solve'], hot: 'solve', t: 'Where was the phone?', d: 'COLMAP places the pictures one by one. Bundle adjustment then moves cameras and points until they agree.', n: '1 pixel', u: 'average miss, best run' },
  { lit: ['film', 'pick', 'match', 'solve', 'ask', 'ready'], hot: 'ask', t: 'Check before training', d: 'Too few pictures placed? It adds more and solves again, before any training starts.', n: '85%', u: 'must be placed to go on' },
]
const PILE: [string, number, number, number][] = [['img/window.webp', -62, -30, -6], ['img/panels.webp', 60, -32, 5], ['img/tray.webp', -58, 32, 5], ['img/room.webp', 62, 30, -5], ['walk/35.webp', 0, 0, -2]]
const W = match.w, H = match.h, GAP = 24
export function ToCameras({ step, go, on }: At) {
  const tall = useTall(), ox = tall ? 0 : W + GAP, oy = tall ? H + GAP : 0, view = { x: tall ? 0 : 0.2, y: 0, fit: tall ? 0.9 : 0.82, solid: 0 }
  return (
    <Pipe title="Pipeline 1: video to cameras" lead="Runs by itself, before any training" w={1500} h={172} nodes={A_NODES} edges={A_WAYS} stages={A} step={step} go={go}>
      <div className="pile" data-show={step === 0 || undefined} aria-hidden="true">{PILE.map(([f, x, y, r], i) => <img key={f} src={asset(f)} alt="" style={{ '--x': `${x}%`, '--y': `${y}%`, '--r': `${r}deg`, '--i': i } as React.CSSProperties} />)}</div>
      <svg className="match" data-show={step === 1 || undefined} viewBox={`0 0 ${tall ? W : 2 * W + GAP} ${tall ? 2 * H + GAP : H}`} role="img" aria-label="Two pictures of the room with the points they share joined by lines">
        <defs><clipPath id="m-a"><rect width={W} height={H} rx={18} /></clipPath></defs>
        <image href={asset('img/room.webp')} width={W} height={H} clipPath="url(#m-a)" /><g transform={`translate(${ox} ${oy})`}><image href={asset('walk/35.webp')} width={W} height={H} clipPath="url(#m-a)" /></g>
        {match.pairs.map(([x, y, u, v], i) => <g key={i} style={{ '--d': `${250 + i * 24}ms` } as React.CSSProperties}><path d={`M${x} ${y}L${u + ox} ${v + oy}`} pathLength={1} /><circle cx={x} cy={y} r={9} /><circle cx={u + ox} cy={v + oy} r={9} /></g>)}
      </svg>
      <div className="pipe__room" data-show={step === 2 || undefined}><Room on={on && step === 2} start={{ ...view, az: -80, el: 32, film: 0, walk: 0 }} shot={step >= 2 ? { ...view, az: -30, el: 34, film: 1.06, walk: 1, spin: 3, ms: 5000 } : { ...view, az: -80, el: 32, film: 0, walk: 0 }} /></div>
      <div className="gate" data-show={step === 3 || undefined}>
        {[['Our first take', '162 of 596 pictures', 27], ['After our SOP', '924 of 934 pictures', 99]].map(([t, d, p]) => <div key={t} style={{ '--w': `${p}%` } as React.CSSProperties} data-bad={+p < 85 || undefined}><span><b>{t}</b> {d}</span><i><b>{p}%</b></i></div>)}
        <p><span>85%: the gate</span></p>
      </div>
    </Pipe>
  )
}

/* ---- 2: from camera positions to a link ---- */
const B_NODES = boxes([
  { id: 'cams', t: 'Cameras', d: 'And pictures', hue: 'blue' }, { id: 'dense', t: 'Dense start', d: 'From depth maps', hue: 'yellow' }, { id: 'train', t: 'Train', d: 'Gaussian splats', hue: 'yellow' },
  { id: 'solid', t: 'Make solid', d: 'Walls and floor', hue: 'yellow' }, { id: 'test', t: 'Test', d: 'Photos and routes', hue: 'green' }, { id: 'link', t: 'One link', d: 'Opens in a browser', end: true },
])
const B: Stage[] = [
  { lit: ['cams', 'dense', 'train'], hot: 'train', t: 'Draw, compare, correct', d: 'A splat is one soft blob of colour. gsplat draws the room, compares it with the photo and corrects every blob, 28,000 times.', n: '1.5 million', u: 'splats' },
  { lit: ['cams', 'dense', 'train', 'solid'], hot: 'solid', t: 'A picture you can stand in', d: 'The same model becomes one solid mesh. Walls stop you, and the floor becomes squares that are free to walk.', n: '10 cm', u: 'floor squares' },
  { lit: ['cams', 'dense', 'train', 'solid', 'test', 'link'], hot: 'test', t: 'Tested before it is shared', d: 'The build walks the routes between places, and draws photos it never saw. Then the room is streamed, light version first.', n: '190 of 190', u: 'routes open' },
]
const PAINT = [['img/blob-30.webp', '30 blobs'], ['img/blob-300.webp', '300 blobs'], ['img/blob-3000.webp', '3,000 blobs'], ['walk/00.webp', '1.5 million, in 3D']]
const F = room.floor, P = (x: number, z: number) => `${((x - F.x0) * F.px).toFixed(1)} ${((z - F.z0) * F.px).toFixed(1)}`
const PLACES = [[-3.29, -0.27], [2.22, -0.51], [1.5, -2.06], [-3.32, -1.34], ...room.spots] as [number, number][]
export function ToLink({ step, go, on }: At) {
  const [nav, setNav] = useState<Nav | null>(null), paint = useRun(`paint${step}${on}`, 3, 1500, on && step === 0), layer = useRun(`layer${step}${on}`, 2, 1500, on && step === 1)
  useEffect(() => { decodeNav(room.nav).then(setNav) }, [])
  const cells = useMemo(() => {
    if (!nav) return []
    const cam = camAt(0), by = new Map<number, string>(), c = nav.cell, e = c * 0.1
    for (let iz = 0; iz < nav.h; iz++) for (let ix = 0; ix < nav.w; ix++) {
      if (!nav.grid[iz * nav.w + ix]) continue
      const x = nav.x0 + ix * c, z = nav.z0 + iz * c, q = [[x + e, z + e], [x + c - e, z + e], [x + c - e, z + c - e], [x + e, z + c - e]].map(([a, b]) => project(cam, [a, 0, b]))
      if (q.some((p) => !p) || q.every((p) => p!.y > PIC.h + 40 || p!.x < -40 || p!.x > PIC.w + 40)) continue
      const k = Math.round(q[0]!.depth * 4); by.set(k, `${by.get(k) || ''}M${q.map((p) => `${p!.x.toFixed(1)} ${p!.y.toFixed(1)}`).join('L')}Z`)
    }
    return [...by].sort((a, b) => a[0] - b[0])
  }, [nav])
  const ways = useMemo(() => (nav ? PLACES.flatMap((a, i) => PLACES.slice(i + 1).map((b) => route(nav, a, b)).filter((r) => r.ok).map((r) => r.points.map((q) => P(q[0], q[2])))) : []), [nav])
  return (
    <Pipe title="Pipeline 2: cameras to a link" lead="92 minutes from video to model, our room" w={1500} h={116} nodes={B_NODES} edges={chain(B_NODES.map((n) => n.id))} stages={B} step={step} go={go}>
      <figure className="paint" data-show={step === 0 || undefined}>{PAINT.map(([f], i) => <img key={f} src={asset(f)} alt="" data-on={i <= paint || undefined} />)}<figcaption>{PAINT[paint][1]}</figcaption></figure>
      <div className="layers" data-show={step === 1 || undefined} data-layer={layer}>
        <img src={asset('walk/00.webp')} alt="" /><img src={asset('img/mesh.webp')} alt="" className="layers__mesh" />
        <svg viewBox={`0 0 ${PIC.w} ${PIC.h}`} preserveAspectRatio="xMidYMid slice" aria-hidden="true">{cells.map(([k, d], i) => <path key={k} d={d} style={{ transitionDelay: `${i * 45}ms` }} />)}</svg>
        <p>{['What you see', 'What stops you', 'Where you walk'][layer]}</p>
      </div>
      <svg className="ways" data-show={step === 2 || undefined} viewBox={`20 10 ${F.w - 60} ${F.h - 20}`} role="img" aria-label="Walking routes between places on the floor of our room">
        <image href={asset('img/plan.webp')} width={F.w} height={F.h} opacity={0.42} /><polygon points={room.outline.map(([x, z]) => P(x, z).replace(' ', ',')).join(' ')} className="path__wall" />
        {ways.map((l, i) => <path key={i} d={`M${l.join('L')}`} pathLength={1} style={{ transitionDelay: `${200 + i * 45}ms` }} />)}
        {[...new Set(ways.flatMap((l) => [l[0], l[l.length - 1]]))].map((q) => <circle key={q} cx={q.split(' ')[0]} cy={q.split(' ')[1]} r={11} />)}
      </svg>
    </Pipe>
  )
}
