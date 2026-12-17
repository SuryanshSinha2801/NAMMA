// Goes through the deck the way the speakers do, one press at a time, and takes a picture of every step at projector, laptop and
// phone size. Prints what no slide may have: text that runs out of its slide or its box, sideways overflow, console errors.
//   node scripts/page_shots.mjs [url] [sizes, e.g. 1440x900,390x844] [first slide] [last slide]
import fs from 'node:fs'
import { launch } from './browser.mjs'
const url = process.argv[2] || 'http://127.0.0.1:8471/', sizes = (process.argv[3] || '1280x720,1440x900,1920x1080,390x844').split(',').map((s) => s.split('x').map(Number)), [from, until] = [process.argv[4], process.argv[5]]
const b = await launch()
for (const [w, h] of sizes) {
  const c = await b.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, hasTouch: w < 800, isMobile: w < 800 }), p = await c.newPage(), bad = [], dir = `shots/${w}`
  fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true })
  p.on('console', (m) => ['error', 'warning'].includes(m.type()) && bad.push(m.text().slice(0, 200))); p.on('pageerror', (e) => bad.push(e.message)); p.on('requestfailed', (r) => bad.push('failed ' + r.url()))
  await p.goto(url + (from ? `#${from}` : ''), { waitUntil: 'load' }); await p.waitForTimeout(from ? 1500 : 5600)
  let last = '', n = 0
  for (; n < 120; n++) {
    const at = await p.evaluate(() => location.hash); if (at === last) break; last = at
    await p.waitForTimeout(/start|cameras|room|limits/.test(at) ? 6400 : 3600)
    await p.screenshot({ path: `${dir}/${String(n).padStart(2, '0')}.jpg`, quality: 80, type: 'jpeg' })
    const out = await p.evaluate(() => {
      const s = document.querySelector('.slide[data-pos=now]'), box = s.getBoundingClientRect(), tall = matchMedia('(max-aspect-ratio: 1/1)').matches, l = []
      if (document.documentElement.scrollWidth > innerWidth) l.push('page wider than the window')
      for (const e of s.querySelectorAll('h1,h2,p,b,span,button,dd,li,em,label,figcaption')) {
        if (e.closest('.doors__leaf,.tw,.room,[aria-hidden=true],.hide,.pipe__pic > :not([data-show])') || !e.textContent.trim() || getComputedStyle(e).opacity === '0') continue
        const r = e.getBoundingClientRect(); if (!r.width) continue
        if (r.left < box.left - 1 || r.right > box.right + 1 || (!tall && (r.top < box.top - 1 || r.bottom > box.bottom + 1))) l.push(`out of the slide: ${e.textContent.trim().slice(0, 40)}`)
        if (e.scrollWidth > e.clientWidth + 2 && e.clientWidth && getComputedStyle(e).display !== 'inline') l.push(`too wide for its box: ${e.textContent.trim().slice(0, 40)}`)
        if (e.matches('.node, .pick button, .ask__did, .hard li, .hard li p') && e.scrollHeight > e.clientHeight + 2) l.push(`too tall for its box: ${e.textContent.trim().slice(0, 40)}`)
      }
      return [...new Set(l)]
    })
    if (out.length) console.log(w, at, JSON.stringify(out))
    if (until && at.slice(1).split('/')[0] === until) { const before = at; await p.keyboard.press('PageDown'); if (!(await p.evaluate(() => location.hash)).startsWith(`#${until}`)) { n++; break } last = before; continue }
    await p.keyboard.press('PageDown'); await p.waitForTimeout(100)
  }
  console.log(`${w}x${h}`, n, 'steps, errors', JSON.stringify([...new Set(bad)]))
  await c.close()
}
await b.close()
