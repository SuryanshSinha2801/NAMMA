import { useCallback, useEffect, useRef, useState, type ComponentType } from 'react'
import { ChevronLeft, ChevronRight, LayoutGrid, Maximize } from 'lucide-react'

/** What a slide gets: the step it stands at (0 to last), a way to jump to another step, and whether it is the slide on screen. */
export type At = { step: number; go: (step: number) => void; on: boolean }
/** The four lamp colours of the room's panels: one for each kind of work. */
export type Hue = 'orange' | 'blue' | 'yellow' | 'green'
export type SlideDef = { id: string; name: string; last?: number; hue?: Hue; tone?: 'ground' | 'ink' | 'bare'; el: ComponentType<At> }

/** A deck: one slide fills the window. Right, Page Down, Space or a clicker does the next step of a slide, then the next slide.
 *  The address keeps the place (#slide/step). O shows all slides, F fills the screen. */
export function Deck({ slides }: { slides: SlideDef[] }) {
  const read = (): [number, number] => {
    const [id, s] = location.hash.slice(1).split('/'), i = slides.findIndex((q) => q.id === id)
    return i < 0 ? [0, 0] : [i, Math.max(0, Math.min(slides[i].last ?? 0, Number(s) || 0))]
  }
  const [[i, s], setAt] = useState(read), [all, setAll] = useState(false), box = useRef<HTMLDivElement>(null)
  const to = useCallback((n: number, step = 0) => { setAll(false); setAt([Math.max(0, Math.min(slides.length - 1, n)), step]) }, [slides])
  const next = useCallback(() => setAt(([a, b]) => (b < (slides[a].last ?? 0) ? [a, b + 1] : a < slides.length - 1 ? [a + 1, 0] : [a, b])), [slides])
  const back = useCallback(() => setAt(([a, b]) => (b > 0 ? [a, b - 1] : a > 0 ? [a - 1, slides[a - 1].last ?? 0] : [a, b])), [slides])

  useEffect(() => { history.replaceState(null, '', `#${slides[i].id}${s ? `/${s}` : ''}`); document.title = `${slides[i].name}, NAMMA` }, [i, s, slides])
  useEffect(() => { const f = () => setAt(read()); window.addEventListener('hashchange', f); return () => window.removeEventListener('hashchange', f) })
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const t = e.target as Element, mine = t.closest?.('input, [data-keys]'), button = t.closest?.('button, a')
      if (e.key === 'PageDown' || (e.key === 'ArrowRight' && !mine) || (e.key === ' ' && !button && !mine)) next()
      else if (e.key === 'PageUp' || (e.key === 'ArrowLeft' && !mine)) back()
      else if (e.key === 'Home' && !mine) to(0)
      else if (e.key === 'End' && !mine) to(slides.length - 1)
      else if (e.key === 'o' || e.key === 'O') setAll((v) => !v)
      else if (e.key === 'Escape') setAll(false)
      else if (e.key === 'f' || e.key === 'F') fill()
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [next, back, to, slides])

  // a wheel turn or a sideways swipe is one step; a slide that is taller than a phone scrolls first
  useEffect(() => {
    const el = box.current!; let lock = 0, from: [number, number] | null = null
    const wheel = (e: WheelEvent) => {
      if (all || Math.abs(e.deltaY) < 12 || (e.target as Element).closest('[data-wheel]')) return
      const sc = (e.target as Element).closest('.slide__in')
      if (sc && sc.scrollHeight > sc.clientHeight + 4 && (e.deltaY > 0 ? sc.scrollTop + sc.clientHeight < sc.scrollHeight - 4 : sc.scrollTop > 4)) { lock = e.timeStamp + 350; return }
      if (e.timeStamp < lock) { lock = Math.max(lock, e.timeStamp + 120); return }
      lock = e.timeStamp + 900; if (e.deltaY > 0) next(); else back()
    }
    const down = (e: TouchEvent) => { from = (e.target as Element).closest('input, [data-drag]') ? null : [e.touches[0].clientX, e.touches[0].clientY] }
    const up = (e: TouchEvent) => { if (!from) return; const dx = e.changedTouches[0].clientX - from[0], dy = e.changedTouches[0].clientY - from[1]; from = null; if (Math.abs(dx) > 50 && Math.abs(dx) > 1.6 * Math.abs(dy)) (dx < 0 ? next : back)() }
    // after a press with the mouse the keys belong to the deck again, not to the slider or the button that was pressed
    const free = () => setTimeout(() => (document.activeElement as HTMLElement | null)?.blur?.(), 0)
    el.addEventListener('pointerup', free); el.addEventListener('wheel', wheel, { passive: true }); el.addEventListener('touchstart', down, { passive: true }); el.addEventListener('touchend', up, { passive: true })
    return () => { el.removeEventListener('pointerup', free); el.removeEventListener('wheel', wheel); el.removeEventListener('touchstart', down); el.removeEventListener('touchend', up) }
  }, [next, back, all])

  const fill = () => { if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen?.().catch(() => {}) }
  return (
    <div className="deck" ref={box}>
      <main className="slides">
        {slides.map((q, n) => {
          if (Math.abs(n - i) > 1) return null
          const El = q.el
          return (
            <section key={q.id} className="slide" data-id={q.id} data-tone={q.tone ?? 'ground'} data-hue={q.hue} data-pos={n < i ? 'past' : n > i ? 'next' : 'now'} {...(n !== i || all ? { inert: '' } : {})} aria-label={q.name} style={{ zIndex: n }}>
              <div className="slide__in"><El step={n === i ? s : n < i ? q.last ?? 0 : 0} go={(k) => setAt([n, k])} on={n === i} /></div>
            </section>
          )
        })}
      </main>
      <nav className="keys" aria-label="Slides">
        <button type="button" onClick={() => setAll(!all)} aria-label="All slides" title="All slides (O)" aria-pressed={all}><LayoutGrid /></button>
        <button type="button" className="keys__fill" onClick={fill} aria-label="Full screen" title="Full screen (F)"><Maximize /></button>
        <button type="button" onClick={back} aria-label="Back" disabled={i === 0 && s === 0}><ChevronLeft /></button>
        <button type="button" onClick={next} aria-label="Next" disabled={i === slides.length - 1 && s === (slides[i].last ?? 0)}><ChevronRight /></button>
      </nav>
      {all && (
        <div className="all" data-wheel="">
          <ol>{slides.map((q, n) => <li key={q.id} data-hue={q.hue}><button type="button" onClick={() => to(n)} aria-current={n === i ? 'true' : undefined}><i>{n + 1}</i><b>{q.name}</b></button></li>)}</ol>
        </div>
      )}
    </div>
  )
}
