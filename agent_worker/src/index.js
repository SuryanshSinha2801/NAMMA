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

const GEMINI = (base, m) => `${base || 'https://generativelanguage.googleapis.com'}/v1beta/models/${m}:generateContent`;
const MAX_BODY = 4_000_000;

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
  models: String(env.GEMINI_MODEL || 'gemini-2.5-flash,gemini-2.0-flash').split(',').map((s) => s.trim()).filter(Boolean),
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
      return reply({ ok: true, gemini: !!env.GEMINI_API_KEY, models: cfg.models, used_today: u.used, per_day: cfg.perDay, per_minute: cfg.perMinute }, 200, okOrigin ? origin : null);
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
    let last = '';
    for (const m of cfg.models) {
      const r = await fetch(GEMINI(env.GEMINI_BASE, m), { method: 'POST', headers: { 'content-type': 'application/json', 'x-goog-api-key': env.GEMINI_API_KEY }, body: JSON.stringify(payload) });
      if (r.status === 404) { last = scrub(await r.text(), env.GEMINI_API_KEY); continue; }          // model retired: next one
      if (r.status === 429) return reply({ error: 'The free Gemini quota is used up for now. Please try again later.' }, 429, origin);
      if (!r.ok) return reply({ error: `${r.status}: ${scrub(await r.text(), env.GEMINI_API_KEY)}` }, 502, origin);
      return new Response(await r.text(), { status: 200, headers: { 'content-type': 'application/json', 'x-namma-model': m, ...cors(origin) } });
    }
    return reply({ error: 'no Gemini model answered: ' + last }, 502, origin);
  },
};
