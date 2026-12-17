// Packs dist/ into dist-one/index.html: styles, script and every picture inside one HTML file, to host or send anywhere.
import fs from 'node:fs'
import path from 'node:path'
const D = 'dist', files = {}
for (const dir of ['walk', 'img']) for (const f of fs.readdirSync(path.join(D, dir))) files[`${dir}/${f}`] = `data:image/webp;base64,${fs.readFileSync(path.join(D, dir, f)).toString('base64')}`
for (const [f, type] of [['room.json', 'application/json'], ['room.bin', 'application/octet-stream'], ['room-lite.bin', 'application/octet-stream'], ['room.webp', 'image/webp']]) files[f] = `data:${type};base64,${fs.readFileSync(path.join(D, f)).toString('base64')}`
let html = fs.readFileSync(`${D}/index.html`, 'utf8')
const css = html.match(/<link rel="stylesheet"[^>]*href="\.\/(assets\/[^"]+\.css)"[^>]*>/), js = html.match(/<script type="module"[^>]*src="\.\/(assets\/[^"]+\.js)"[^>]*><\/script>/)
const style = fs.readFileSync(`${D}/${css[1]}`, 'utf8').replace(/url\(\.\.\/(img\/[^)]+)\)/g, (_, f) => `url(${files[f]})`)
const code = fs.readFileSync(`${D}/${js[1]}`, 'utf8').replace(/<\/script/g, '<\\/script')
html = html.replace(css[0], () => `<style>${style}</style>`).replace(js[0], '')
html = html.replace('</body>', () => `<script>globalThis.__files=${JSON.stringify(files)}</script>\n<script type="module">${code}</script>\n</body>`)
fs.mkdirSync('dist-one', { recursive: true })
fs.writeFileSync('dist-one/index.html', html)
console.log('dist-one/index.html', (html.length / 1048576).toFixed(2), 'MB')
