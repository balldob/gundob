// gundob.com Worker: serves the static site and a tiny blog API backed by KV.
//
// Setup (once, in the Cloudflare dashboard): Worker "gundob" -> Settings ->
// Variables and Secrets -> add a Secret named ADMIN_PASSWORD. The password is
// never stored in this repo or sent to the page; it is only compared here.
//
//   POST   /api/unlock         {password}           -> {token}   (valid 12 h)
//   GET    /api/posts                               -> [{slug,title,date,excerpt}]
//   GET    /api/posts/:slug                         -> {slug,title,body,date,updated}
//   POST   /api/posts          {title,body,slug?}   (Bearer token) create or update
//   DELETE /api/posts/:slug                         (Bearer token)

const TOKEN_HOURS = 12;
const MAX_FAILS = 8;          // wrong passwords per IP per 15 minutes
const enc = new TextEncoder();

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

async function hmac(key, msg) {
  const k = await crypto.subtle.importKey("raw", enc.encode(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", k, enc.encode(msg));
  return [...new Uint8Array(sig)].map(b => b.toString(16).padStart(2, "0")).join("");
}

// Compare two strings without leaking where they differ.
async function same(a, b) {
  const [x, y] = await Promise.all([hmac("cmp", a), hmac("cmp", b)]);
  let d = 0;
  for (let i = 0; i < x.length; i++) d |= x.charCodeAt(i) ^ y.charCodeAt(i);
  return d === 0;
}

async function makeToken(env) {
  const exp = Date.now() + TOKEN_HOURS * 3600e3;
  return `${exp}.${await hmac(env.ADMIN_PASSWORD, "gundob-admin:" + exp)}`;
}

async function authed(req, env) {
  const m = /^Bearer (\d+)\.([0-9a-f]{64})$/.exec(req.headers.get("authorization") || "");
  if (!m || +m[1] < Date.now()) return false;
  return same(m[2], await hmac(env.ADMIN_PASSWORD, "gundob-admin:" + m[1]));
}

const slugify = s =>
  s.toLowerCase().normalize("NFKD").replace(/[^\w\s-]/g, "").trim().replace(/[\s_-]+/g, "-").slice(0, 60) || "post";

async function getIndex(env) {
  return (await env.POSTS.get("index", "json")) || [];
}

async function api(req, env, url) {
  if (!env.POSTS) return json({ error: "Post storage is not connected." }, 503);
  const path = url.pathname.replace(/\/+$/, "");
  const ip = req.headers.get("cf-connecting-ip") || "unknown";

  if (path === "/api/unlock" && req.method === "POST") {
    if (!env.ADMIN_PASSWORD) return json({ error: "ADMIN_PASSWORD secret is not set." }, 503);
    const failKey = "fail:" + ip;
    const fails = +((await env.POSTS.get(failKey)) || 0);
    if (fails >= MAX_FAILS) return json({ ok: false, error: "Too many tries. Wait 15 minutes." }, 429);
    const { password = "" } = await req.json().catch(() => ({}));
    if (typeof password === "string" && password.length <= 128 && (await same(password, env.ADMIN_PASSWORD))) {
      return json({ ok: true, token: await makeToken(env), hours: TOKEN_HOURS });
    }
    await env.POSTS.put(failKey, String(fails + 1), { expirationTtl: 900 });
    return json({ ok: false }, 401);
  }

  if (path === "/api/posts" && req.method === "GET") return json(await getIndex(env));

  const one = /^\/api\/posts\/([a-z0-9-]{1,60})$/.exec(path);
  if (one && req.method === "GET") {
    const post = await env.POSTS.get("post:" + one[1], "json");
    return post ? json(post) : json({ error: "Not found" }, 404);
  }

  if (path === "/api/posts" && req.method === "POST") {
    if (!env.ADMIN_PASSWORD || !(await authed(req, env))) return json({ error: "Locked" }, 401);
    const b = await req.json().catch(() => ({}));
    const title = String(b.title || "").trim().slice(0, 140);
    const body = String(b.body || "").slice(0, 100_000);
    if (!title || !body.trim()) return json({ error: "A post needs a title and some text." }, 400);
    const index = await getIndex(env);
    let slug = b.slug && /^[a-z0-9-]{1,60}$/.test(b.slug) ? b.slug : null;
    const existing = slug ? await env.POSTS.get("post:" + slug, "json") : null;
    if (!existing) {
      const base = slugify(title);
      slug = base;
      for (let n = 2; index.some(p => p.slug === slug); n++) slug = `${base}-${n}`;
    }
    const now = new Date().toISOString();
    const post = { slug, title, body, date: existing?.date || now, updated: now };
    const excerpt = body.replace(/```[\s\S]*?```/g, " ").replace(/[#*`>\[\]()]/g, "").replace(/\s+/g, " ").trim().slice(0, 180);
    await env.POSTS.put("post:" + slug, JSON.stringify(post));
    const entry = { slug, title, date: post.date, excerpt };
    const next = [entry, ...index.filter(p => p.slug !== slug)].sort((a, b) => b.date.localeCompare(a.date));
    await env.POSTS.put("index", JSON.stringify(next));
    return json(post, existing ? 200 : 201);
  }

  if (one && req.method === "DELETE") {
    if (!env.ADMIN_PASSWORD || !(await authed(req, env))) return json({ error: "Locked" }, 401);
    await env.POSTS.delete("post:" + one[1]);
    await env.POSTS.put("index", JSON.stringify((await getIndex(env)).filter(p => p.slug !== one[1])));
    return json({ ok: true });
  }

  return json({ error: "Not found" }, 404);
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname.startsWith("/api/")) {
      try { return await api(req, env, url); }
      catch (e) { return json({ error: "Server error" }, 500); }
    }
    return env.ASSETS.fetch(req);
  },
};
