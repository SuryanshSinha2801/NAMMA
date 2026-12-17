import type { At } from './Deck'
import { Room } from './Room'
import { asset } from '../asset'
import { useTall } from './use'

export const LIVE = import.meta.env.VITE_TOUR_URL || 'https://anasrazy-namma.static.hf.space/index.html#/explore'

/* ---- the first slide: the room, the name and the team. The doors say who we are, not who says what ---- */
const TEAM = [['Anas', 'Razy'], ['Farazuddin', 'Khan'], ['Raj Kamal', 'Bhakat'], ['Suryansh', 'Sinha']]
const HUES = ['green', 'blue', 'orange', 'yellow']
export function Cover({ on }: At) {
  const tall = useTall(), at = { fit: tall ? 0.9 : 0.56, y: tall ? -0.02 : 0.2, x: tall ? 0 : 0.44 }
  return (
    <div className="cover">
      <p className="cover__word" aria-hidden="true">{'NAMMA'.split('').map((c, i) => <span key={i} style={{ '--i': i } as React.CSSProperties}>{c}</span>)}</p>
      <Room on={on} start={{ az: -150, el: 30, film: 0, solid: 0, walk: 0, ...at }} shot={{ az: -62, el: 33, spin: 3.5, film: 1.06, solid: 1, walk: 1, walkAlpha: 0, phone: true, ms: 5200, ...at }} />
      <div className="cover__text">
        <h1>One phone video becomes a place you can walk, search and&nbsp;ask.</h1>
        <h2 className="cover__team">Team Tron</h2>
        <ul className="doors" data-open={on || undefined}>
          {TEAM.map(([a, b], i) => (
            <li key={a} data-hue={HUES[i]} style={{ '--i': i } as React.CSSProperties}>
              <div className="doors__way" aria-hidden="true"><div className="doors__leaf"><i /><i /></div></div>
              <span>{a}<br />{b}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

/* ---- the last slide: the room's real door opens ---- */
const QR = (import.meta.env.VITE_TOUR_QR || '').split('.').filter(Boolean)          // the rows of the code, as hex: scripts/qr.py writes it
export function Close({ on }: At) {
  const pic = asset('img/door.webp'), n = QR.length
  const cells = QR.map((row, y) => BigInt(`0x${row}`).toString(2).padStart(n, '0').split('').map((v, x) => (v === '1' ? `M${x} ${y}h1v1h-1Z` : '')).join('')).join('')
  return (
    <div className="close" data-in={on || undefined}>
      <div className="door" aria-hidden="true">
        <img src={pic} alt="" /><div className="door__way" />
        <div className="door__leaf door__leaf--l"><img src={pic} alt="" /></div><div className="door__leaf door__leaf--r"><img src={pic} alt="" /></div>
      </div>
      <div className="close__text">
        <h2>The door is open.</h2>
        {cells
          ? <a className="qr" href={LIVE} target="_blank" rel="noopener"><svg viewBox={`-2 -2 ${n + 4} ${n + 4}`} role="img" aria-label="Code to scan: opens the room"><path d={cells} /></svg><span>Scan it, and walk the room</span></a>
          : <a className="btn" href={LIVE} target="_blank" rel="noopener">Walk the room</a>}
        <p>Thank you. Team Tron</p>
      </div>
    </div>
  )
}
