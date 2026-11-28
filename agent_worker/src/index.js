// NAMMA assistant relay, as a Cloudflare Worker: keeps the Gemini key off the public tour page.
//
// The tour page (colab/real_scenes/final/agent_overlay.js) runs the conversation and its tools; this only forwards
//   POST /chat  {contents, tools, systemInstruction}  -> Gemini generateContent (fixed model list, size-capped)
//   GET  /health                                       -> key set?, today's use and cap (never the key)
// Guards, so a free-tier key can never be run over:
//   - a hard DAILY cap on Gemini calls for everyone together (PER_DAY), kept in a Durable Object so it is exact;
//   - PER_MINUTE calls per visitor;
//   - only tour pages may call it (ALLOWED_ORIGINS; a browser cannot fake its Origin, a script can: the daily cap is the real stop).
// Speech is done in the visitor's browser (Web Speech API), so there is no voice key at all.

const API = (base) => base || 'https://generativelanguage.googleapis.com';
const GEMINI = (base, m) => `${API(base)}/v1beta/models/${m}:generateContent`;
const MAX_BODY = 4_000_000;

// Google retires model names over time, and a model can be briefly overloaded (503). When GEMINI_MODEL does not answer, ask the
// API which models this key can use: the plain "gemini-<version>-flash" ones newest first, then the "-flash-lite" ones (no
// preview / pro / image / tts). Listed once per Worker instance. `found` is the model that last answered (shown in /health).
let pool = null, found = null;
export const _reset = () => { pool = null; found = null; };

// Google refuses the free Gemini API from some places ("User location is not supported"), and a Worker runs wherever Cloudflare
// puts it (Tokyo for a visitor in Chennai, on 28 Nov). So every call to Google goes out from GeminiCaller, a Durable Object
// pinned to one region on creation (LOCATION_HINT, default eastern North America), where the API is offered.
export class GeminiCaller {
  constructor(ctx, env) { this.env = env; }
  async fetch(request) {
    const { url, init } = await request.json(), t0 = Date.now();
    try {
      const r = await fetch(url, { ...init, headers: { ...(init.headers || {}), 'x-goog-api-key': this.env.GEMINI_API_KEY }, signal: AbortSignal.timeout(+this.env.GOOGLE_TIMEOUT_MS || 40000) });
      return new Response(await r.text(), { status: r.status, headers: { 'content-type': r.headers.get('content-type') || 'application/json', 'x-google-ms': String(Date.now() - t0) } });
    } catch (e) {
      return new Response(JSON.stringify({ error: { message: `Google did not answer the relay (${e.name || 'error'} after ${Date.now() - t0} ms)` } }), { status: 504 });
    }
  }
}
// fetch to Google: through GeminiCaller when bound (the key is added there), else directly (tests, local runs). Never hangs:
// a hop that does not answer in time comes back as a 504 saying which hop it was.
const google = (env) => async (url, init = {}) => {
  const t0 = Date.now(), limit = +env.HOP_TIMEOUT_MS || 50000;
  const late = (where) => new Response(JSON.stringify({ error: { message: `${where} did not answer in ${Math.round(limit / 1000)} s` } }), { status: 504 });
  if (!env.CALLER) {
    try { return await fetch(url, { ...init, headers: { ...(init.headers || {}), 'x-goog-api-key': env.GEMINI_API_KEY }, signal: AbortSignal.timeout(limit) }); }
    catch (e) { return late('Google'); }
  }
  const stub = env.CALLER.get(env.CALLER.idFromName('gemini-' + (env.LOCATION_HINT || 'enam')), { locationHint: env.LOCATION_HINT || 'enam' });
  let timer; const timeout = new Promise((res) => { timer = setTimeout(() => res(late('The pinned caller (' + (env.LOCATION_HINT || 'enam') + ')')), limit); });
  try { return await Promise.race([stub.fetch('https://caller/', { method: 'POST', body: JSON.stringify({ url, init }) }), timeout]); }
  catch (e) { return new Response(JSON.stringify({ error: { message: 'pinned caller failed: ' + String(e && e.message || e).slice(0, 200) } }), { status: 502 }); }
  finally { clearTimeout(timer); void t0; }
};

export async function flashModels(env) {
  if (pool) return pool;
  const r = await google(env)(`${API(env.GEMINI_BASE)}/v1beta/models?pageSize=1000`);
  if (!r.ok) return [];
  const ver = (n, lite) => n.match(lite ? /^gemini-(\d+(?:\.\d+)?)-flash-lite$/ : /^gemini-(\d+(?:\.\d+)?)-flash$/);
  const names = ((await r.json()).models || []).filter((m) => (m.supportedGenerationMethods || []).includes('generateContent')).map((m) => String(m.name || '').replace(/^models\//, ''));
  const pick = (lite) => names.filter((n) => ver(n, lite)).sort((a, b) => parseFloat(ver(b, lite)[1]) - parseFloat(ver(a, lite)[1]));
  return (pool = [...pick(false), ...pick(true)]);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export class Limiter {                                   // one instance for the whole relay: idFromName('global')
  constructor(ctx) { this.ctx = ctx; this.recent = new Map(); }
  async fetch(request) {
    const { who, perMinute, perDay } = await request.json(), now = Date.now(), today = new Date(now).toISOString().slice(0, 10);
    const q = (this.recent.get(who) || []).filter((t) => now - t < 60_000);
    let day = (await this.ctx.storage.get('day')) || { d: today, n: 0 };
    if (day.d !== today) day = { d: today, n: 0 };
    if (request.headers.get('x-peek')) return Response.json({ ok: true, used: day.n, cap: perDay, day: day.d });
    if (q.length >= perMinute) return Response.json({ ok: false, why: 'minute', used: day.n, cap: perDay });
    if (day.n >= perDay) return Response.json({ ok: false, why: 'day', used: day.n, cap: perDay });
    q.push(now); this.recent.set(who, q); day.n += 1; await this.ctx.storage.put('day', day);
    if (this.recent.size > 5000) for (const [k, v] of this.recent) if (!v.some((t) => now - t < 60_000)) this.recent.delete(k);
    return Response.json({ ok: true, used: day.n, cap: perDay });
  }
}

const settings = (env) => ({
  models: String(env.GEMINI_MODEL || 'gemini-3.8-flash').split(',').map((s) => s.trim()).filter(Boolean),
  perMinute: +env.PER_MINUTE || 10, perDay: +env.PER_DAY || 200,
  origins: new RegExp(`^(?:${env.ALLOWED_ORIGINS || 'https://[a-z0-9-]+\\.static\\.hf\\.space|http://(?:127\\.0\\.0\\.1|localhost)(?::\\d+)?'})$`),
});
const cors = (origin) => ({ 'access-control-allow-origin': origin, 'access-control-allow-methods': 'GET, POST, OPTIONS', 'access-control-allow-headers': 'content-type', vary: 'origin' });
const reply = (body, status, origin) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json', ...(origin ? cors(origin) : {}) } });
export function scrub(text, key) {                       // a provider's error, without anything that could echo the key back
  let s = String(text || ''); if (key) s = s.split(key).join('***');
  return s.replace(/(key=)[^\s&"']+/g, '$1***').slice(0, 300);
}

export default {
  async fetch(request, env) {
    const cfg = settings(env), url = new URL(request.url), origin = request.headers.get('origin') || '';
    const okOrigin = cfg.origins.test(origin);
    if (request.method === 'OPTIONS') return okOrigin ? new Response(null, { status: 204, headers: cors(origin) }) : new Response(null, { status: 403 });
    const limiter = env.LIMITER.get(env.LIMITER.idFromName('global'));
    if (url.pathname === '/health') {
      const u = await (await limiter.fetch('https://limiter/', { method: 'POST', headers: { 'x-peek': '1' }, body: JSON.stringify(cfg) })).json();
      return reply({ ok: true, gemini: !!env.GEMINI_API_KEY, models: cfg.models, using: found, used_today: u.used, per_day: cfg.perDay, per_minute: cfg.perMinute }, 200, okOrigin ? origin : null);
    }
    if (url.pathname !== '/chat' || request.method !== 'POST') return reply({ error: 'not found' }, 404, okOrigin ? origin : null);
    if (!okOrigin) return reply({ error: 'this relay only answers NAMMA tour pages' }, 403);
    if (!env.GEMINI_API_KEY) return reply({ error: 'GEMINI_API_KEY is not set on the relay' }, 503, origin);
    const raw = await request.text();
    if (raw.length > MAX_BODY) return reply({ error: 'message too large' }, 413, origin);
    let body; try { body = JSON.parse(raw); } catch (e) { return reply({ error: 'not JSON' }, 400, origin); }
    if (!Array.isArray(body.contents) || !body.contents.length) return reply({ error: 'contents missing' }, 400, origin);
    const who = request.headers.get('cf-connecting-ip') || 'unknown';
    const gate = await (await limiter.fetch('https://limiter/', { method: 'POST', body: JSON.stringify({ who, perMinute: cfg.perMinute, perDay: cfg.perDay }) })).json();
    if (!gate.ok) return reply({ error: gate.why === 'day' ? 'The assistant has reached today\'s limit. Please try again tomorrow.' : 'Too many questions this minute. Please wait a little.' }, 429, origin);
    const payload = { generationConfig: { temperature: 0.4, maxOutputTokens: 800 } };
    for (const k of ['contents', 'tools', 'systemInstruction']) if (body[k] !== undefined) payload[k] = body[k];
    let last = '', quota = '';
    const tried = new Set(), queue = found ? [found, ...cfg.models] : [...cfg.models];
    for (let i = 0; i < queue.length; i++) {
      const m = queue[i]; if (tried.has(m) || tried.size >= 5) continue; tried.add(m);
      const call = () => google(env)(GEMINI(env.GEMINI_BASE, m), { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(payload) });
      let r = await call();
      if (r.status === 502 || r.status === 504) return reply({ error: 'The assistant could not reach Gemini: ' + scrub(await r.text(), env.GEMINI_API_KEY) }, 504, origin);   // a hop timed out: stop, say where
      if (r.status === 500 || r.status === 503) { await sleep(+env.RETRY_MS || 1200); r = await call(); }   // busy for a moment: once more
      if (r.status === 429) {                                       // this model's free quota (each model has its own): try the others
        const t = await r.text(); let msg = t; try { msg = JSON.parse(t).error.message || t; } catch (e) {}
        quota = scrub(msg, env.GEMINI_API_KEY).replace(/\s+/g, ' ');
        if (i === queue.length - 1) for (const n of await flashModels(env)) if (!tried.has(n) && !queue.includes(n)) queue.push(n);
        continue;
      }
      if (r.ok) { found = m; return new Response(await r.text(), { status: 200, headers: { 'content-type': 'application/json', 'x-namma-model': m, ...cors(origin) } }); }
      last = `${r.status}: ${scrub(await r.text(), env.GEMINI_API_KEY)}`;
      if (r.status !== 404 && r.status < 500) return reply({ error: last }, 502, origin);           // a real error in the request: say so
      if (i === queue.length - 1) for (const n of await flashModels(env)) if (!tried.has(n) && !queue.includes(n)) queue.push(n);   // retired or busy: other Flash models
    }
    if (quota) return reply({ error: 'The free Gemini quota is used up for now. Google says: ' + quota }, 429, origin);
    return reply({ error: /UNAVAILABLE|high demand|503/.test(last) ? 'Gemini is very busy right now. Please try again in a minute.' : 'No Gemini model answered: ' + last }, 503, origin);
  },
};
