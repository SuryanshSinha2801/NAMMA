import { useEffect, useState, type ReactNode } from 'react'
import type { At, Hue } from './Deck'
import { Pick } from './Flow'
import { useRun } from './use'

/* ---- the performance matrix. Every column is one run (docs/ROUND3_LOG.md in RazyAnas/NAMMA): run 7, 12 Dec; run 8, 12 Dec; hall rebuild, 16 Dec ---- */
const SPACES: { t: string; d: string; hue: Hue }[] = [{ t: 'Our room', d: '69 seconds of video', hue: 'orange' }, { t: 'A house', d: '17 minutes, public test video', hue: 'blue' }, { t: 'A hall', d: '20 minutes of video', hue: 'yellow' }]
const ROWS: [string, string, string, string][] = [
  ['Pictures placed', '416 of 420', '900 of 1,000', '1,499 of 1,500'],
  ['Score on unseen photos', '30.1 dB', '24.6 dB', '29.0 dB'],
  ['Splats', '1.5 million', '1 million', '2.5 million'],
  ['Build time', '1.5 hours', '4.1 hours', '4.8 hours'],
  ['GPU cost', '₹0', '₹0', '₹133'],
  ['Test routes that fail', '0 of 190', 'Not tested', '0 of 2,522'],
]
export function Numbers({ on }: At) {
  return (
    <div className="body numbers" data-in={on || undefined}>
      <h2>Performance matrix</h2>
      <table>
        <thead><tr><td />{SPACES.map((s) => <th key={s.t} scope="col" data-hue={s.hue}><b>{s.t}</b><span>{s.d}</span></th>)}</tr></thead>
        <tbody>{ROWS.map(([t, ...v], i) => <tr key={t} style={{ '--i': i } as React.CSSProperties}><th scope="row">{t}</th>{v.map((q, k) => <td key={k} data-none={q === 'Not tested' || undefined}>{q}</td>)}</tr>)}</tbody>
      </table>
      <p className="note">Score: the model draws photos it never saw, brightness matched. 30 dB is about 3% average error. The hall ran on a rented GPU, the others on free ones.</p>
    </div>
  )
}

/* ---- what went wrong, what we did, what it is now ---- */
const HARD: [string, string, string, string, string][] = [
  ['Cameras got lost', 'Fast turns and blank walls. Only 27% of pictures were placed.', 'A filming SOP, stronger point matching and a gate before training.', '99%', 'placed'],
  ['Slow builds', 'One room took 5.8 hours, so every new idea cost an afternoon.', 'A dense start, one fast colour step and a third of the pictures.', '55 min', 'fast build'],
  ['AI invented a door', 'We let AI fill the gaps. It painted a door that does not exist.', 'We took it out. A low and a high loop fill the gaps with real pictures.', 'Only real', 'surfaces'],
  ['Invisible walls', 'Visitors were stopped 12 to 16 cm before the wall they saw.', 'Walls rebuilt from what you see, and a test that walks every route.', '190 of 190', 'routes open'],
  ['Long first wait', 'On slow 4G the first picture took 26 seconds.', 'The room is streamed: a light version first, then the detail.', '7.2 s', 'same line'],
  ['All talk, no action', 'Asked for a tour, the assistant only described one.', 'We gave it tools to walk, turn, measure and guide.', '4.2 s', 'to walking'],
]
/* ---- the harder ones. Numbers from docs/ROUND3_LOG.md: passes, 17 Dec 09:12; mirrors, 16 Dec 10:40; painted spot re-filmed, run 18 of 15 Dec
   (the hole was cut by us); faint splats, 16 Dec 15:20 against 17 Dec 06:25; floater clean-up, run 17 of 14 Dec ---- */
const HARDER: typeof HARD = [
  ['Doppelgangers', 'Rows of identical seats. Whole stretches of the walk landed in the wrong row.', 'We place the walk in short stretches, then check every pass over the seats against the others.', '98.5%', 'of crossing views agree'],
  ['Mirrors', 'A mirror turns into a second room that is not there, and people walk into it.', 'Staff mark the glass and it turns solid. Redrawing the reflection looked worse, so we leave it as filmed.', 'Solid', 'once marked'],
  ['Holes in unfilmed spots', 'What the camera never saw is missing from the model.', 'Paint over the spot in the tour and film one short clip. Only that spot is rebuilt.', '22 to 37 dB', 'on a test hole'],
  ['Big models', 'In a large hall most splats faded away, and the GPU ran out of memory.', 'We watched the training live and ruled out causes one by one. One opacity setting did it. It is off now.', '77 to 1.5%', 'faded splats'],
  ['Floaters', 'Faint specks hang in the air and make the file heavy.', 'A clean-up removes them in steps. A step that hurts the score on unseen photos is undone.', '24%', 'fewer splats, same score'],
]
function Solved({ on, title, rows }: { on: boolean; title: ReactNode; rows: typeof HARD }) {
  return (
    <div className="body hard" data-in={on || undefined}>
      <div className="hard__head"><h2>{title}</h2><span>What we did</span><span>Now</span></div>
      <ol>{rows.map(([t, was, did, n, u], i) => <li key={t} style={{ '--i': i } as React.CSSProperties}><div><b>{t}</b><p>{was}</p></div><p>{did}</p><p><b>{n}</b> {u}</p></li>)}</ol>
    </div>
  )
}
export const Challenges = ({ on }: At) => <Solved on={on} title={<>Challenges we&nbsp;solved</>} rows={HARD} />
export const Harder = ({ on }: At) => <Solved on={on} title={<>The harder&nbsp;ones</>} rows={HARDER} />

/* ---- limits, and from one room to a campus: each tile is its own model ---- */
const LIMITS: [string, string][] = [
  ['Only what was filmed', 'A corner the camera never saw stays empty. We film it, we do not invent it.'],
  ['Mirrors and glass', 'A mirror looks like a second room. Staff mark it by hand to make it solid.'],
  ['Rows that look alike', 'Identical seats can shift the camera path. Passes are now checked against each other.'],
  ['Slow phone lines', 'First picture in 7.2 seconds on slow 4G. Our target is 3 seconds.'],
]
const T = 46, iso = (x: number, y: number, z: number): string => `${((x - y) * T * 0.866).toFixed(1)} ${((x + y) * T * 0.5 - z * T).toFixed(1)}`
function Tile({ x, y, z, hot }: { x: number; y: number; z: number; hot?: boolean }) {
  const w = 0.94, d = 0.94, h = 0.34
  return (
    <g className="tile" data-hot={hot || undefined}>
      <path d={`M${iso(x, y, z + h)}L${iso(x + w, y, z + h)}L${iso(x + w, y + d, z + h)}L${iso(x, y + d, z + h)}Z`} className="tile__top" />
      <path d={`M${iso(x, y + d, z + h)}L${iso(x + w, y + d, z + h)}L${iso(x + w, y + d, z)}L${iso(x, y + d, z)}Z`} className="tile__l" />
      <path d={`M${iso(x + w, y, z + h)}L${iso(x + w, y + d, z + h)}L${iso(x + w, y + d, z)}L${iso(x + w, y, z)}Z`} className="tile__r" />
    </g>
  )
}
const floorOf = (ox: number, oy: number, z: number) => Array.from({ length: 6 }, (_, i) => <Tile key={i} x={ox + (i % 3)} y={oy + ((i / 3) | 0)} z={z} />)
const GROW = [
  { t: 'A room', tag: 'Built', d: '69 seconds of video, built in 1.5 hours on free GPUs.' },
  { t: 'A hall', tag: 'Built', d: 'A 20 minute walk, built in 4.8 hours for ₹133 of GPU time.' },
  { t: 'A building', tag: 'Next', d: 'Every floor is its own model, linked at the stairs. You load only where you stand.' },
  { t: 'A campus', tag: 'Next', d: 'Different people film the wings. Each is built on its own GPU, side by side.' },
]
const AROUND = [[-9, -5, 3], [-1, -9, 2], [7, -5, 3], [-8, 5, 2], [6, 5, 3]]
/** The picture grows by itself to the campus; a click holds one size. */
export function Limits({ on }: At) {
  const run = useRun(`grow${on}`, 3, 1900, on), [mine, setMine] = useState<number | null>(null), at = mine ?? run
  useEffect(() => { if (!on) setMine(null) }, [on])
  const block = ([x, y, f]: number[]) => <g key={`${x}${y}`}>{Array.from({ length: f }, (_, k) => <g key={k}>{floorOf(x, y, k * 1.15)}</g>)}</g>
  return (
    <div className="limits">
      <div className="limits__now"><h2>Limits today</h2><ul>{LIMITS.map(([a, b]) => <li key={a}><b>{a}</b><span>{b}</span></li>)}</ul></div>
      <div className="limits__next"><h2>How it scales</h2>
        <svg className="grow" viewBox="-560 -300 1120 600" data-step={at} role="img" aria-label={`${GROW[at].t}. ${GROW[at].d}`}>
          <g className="grow__world">
            <g className="grow__campus"><path d={AROUND.map(([x, y]) => `M${iso(1.5, 1, 0)}L${iso(x + 1.5, y + 1, 0)}`).join('')} className="grow__link" />{AROUND.slice(0, 3).map(block)}</g>
            <g className="grow__floor">{floorOf(0, 0, 0).filter((_, i) => i !== 4)}</g>
            <Tile x={1} y={1} z={0} hot />
            <g className="grow__up">{[1, 2, 3].map((f) => <g key={f} style={{ '--f': f } as React.CSSProperties}><path d={`M${iso(0.2, 2.1, f * 1.15 - 0.75)}L${iso(0.2, 2.1, f * 1.15 + 0.1)}`} className="grow__stairs" />{floorOf(0, 0, f * 1.15)}</g>)}</g>
            <g className="grow__campus">{AROUND.slice(3).map(block)}</g>
          </g>
        </svg>
        <Pick label="Sizes" at={at} go={setMine} items={GROW.map((g) => ({ t: <>{g.t} <em>{g.tag}</em></>, d: g.d }))} />
      </div>
    </div>
  )
}
