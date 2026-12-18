import { useEffect, useRef, useState } from 'react'
import { openRoom, type Room as Engine } from '../../../site/js/room.js'
import { asset } from '../asset'
import { calm, isTall } from './use'

/** Where the camera stands round the room (degrees, metres), how far the film, the solid room and the route have come (0 to 1). */
export type Shot = { az: number; el: number; r?: number; x?: number; y?: number; fit?: number; film?: number; solid?: number; cut?: number; walk?: number; walkAlpha?: number; route?: number; door?: number; fly?: number; frame?: number; spin?: number; ms?: number; phone?: boolean }
const REST = { r: 6.7, x: 0, y: 0, fit: 0.9, film: 1.06, solid: 1, cut: 1, walk: 0, walkAlpha: 1, route: 0, door: 0, fly: 0, frame: 0, spin: 0 }
type Full = typeof REST & { az: number; el: number }
const MID = [-0.54, 0.85, -0.76], mix = (a: number, b: number, t: number) => a + (b - a) * t, soft = (t: number) => t * t * (3 - 2 * t)
const step = (v: number, a: number, b: number) => soft(Math.max(0, Math.min(1, (v - a) / (b - a))))

/** The real room, drawn by the website's engine (site/js/room.js). A new `shot` is moved to, never cut to. Drag turns it. */
export function Room({ shot, start, on, drag = true }: { shot: Shot; start?: Shot; on: boolean; drag?: boolean }) {
  const gl = useRef<HTMLCanvasElement>(null), top = useRef<HTMLCanvasElement>(null), box = useRef<HTMLDivElement>(null)
  const [room, setRoom] = useState<Engine | null>(null), [still, setStill] = useState(false)
  const s = useRef({ now: null as Full | null, from: null as Full | null, to: null as Full | null, t0: 0, ms: 1400, turn: 0, tip: 0, spun: 0, held: null as null | [number, number], phone: false, draw: () => {} }).current

  useEffect(() => {
    let dead = false; const c = gl.current!
    const lite = isTall() || ((navigator as { deviceMemory?: number }).deviceMemory ?? 8) <= 4
    openRoom({ gl: c, top: top.current!, base: asset, lite, maxDpr: 1.5 }).then((r) => { if (dead) return; if (r) setRoom(r); else setStill(true) }).catch(() => { if (!dead) setStill(true) })
    return () => { dead = true; setTimeout(() => { if (!c.isConnected) c.getContext('webgl2')?.getExtension('WEBGL_lose_context')?.loseContext() }, 60) }
  }, [])

  const want = JSON.stringify(shot)
  useEffect(() => {
    const to = { ...REST, ...shot } as Full
    s.phone = !!shot.phone; s.ms = shot.ms ?? 1400
    if (!s.now || calm()) { s.now = { ...REST, ...(calm() ? shot : start ?? shot) } as Full; s.now.spin = to.spin }
    if (on) { s.from = { ...s.now }; s.from.az += s.turn + s.spun; s.turn = s.spun = 0; s.now.az = s.from.az; s.to = to; s.t0 = 0 }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [want, on])

  useEffect(() => {
    if (!room) return
    s.draw = () => {
      const q = s.now; if (!q) return
      const [w, h] = room.box(), az = ((q.az + s.turn + s.spun) * Math.PI) / 180, el = (Math.max(6, Math.min(87.5, q.el + s.tip)) * Math.PI) / 180
      const orbit = [MID[0] + q.r * Math.cos(el) * Math.cos(az), MID[1] + q.r * Math.sin(el), MID[2] + q.r * Math.cos(el) * Math.sin(az)]
      const cam = room.camAt(q.frame), fit = (q.fit * Math.min(w, h * 1.5)) / room.cover(), f = q.fly
      const look = cam.p.map((p, j) => p + cam.f[j] * 1.2)
      room.draw({
        eye: orbit.map((p, j) => mix(p, cam.p[j], f)), aim: MID.map((p, j) => mix(p, look[j], step(f, 0, 0.75))), zoom: Math.exp(mix(Math.log(fit), 0, f)), shift: [q.x * (1 - f), q.y * (1 - f)],
        cut: q.cut * (1 - step(f, 0.55, 0.95)), film: q.film, solid: q.solid, walk: q.walk, walkAlpha: q.walkAlpha, phone: s.phone && q.walk < 1, route: q.route, from: f > 0 ? (cam.s + 0.5) * f : 0, routeAlpha: 1 - step(q.frame, 60, 68),
        door: q.door * (1 - step(q.frame, 56, 64)), doorY: mix(0.2, 0.95, f), photo: step(f, 0.9, 1), frame: q.frame,
      })
    }
    const size = () => { room.size(); s.draw() }, ro = new ResizeObserver(size)
    ro.observe(box.current!); size()
    return () => ro.disconnect()
  }, [room, s])

  useEffect(() => {
    if (!room || !on) return
    if ((shot.fly ?? 0) > 0 || (shot.route ?? 0) > 0) room.loadWalk(() => s.draw())
    if (calm()) { s.now = { ...REST, ...shot } as Full; s.draw(); return }
    let raf = 0, last = performance.now()
    const run = (now: number) => {
      const d = Math.min(50, now - last); last = now
      let busy = !!s.held || !!s.now?.spin
      if (s.to && s.from && s.now) {
        s.t0 ||= now; const t = Math.min(1, (now - s.t0) / s.ms), e = soft(t)
        for (const k of Object.keys(REST) as (keyof typeof REST)[]) s.now[k] = mix(s.from[k], s.to[k], k === 'film' || k === 'walk' || k === 'frame' ? t : e)
        let turn = (((s.to.az - s.from.az) % 360) + 540) % 360 - 180; if (Math.abs(s.to.az - s.from.az) <= 180) turn = s.to.az - s.from.az
        s.now.az = s.from.az + turn * e; s.now.el = mix(s.from.el, s.to.el, e); s.tip *= 0.94
        if (t >= 1) s.to = null; else busy = true
      }
      if (s.now?.spin && !s.held) s.spun += (d / 1000) * s.now.spin
      if (busy || s.to) s.draw()
      raf = requestAnimationFrame(run)
    }
    s.draw(); raf = requestAnimationFrame(run)
    return () => cancelAnimationFrame(raf)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room, on, want])

  return (
    <div className="room" ref={box} data-drag={drag || undefined}
      onPointerDown={(e) => { if (!drag) return; s.held = [e.clientX, e.clientY]; e.currentTarget.setPointerCapture(e.pointerId) }}
      onPointerMove={(e) => { if (!s.held) return; s.turn -= (e.clientX - s.held[0]) * 0.35; s.tip += (e.clientY - s.held[1]) * 0.25; s.held = [e.clientX, e.clientY]; if (calm()) s.draw() }}
      onPointerUp={() => { s.held = null }} onPointerCancel={() => { s.held = null }}>
      {still ? <img src={asset('room.webp')} alt="" /> : <><canvas ref={gl} aria-hidden="true" /><canvas ref={top} aria-hidden="true" /></>}
    </div>
  )
}
