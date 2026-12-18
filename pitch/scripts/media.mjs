// The room, the pictures of the walk and the stills are the website's (site/media): copied here before every run and build, so
// there is one copy in git. Only img/door.webp and img/tray.webp belong to the pitch page itself.
import fs from 'node:fs'
const from = new URL('../../site/media/', import.meta.url), to = new URL('../public/', import.meta.url)
for (const f of ['room.json', 'room.bin', 'room-lite.bin', 'room.webp']) fs.copyFileSync(new URL(f, from), new URL(f, to))
for (const d of ['walk/', 'img/']) fs.cpSync(new URL(d, from), new URL(d, to), { recursive: true })
console.log('media copied from site/media')
