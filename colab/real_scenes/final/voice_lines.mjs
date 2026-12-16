// The sentences the guided walk can say in a built tour, one JSON array on stdout: node voice_lines.mjs <tour folder>
// The words come from poi_core.js guideSay, the code the page itself runs, and the places are read the way poi_overlay.js reads them
// (pois.json, then pois_ai.json without the ones the admin removed), so a recording made for a sentence is found by that sentence.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'voice-')), tmp = path.join(dir, 'poi_core.mjs');   // a .mjs copy: any Node then reads it as a module
fs.copyFileSync(path.join(path.dirname(fileURLToPath(import.meta.url)), 'poi_core.js'), tmp);
const C = await import(pathToFileURL(tmp).href); fs.rmSync(dir, { recursive: true, force: true });
const read = (f) => { try { return JSON.parse(fs.readFileSync(path.join(process.argv[2], f), 'utf8')); } catch (e) { return null; } };
const j = read('pois.json'), ai = read('pois_ai.json'), removed = (j && j.removed) || [];
const places = C.readPois(j).map((p) => C.makePoi(p, null)), ids = new Set(places.map((p) => p.id));
for (const p of C.readPois(ai)) if (!ids.has(p.id) && !removed.includes(p.id)) places.push(C.makePoi({ id: p.id, name: p.name, pos: p.pos, source: 'ai', category: 'other' }, null));
const lines = new Set(); for (const p of places.filter(C.isStop)) for (const at of ['first', '', 'last']) lines.add(C.guideSay(p, at));
process.stdout.write(JSON.stringify([...lines]));
