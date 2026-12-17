import { useEffect, useState } from 'react'
import type { At } from './Deck'
import { asset } from '../asset'
import room from '../data/room.json'
import { calm, useFrames } from './use'

// docs/CAPTURE_GUIDE.md, shortened
const STEPS: [string, string][] = [
  ['Walk it once, no filming', 'Lights on, doors open. Choose the order of rooms.'],
  ['Lock the phone', 'Sideways, widest lens, 4K. Lock exposure and focus.'],
  ['One video, no cuts', 'Corridor first, then in and out through every doorway.'],
  ['Three loops in each room', 'Eye level, then tilted down, then tilted up.'],
  ['Walk, do not spin', 'To turn, stop first. Four seconds for a quarter turn.'],
  ['Measure one length', 'A tape across one door gives the model real metres.'],
]
const HARD: [string, string][] = [['Blank wall', 'Put a chair or a plant beside it'], ['Mirror', 'Pass it side-on, never face it'], ['Look-alike corridor', 'Go slowly, keep a sign in view']]
const F = room.floor, P = (x: number, z: number) => [(x - F.x0) * F.px, (z - F.z0) * F.px]
const clockOf = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** The filming procedure, and the phone's real way through our room. It plays by itself; the slider moves the phone by hand. */
export function Sop({ on }: At) {
  const [walk, setWalk] = useState<number[][] | null>(null), [t, setT] = useState(() => (calm() ? 1 : 0)), [mine, setMine] = useState(false)
  useEffect(() => { fetch(asset('room.json')).then((r) => r.json()).then((r) => setWalk(r.walk)).catch(() => {}) }, [])
  useEffect(() => { if (on) { setMine(false); setT(calm() ? 1 : 0) } }, [on])
  useFrames(on && !mine && !!walk && t < 1, (dt) => setT((v) => Math.min(1, v + dt / 15)))
  const at = walk ? t * (walk.length - 1) : 0, i = walk ? Math.min(walk.length - 2, Math.floor(at)) : 0, now = walk?.[i].map((v, k) => v + (walk[i + 1][k] - v) * (at - i))
  const pts = walk && now ? [...walk.slice(0, i + 1), now].map((w) => P(w[0], w[2]).join(',')).join(' ') : ''
  const [x, y] = now ? P(now[0], now[2]) : [0, 0], turn = now ? (Math.atan2(now[5], now[3]) * 180) / Math.PI : 0
  return (
    <div className="body split sop">
      <div className="split__text"><h2>How we film: the&nbsp;SOP</h2>
        <ol className="steps">{STEPS.map(([a, b], k) => <li key={a}><i>{k + 1}</i><div><b>{a}</b><span>{b}</span></div></li>)}</ol></div>
      <div className="sop__side">
        <figure className="path">
          <svg viewBox={`30 14 ${F.w - 76} ${F.h - 28}`} role="img" aria-label="The phone's path through the room, seen from above">
            <image href={asset('img/plan.webp')} width={F.w} height={F.h} opacity={0.55} />
            <polygon points={room.outline.map(([a, b]) => P(a, b).join(',')).join(' ')} className="path__wall" />
            {now && <><polyline points={pts} className="path__line" /><g transform={`translate(${x} ${y}) rotate(${turn})`}><path d="M0 0 L150 -86 A 172 172 0 0 1 150 86 Z" className="path__see" /><rect x={-9} y={-20} width={18} height={40} rx={5} className="path__phone" /></g></>}
          </svg>
          <figcaption><b>{clockOf(t * 69)}</b><label className="range"><span className="hide">Time in the video</span><input type="range" min={0} max={1} step={0.002} value={t} style={{ '--p': t } as React.CSSProperties} onChange={(e) => { setMine(true); setT(+e.target.value) }} /></label><span>Our real path, 69 seconds</span></figcaption>
        </figure>
        <div className="spots"><h3>Difficult spots</h3><dl>{HARD.map(([a, b]) => <div key={a}><dt>{a}</dt><dd>{b}</dd></div>)}</dl></div>
      </div>
    </div>
  )
}
