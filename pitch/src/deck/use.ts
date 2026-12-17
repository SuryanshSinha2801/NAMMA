import { useEffect, useRef, useState } from 'react'

export const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
/** A phone or tablet held upright: slides become one column (the same rule as in deck.css). */
export const TALL = '(max-aspect-ratio: 1/1)'
export const isTall = () => window.matchMedia(TALL).matches
export function useTall() {
  const [t, set] = useState(isTall)
  useEffect(() => { const m = window.matchMedia(TALL), f = () => set(m.matches); m.addEventListener('change', f); return () => m.removeEventListener('change', f) }, [])
  return t
}

/** Counts 0, 1, 2 ... `last`, `every` ms apart, from the start again whenever `key` changes. At rest, and with less motion: `last`. */
export function useRun(key: unknown, last: number, every: number, on = true) {
  const id = `${key}/${last}/${on}`, rest = !on || calm(), [at, set] = useState({ id: '', n: 0 })
  useEffect(() => {
    if (rest) return
    let k = 0; set({ id, n: 0 })
    const t = setInterval(() => { set({ id, n: ++k }); if (k >= last) clearInterval(t) }, every)
    return () => clearInterval(t)
  }, [id, last, every, rest])
  return rest ? last : at.id === id ? at.n : 0
}

/** Calls `draw` every frame while `on`, with the seconds passed. */
export function useFrames(on: boolean, draw: (dt: number) => void) {
  const f = useRef(draw); f.current = draw
  useEffect(() => {
    if (!on) return
    let raf = 0, last = performance.now()            // can lie after the first frame's own time: never hand on a negative step
    const run = (t: number) => { f.current(Math.max(0, Math.min(0.05, (t - last) / 1000))); last = t; raf = requestAnimationFrame(run) }
    raf = requestAnimationFrame(run)
    return () => cancelAnimationFrame(raf)
  }, [on])
}
