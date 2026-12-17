import { useLayoutEffect, useRef, useState } from 'react'
import { ArrowUp, Box, Maximize2, MessageSquareText, Search } from 'lucide-react'
import { Button, Field, Phone, Popover, Row, Stage, Toast, Window, clock, type Act, type Layout } from '../../kit'
import room from '../data/room.json'
import { FRAMES, LENGTH, PIC, ROUTE, band, camAt, project } from './view'
import { asset } from '../asset'
import './tour.css'

// The tour page as it is live (interface v2), reduced to one story: type "door", get a route on the real floor, be walked
// there. The 3D view is the real one: 72 pictures captured from the live tour along the route its own planner gave.

type S = { focus: boolean; query: string; hits: boolean; route: boolean; drawn: number; frame: number; gliding: boolean; arrived: boolean }
const initial: S = { focus: false, query: '', hits: false, route: false, drawn: 0, frame: 0, gliding: false, arrived: false }
const poster: S = { ...initial, query: 'door', route: true, drawn: 1 }

const REST = { wide: { x: 812, y: 500 }, compact: { x: 278, y: 396 } }
// pic: the height the picture fills, so the floor is in view and only its last strip runs off the stage
const VIEW = { wide: { w: 928, h: 660, pic: 580 }, compact: { w: 402, h: 820, pic: 566 } }
const LAST = FRAMES - 3

async function tween(a: Act<S>, ms: number, step: (t: number) => void) {
  const t0 = clock.now()
  for (;;) {
    const t = Math.min(1, (clock.now() - t0) / ms)
    step(t)
    if (t === 1) return
    await a.wait(16)
  }
}
const soft = (t: number) => 1 - (1 - t) ** 3
const inOut = (t: number) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2)

async function script(a: Act<S>) {
  await a.wait(800)
  a.mark('search')
  await a.click({ at: 'search', x: 0.62, y: 0.6 })
  await a.set({ focus: true })
  await a.wait(250)
  await a.type('query', 'door', { interval: 95 })
  await a.set({ hits: true })
  await a.wait(450)

  a.mark('route')
  await a.click({ at: 'hit', x: 0.82, y: 0.6 })
  await a.set({ hits: false, focus: false })
  await a.wait(220)
  await a.set({ route: true })
  const drawing = tween(a, 1000, (t) => a.put({ drawn: soft(t) }))
  drawing.catch(() => {}) // stopped with the stage while the cursor is still moving: the await below reports it
  await a.wait(350)
  await a.move({ at: 'go', x: 0.86, y: 0.75 })
  await drawing
  await a.wait(350)

  a.mark('walk')
  await a.click()
  await a.set({ gliding: true })
  const walking = tween(a, 3400, (t) => a.put({ frame: t * LAST }))
  walking.catch(() => {}) // stopped with the stage while the cursor is still moving: the await below reports it
  await a.wait(300)
  await a.move('rest')
  await walking
  a.mark('arrived')
  await a.set({ route: false })
  await a.wait(260)
  await a.set({ gliding: false, arrived: true })
  await a.wait(2000)

  // Back to where it began the way a visitor does it: a spot on the floor plan
  a.mark('back')
  await a.click('spot')
  await a.set({ arrived: false, query: '', drawn: 0 })
  await tween(a, 1300, (t) => a.put({ frame: (1 - inOut(t)) * LAST }))
  await a.move('rest')
  await a.wait(250)
}

const phone = () => window.matchMedia('(max-width: 719px)').matches

export function Tour() {
  // On the phone design a finger, not a mouse
  const [touch, setTouch] = useState(phone)
  useLayoutEffect(() => {
    const on = () => setTouch(phone())
    window.addEventListener('resize', on)
    return () => window.removeEventListener('resize', on)
  }, [])
  return (
    <Stage width={1120} height={660} compact={{ below: 720, width: 358, height: 470 }} initial={initial} poster={poster} script={script} cursor={{ at: REST, style: touch ? 'touch' : 'real' }} accent="#e8a96b" className="tw">
      {(s, _rect, layout) => (
        <>
          {layout === 'wide' ? (
            <Window url="anasrazy1-namma-tour.static.hf.space" urlShape="pill" className="tw-window">
              <View s={s} layout={layout} />
            </Window>
          ) : (
            <Phone width={318} className="tw-phone">
              <View s={s} layout={layout} />
            </Phone>
          )}
          <span data-target="rest" style={{ position: 'absolute', left: REST[layout].x, top: REST[layout].y }} />
        </>
      )}
    </Stage>
  )
}

const PLACES: { name: string; at: [number, number, number]; wide?: boolean }[] = [
  { name: 'Door', at: [-3.36, 1.22, -0.36] },
  { name: 'Electrical panel 2', at: [-1.09, 1.0, 0.76], wide: true },
  { name: 'Electrical panel 5', at: [-3.02, 0.82, -1.95], wide: true },
]

function View({ s, layout }: { s: S; layout: Layout }) {
  const { w, h, pic } = VIEW[layout]
  const k = Math.max(w / PIC.w, pic / PIC.h), ox = (w - PIC.w * k) * 0.5, oy = 0
  const cam = camAt(s.frame)
  const b = s.drawn > 0 ? band(cam, s.drawn) : null
  const left = Math.max(0, LENGTH - cam.s)
  return (
    <div className="tw-view" style={{ width: w, height: h }}>
      <Walk frame={s.frame} style={{ left: ox, top: oy, width: PIC.w * k, height: PIC.h * k }} />
      <svg className="tw-band" data-show={s.route || undefined} viewBox={`0 0 ${PIC.w} ${PIC.h}`} style={{ left: ox, top: oy, width: PIC.w * k, height: PIC.h * k }} aria-hidden>
        {b && (
          <>
            <polygon points={b.fill} className="tw-band__fill" />
            <polyline points={b.left} className="tw-band__edge" />
            <polyline points={b.right} className="tw-band__edge" />
            {b.arrows.map((p, i) => <polygon key={i} points={p} className="tw-band__arrow" />)}
          </>
        )}
      </svg>

      {PLACES.filter((p) => layout === 'wide' || !p.wide).map((p) => {
        const q = project(cam, p.at), x = q ? ox + q.x * k : -99, y = q ? oy + q.y * k : -99
        const seen = !!q && x > 190 * (layout === 'wide' ? 1 : 0.3) && x < w - 70 && y > 120 && y < pic - 60
        return (
          <div key={p.name} className="tw-pin" data-show={seen || undefined} style={{ transform: `translate(${x}px, ${y}px)` }}>
            <span className="tw-pin__label">{p.name}</span>
            <i />
          </div>
        )
      })}

      <div className="tw-ui">
        <div className="tw-plan tw-mat">
          <div className="tw-plan__head">
            <span className="tw-brand"><Mark /> NAMMA</span>
            <span className="tw-plan__tools"><Box size={14} strokeWidth={1.75} /><Maximize2 size={14} strokeWidth={1.75} /></span>
          </div>
          <MiniPlan cam={cam} drawn={s.route ? s.drawn : 0} />
        </div>

        <div className="tw-find">
          <Field value={s.query} placeholder="Search, or ask anything" focused={s.focus} leading={<Search size={15} strokeWidth={1.9} />} box={{ 'data-target': 'search' }} />
          <Popover show={s.hits} origin="top" className="tw-hits">
            <Row data-target="hit" className="tw-hit" pad={8} lead={<span className="tw-thumb" />} title="Door" subtitle={`${LENGTH.toFixed(1)} m, found by AI`} />
            <Row className="tw-hit" pad={8} lead={<span className="tw-thumb tw-thumb--ask"><MessageSquareText size={15} strokeWidth={1.75} /></span>} title="Ask NAMMA: “door”" subtitle="Answers about anything here" />
          </Popover>
          <div className="tw-route tw-mat" data-show={s.route || undefined}>
            <ArrowUp size={18} strokeWidth={2.4} className="tw-route__arrow" />
            <span className="tw-route__text">
              <b>Door</b>
              <small data-snap>{left.toFixed(1)} m, {Math.max(1, Math.round(left / 1.2))} s</small>
            </span>
            <Button variant="tertiary" className="tw-go" data-target="go" data-on={s.gliding || undefined}>{s.gliding ? 'Stop' : 'Take me there'}</Button>
          </div>
          <Toast show={s.arrived} className="tw-toast">You have reached the door</Toast>
        </div>

        {layout === 'wide' && <div className="tw-ask tw-mat"><MessageSquareText size={15} strokeWidth={1.75} /> Ask NAMMA</div>}
      </div>
    </div>
  )
}

export const Mark = ({ size = 15 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d="M4 19V5l8 9V5m0 14 8-9v9" /></svg>
)

// The captured pictures, drawn to a canvas so a change of picture never flashes. One that has not arrived yet: the nearest that has.
function Walk({ frame, style }: { frame: number; style: React.CSSProperties }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const pics = useRef<HTMLImageElement[]>([])
  const [, arrived] = useState(0)
  useLayoutEffect(() => {
    let live = true, eye: IntersectionObserver | undefined
    const load = (i: number) => new Promise<void>((done) => {
      const im = new Image()
      im.onload = () => { pics.current[i] = im; if (live && i === 0) arrived((n) => n + 1); done() }
      im.onerror = () => done()
      im.src = asset(`walk/${String(i).padStart(2, '0')}.webp`)
    })
    // the first picture at once, the other 1.4 MB when the visitor gets near
    const near = new Promise<void>((go) => {
      eye = new IntersectionObserver(([e]) => { if (e.isIntersecting) go() }, { rootMargin: '1200px 0px' })
      if (ref.current) eye.observe(ref.current)
    })
    load(0).then(() => near).then(async () => { for (let i = 1; live && i <= LAST; i += 6) await Promise.all([0, 1, 2, 3, 4, 5].map((k) => (i + k <= LAST ? load(i + k) : null))) })
    return () => { live = false; eye?.disconnect() }
  }, [])
  useLayoutEffect(() => {
    const c = ref.current, at = Math.round(frame)
    let im = pics.current[at]
    for (let d = 1; !im && d < FRAMES; d++) im = pics.current[at - d] ?? pics.current[at + d]
    if (c && im) c.getContext('2d')!.drawImage(im, 0, 0, c.width, c.height)
  })
  return <canvas ref={ref} width={1152} height={720} className="tw-walk" style={style} role="img" aria-label="Inside the scanned switch room" />
}

function MiniPlan({ cam, drawn }: { cam: ReturnType<typeof camAt>; drawn: number }) {
  const f = room.floor, P = (x: number, z: number): [number, number] => [(x - f.x0) * f.px, (z - f.z0) * f.px]
  const [mx, my] = P(cam.p[0], cam.p[2]), a = Math.atan2(cam.f[2], cam.f[0]), R = 120
  const pts = [[cam.p[0], cam.p[2]], ...ROUTE.filter(([x]) => x < cam.p[0] - 0.1)].map(([x, z]) => P(x, z).join(',')).join(' ')
  const spot = P(room.spots[0][0], room.spots[0][1])
  return (
    <div className="tw-mini">
      <svg viewBox={`0 0 ${f.w} ${f.h}`} aria-hidden>
        <image href={asset('img/plan.webp')} width={f.w} height={f.h} opacity={0.42} />
        <polygon points={room.outline.map(([x, z]) => P(x, z).join(',')).join(' ')} className="tw-mini__wall" />
        <polyline points={pts} className="tw-mini__route" style={{ opacity: drawn ? 1 : 0 }} />
        {room.spots.map(([x, z], i) => { const [cx, cy] = P(x, z); return <circle key={i} cx={cx} cy={cy} r={21} className="tw-mini__spot" /> })}
        <path d={`M${mx} ${my} L${mx + R * Math.cos(a - 0.5)} ${my + R * Math.sin(a - 0.5)} A${R} ${R} 0 0 1 ${mx + R * Math.cos(a + 0.5)} ${my + R * Math.sin(a + 0.5)} Z`} className="tw-mini__cone" />
        <circle cx={mx} cy={my} r={22} className="tw-mini__me" />
      </svg>
      <span data-target="spot" className="tw-mini__hit" style={{ left: `${(spot[0] / f.w) * 100}%`, top: `${(spot[1] / f.h) * 100}%` }} />
    </div>
  )
}
