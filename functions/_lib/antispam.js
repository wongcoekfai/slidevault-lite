// Lightweight, keyless-by-default anti-spam helpers for /subscribe.
//
// Two independent checks, both invisible to real visitors:
//   1. Signed "visit" cookie issued on any normal page GET (see _middleware.js).
//      A script that POSTs straight to /subscribe has never loaded a page, so it
//      cannot present a valid cookie. The cookie is HMAC-signed, so it cannot be
//      forged by guessing. It also carries the issue time, giving us a minimum
//      human dwell time (bots fill and submit in milliseconds).
//   2. Per-IP rate limit backed by D1. Even a bot that does load a page first is
//      capped at a handful of attempts per IP per window.
//
// No external service or new secret is required: when UNSUB_SECRET / BREVO_API_KEY
// are absent we fall back to the same development constant the unsubscribe links
// use. Set UNSUB_SECRET in production for stronger signatures (same as today).

const encoder = new TextEncoder();
const VISIT_COOKIE = "sv_visit";
const SIG_LEN = 16;
const DEFAULT_SECRET = "slidevault-dev";

// --- signing ---------------------------------------------------------------

function toHex(buf) {
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function hmac(secret, message) {
  const key = await crypto.subtle.importKey(
    "raw", encoder.encode(secret || DEFAULT_SECRET),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]
  );
  return toHex(await crypto.subtle.sign("HMAC", key, encoder.encode(message)));
}

/** Issue a signed cookie value: "<issuedAtMs>.<signature>". */
export async function issueVisit(secret, now = Date.now()) {
  const ts = String(now);
  const sig = (await hmac(secret, "visit:" + ts)).slice(0, SIG_LEN);
  return `${ts}.${sig}`;
}

/**
 * Verify a visit cookie. Returns { ok, reason, age }.
 * `minAgeMs` rejects instant submissions; `maxAgeMs` bounds replay.
 */
export async function verifyVisit(value, secret, now = Date.now(), minAgeMs = 2000, maxAgeMs = 86400000) {
  if (!value || typeof value !== "string") return { ok: false, reason: "missing" };
  const match = /^(\d{13})\.([0-9a-f]{16})$/.exec(value);
  if (!match) return { ok: false, reason: "malformed" };
  const issued = Number(match[1]);
  const expected = (await hmac(secret, "visit:" + match[1])).slice(0, SIG_LEN);
  if (expected !== match[2]) return { ok: false, reason: "bad-signature" };
  const age = now - issued;
  if (age < 0 || age > maxAgeMs) return { ok: false, reason: "stale", age };
  if (age < minAgeMs) return { ok: false, reason: "too-fast", age };
  return { ok: true, age };
}

export function visitCookieName() {
  return VISIT_COOKIE;
}

/** Parse a Cookie header into a plain object (values are not URL-decoded). */
export function parseCookies(header) {
  const out = {};
  if (!header) return out;
  for (const part of String(header).split(";")) {
    const i = part.indexOf("=");
    if (i < 0) continue;
    out[part.slice(0, i).trim()] = part.slice(i + 1).trim();
  }
  return out;
}

// --- cookie issuance from the middleware ----------------------------------

/**
 * Build a Set-Cookie header for the visit token, only if the request does not
 * already carry a valid one. Returns null when nothing needs to be set.
 */
export async function visitSetCookie(request, secret, now = Date.now()) {
  const existing = parseCookies(request.headers.get("cookie"))[VISIT_COOKIE];
  if (existing) {
    const check = await verifyVisit(existing, secret, now, 0);
    if (check.ok) return null; // keep the original issue time (dwell timer)
  }
  const value = await issueVisit(secret, now);
  return `${VISIT_COOKIE}=${value}; Path=/; Max-Age=86400; SameSite=Lax; Secure; HttpOnly`;
}

// --- per-IP rate limit -----------------------------------------------------

const RATE_DDL = [
  "CREATE TABLE IF NOT EXISTS subscribe_attempts (" +
    "id INTEGER PRIMARY KEY AUTOINCREMENT," +
    "ip TEXT NOT NULL," +
    "ts INTEGER NOT NULL" +
  ")",
  "CREATE INDEX IF NOT EXISTS idx_subscribe_attempts_ip_ts ON subscribe_attempts(ip, ts)",
];

let schemaReady = false;
async function ensureSchema(env) {
  if (schemaReady) return;
  for (const sql of RATE_DDL) {
    try { await env.DB.prepare(sql).run(); } catch (e) { /* IF NOT EXISTS: safe to ignore */ }
  }
  schemaReady = true;
}

/** Coarse, privacy-safe IP bucket: enough to rate-limit, never stores full IP. */
export function ipBucket(request) {
  const h = request.headers || new Headers();
  const raw = h.get("cf-connecting-ip") || h.get("x-forwarded-for") || h.get("x-real-ip") || "";
  const ip = String(raw).split(",")[0].trim();
  if (!ip) return "unknown";
  if (ip.includes(":")) return "v6:" + ip.split(":").slice(0, 3).join(":"); // /48-ish
  const parts = ip.split(".");
  return parts.length === 4 ? `v4:${parts[0]}.${parts[1]}.${parts[2]}.0` : "other:" + ip.slice(0, 12);
}

/**
 * Record an attempt and return how many happened in this window (including this one).
 * Fails open (returns 1) if D1 is unavailable — the signed-cookie check still stands.
 */
export async function recordAttempt(env, request, limit = 5, windowMs = 3600000, now = Date.now()) {
  let bucket = "unknown";
  try {
    bucket = ipBucket(request);
    await ensureSchema(env);
    await env.DB.prepare("INSERT INTO subscribe_attempts (ip, ts) VALUES (?, ?)").bind(bucket, now).run();
    const row = await env.DB.prepare(
      "SELECT COUNT(*) AS n FROM subscribe_attempts WHERE ip = ? AND ts > ?"
    ).bind(bucket, now - windowMs).first();
    return { count: row ? Number(row.n) : 1, bucket, over: !!row && Number(row.n) > limit };
  } catch (e) {
    return { count: 1, bucket, over: false, error: String(e) };
  }
}
