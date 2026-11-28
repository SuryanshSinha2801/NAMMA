// agent_worker (Cloudflare relay) in Node: only tour pages, the key is sent to Gemini and never back, the daily cap is a hard stop
// for everyone together, the per-visitor minute limit, and a retired model falls through. Gemini is a recorder (no network).
// node --test tests/browser/agent_worker.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import worker, { Limiter, GeminiCaller, scrub, _reset } from '../../agent_worker/src/index.js';

const TOUR = 'https://jarvis2801-namma-tour.static.hf.space';
function env(over = {}) {
  const mem = new Map(), obj = new Limiter({ storage: { get: async (k) => mem.get(k), put: async (k, v) => { mem.set(k, v); } } });
  return { GEMINI_API_KEY: 'gk-secret-123', PER_DAY: '3', PER_MINUTE: '2', GEMINI_MODEL: 'old-model,new-model',
    LIMITER: { idFromName: () => 'g', get: () => ({ fetch: (u, init) => obj.fetch(new Request(u, init)) }) }, ...over };
}
const calls = [];
const LISTED = ['gemini-2.5-flash', 'gemini-3.8-flash', 'gemini-3.8-flash-lite', 'gemini-3.9-flash-preview', 'gemini-4.0-pro', 'gemini-embedding-001'];
globalThis.fetch = async (url, init) => {
  calls.push({ url: String(url), init });
  if (/\/v1beta\/models\?/.test(String(url))) return new Response(JSON.stringify({ models: LISTED.map((n) => ({ name: 'models/' + n,
    supportedGenerationMethods: n.includes('embedding') ? ['embedContent'] : ['generateContent'] })) }), { status: 200 });
  if (/old-model|gone-/.test(String(url))) return new Response('{"error":{"message":"model gone"}}', { status: 404 });
  if (/busy-/.test(String(url))) return new Response('{"error":{"code":503,"message":"This model is currently experiencing high demand.","status":"UNAVAILABLE"}}', { status: 503 });
  return new Response(JSON.stringify({ candidates: [{ content: { role: 'model', parts: [{ text: 'OK' }] } }] }), { status: 200 });
};
const chat = (e, { origin = TOUR, ip = '1.1.1.1', body } = {}) => worker.fetch(new Request('https://relay/chat', { method: 'POST',
  headers: { 'content-type': 'application/json', ...(origin ? { origin } : {}), 'cf-connecting-ip': ip },
  body: JSON.stringify(body || { contents: [{ role: 'user', parts: [{ text: 'hi' }] }], tools: [], systemInstruction: { parts: [{ text: 's' }] }, model: 'expensive-model' }) }), e);

test('only tour pages; the key goes to Gemini in a header and never comes back', async () => {
  const e = env(); calls.length = 0;
  assert.equal((await chat(e, { origin: null })).status, 403);
  assert.equal((await chat(e, { origin: 'https://evil.example' })).status, 403);
  const r = await chat(e); const text = await r.text();
  assert.equal(r.status, 200); assert.equal(JSON.parse(text).candidates[0].content.parts[0].text, 'OK');
  assert.equal(r.headers.get('access-control-allow-origin'), TOUR);
  assert.match(calls[0].url, /old-model/); assert.match(calls[1].url, /new-model/);                 // 404 -> next model
  assert.equal(calls[1].init.headers['x-goog-api-key'], 'gk-secret-123'); assert.ok(!calls[1].url.includes('gk-secret'));
  const sent = JSON.parse(calls[1].init.body);
  assert.deepEqual(Object.keys(sent).sort(), ['contents', 'generationConfig', 'systemInstruction', 'tools']);   // page cannot pick a model
  assert.ok(!text.includes('gk-secret'));
  const h = await (await worker.fetch(new Request('https://relay/health', { headers: { origin: TOUR } }), e)).text();
  assert.ok(!h.includes('gk-secret')); assert.equal(JSON.parse(h).gemini, true);
});

test('hard daily cap for everyone together, and a per-visitor minute limit', async () => {
  const e = env();
  assert.equal((await chat(e, { ip: 'a' })).status, 200);
  assert.equal((await chat(e, { ip: 'a' })).status, 200);
  assert.equal((await chat(e, { ip: 'a' })).status, 429);                                          // PER_MINUTE = 2 for one visitor
  assert.equal((await chat(e, { ip: 'b' })).status, 200);                                          // 3rd call of the day (PER_DAY = 3)
  const r = await chat(e, { ip: 'c' });
  assert.equal(r.status, 429); assert.match((await r.json()).error, /today/);                      // nobody gets past the cap
  const h = await (await worker.fetch(new Request('https://relay/health', { headers: { origin: TOUR } }), e)).json();
  assert.equal(h.used_today, 3); assert.equal(h.per_day, 3);
});

test('bad requests and quota errors are answered plainly', async () => {
  const e = env({ PER_DAY: '100', PER_MINUTE: '100' });
  assert.equal((await chat(e, { body: { contents: [] } })).status, 400);
  assert.equal((await chat(e, { body: { contents: [{ role: 'user', parts: [{ text: 'x'.repeat(4_100_000) }] }] } })).status, 413);
  const keep = globalThis.fetch; globalThis.fetch = async () => new Response('{"error":{"message":"Resource exhausted"}}', { status: 429 });
  try { const r = await chat(e); assert.equal(r.status, 429); assert.match((await r.json()).error, /quota/i); } finally { globalThis.fetch = keep; }
  assert.equal((await chat(env({ GEMINI_API_KEY: '' }))).status, 503);
  const pre = await worker.fetch(new Request('https://relay/chat', { method: 'OPTIONS', headers: { origin: TOUR } }), e);
  assert.equal(pre.status, 204); assert.equal(pre.headers.get('access-control-allow-origin'), TOUR);
});

test('every configured model retired: the newest plain Flash the key can use is found and kept', async () => {
  _reset(); calls.length = 0;
  const e = env({ GEMINI_MODEL: 'gone-a,gone-b', PER_DAY: '100', PER_MINUTE: '100' });
  const r = await chat(e);
  assert.equal(r.status, 200); assert.equal(r.headers.get('x-namma-model'), 'gemini-3.8-flash');      // not lite / preview / pro
  assert.ok(calls.some((c) => /\/v1beta\/models\?/.test(c.url)));
  calls.length = 0; await chat(e);
  assert.match(calls[0].url, /gemini-3\.8-flash:generateContent/);                                     // straight to it next time
  const h = await (await worker.fetch(new Request('https://relay/health', { headers: { origin: TOUR } }), e)).json();
  assert.equal(h.using, 'gemini-3.8-flash'); _reset();
});

test('a busy model (503) is tried once more, then another Flash answers; all busy: a plain "try again"', async () => {
  _reset(); calls.length = 0;
  const e = env({ GEMINI_MODEL: 'busy-a', PER_DAY: '100', PER_MINUTE: '100', RETRY_MS: '1' });
  const r = await chat(e);
  assert.equal(r.status, 200); assert.equal(r.headers.get('x-namma-model'), 'gemini-3.8-flash');
  assert.equal(calls.filter((c) => /busy-a:generate/.test(c.url)).length, 2);                         // retried once
  _reset();
  const keep = globalThis.fetch;
  globalThis.fetch = async (url) => (/\/models\?/.test(String(url)) ? keep(url) : new Response('{"error":{"status":"UNAVAILABLE","message":"high demand"}}', { status: 503 }));
  try { const b = await chat(e); assert.equal(b.status, 503); assert.match((await b.json()).error, /busy/); } finally { globalThis.fetch = keep; _reset(); }
  const bad = await chat(env({ GEMINI_MODEL: 'x', PER_DAY: '100', PER_MINUTE: '100' }), { body: { contents: [{ role: 'user', parts: [{ text: 'hi' }] }] } });
  assert.equal(bad.status, 200);
});

test('with CALLER bound, every call to Google goes out from the pinned region, and the key is only added there', async () => {
  _reset(); calls.length = 0;
  const seen = [], hints = [], e = env({ PER_DAY: '100', PER_MINUTE: '100', LOCATION_HINT: 'wnam' });
  const caller = new GeminiCaller({}, e);
  e.CALLER = { idFromName: (n) => n, get: (id, opts) => { hints.push([id, opts && opts.locationHint]);
    return { fetch: async (u, init) => { seen.push(init.body); return caller.fetch(new Request(u, init)); } }; } };
  const r = await chat(e);
  assert.equal(r.status, 200); assert.equal(JSON.parse(await r.text()).candidates[0].content.parts[0].text, 'OK');
  assert.ok(hints.length >= 1 && hints.every(([id, h]) => h === 'wnam' && id === 'gemini-wnam'));
  assert.ok(seen.every((b) => !b.includes('gk-secret')));                                              // not handed to the stub
  assert.ok(calls.filter((c) => /generateContent/.test(c.url)).every((c) => c.init.headers['x-goog-api-key'] === 'gk-secret-123'));
  _reset();
});

test('provider errors are scrubbed of the key', () => {
  const s = scrub('denied for https://x/y?key=gk-secret-123&alt=json (key gk-secret-123)', 'gk-secret-123');
  assert.ok(!s.includes('gk-secret-123'));
});
