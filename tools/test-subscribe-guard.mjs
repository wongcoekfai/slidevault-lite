/* Anti-spam guard tests: node tools/test-subscribe-guard.mjs */
import assert from "node:assert/strict";
import { issueVisit, verifyVisit, parseCookies, visitCookieName, ipBucket, recordAttempt } from "../functions/_lib/antispam.js";

const SECRET = "test-secret";
let passed = 0;
function ok(name) { passed++; console.log("  ok  " + name); }

// --- 1. signing / verification ---------------------------------------------
{
  const now = Date.now();
  const value = await issueVisit(SECRET, now);
  const v = await verifyVisit(value, SECRET, now + 5000);
  assert.equal(v.ok, true);
  ok("valid signed cookie passes");
}
{
  const value = await issueVisit(SECRET, Date.now());
  const v = await verifyVisit(value, "different-secret", Date.now() + 5000);
  assert.equal(v.ok, false);
  assert.equal(v.reason, "bad-signature");
  ok("forged signature rejected");
}
{
  const now = Date.now();
  const value = await issueVisit(SECRET, now);
  const v = await verifyVisit(value, SECRET, now + 500);
  assert.equal(v.ok, false);
  assert.equal(v.reason, "too-fast");
  ok("instant submit rejected (dwell time < 2s)");
}
{
  const now = Date.now();
  const value = await issueVisit(SECRET, now);
  const v = await verifyVisit(value, SECRET, now + 86400001);
  assert.equal(v.ok, false);
  assert.equal(v.reason, "stale");
  ok("replay after 24h rejected");
}
{
  for (const bad of ["", "garbage", "1234567890123.ffff", "123.abc"]) {
    const v = await verifyVisit(bad, SECRET, Date.now());
    assert.equal(v.ok, false, "should reject: " + bad);
  }
  ok("malformed cookies rejected");
}

// --- 2. cookie parsing ------------------------------------------------------
{
  const c = parseCookies("a=1; sv_visit=1234567890123.abcdef0123456789; x=y=z");
  assert.equal(c.sv_visit, "1234567890123.abcdef0123456789");
  assert.equal(c.x, "y=z");
  assert.equal(parseCookies(null).sv_visit, undefined);
  ok("cookie header parsed correctly");
}

// --- 3. IP bucketing --------------------------------------------------------
{
  const req = (ip) => new Request("https://slidevaulte.com/subscribe", { headers: { "cf-connecting-ip": ip } });
  assert.equal(ipBucket(req("1.2.3.4")), "v4:1.2.3.0");
  assert.equal(ipBucket(req("2001:db8:1234:5678::1")), "v6:2001:db8:1234");
  assert.equal(ipBucket(new Request("https://x.test/")), "unknown");
  ok("IPs bucketed to coarse network, never stored in full");
}

// --- 4. rate limit (mocked D1) ----------------------------------------------
{
  let count = 0;
  const env = {
    DB: {
      prepare(sql) {
        return {
          bind() { return this; },
          async run() { if (/INSERT INTO/.test(sql)) count++; return { meta: { changes: 1 } }; },
          async first() { return { n: count }; },
        };
      },
    },
  };
  const req = new Request("https://slidevaulte.com/subscribe", { headers: { "cf-connecting-ip": "9.8.7.6" } });
  let over = false;
  for (let i = 0; i < 6; i++) {
    const r = await recordAttempt(env, req, 5, 3600000, Date.now());
    if (r.over) over = true;
  }
  assert.equal(over, true);
  assert.equal(count, 6);
  ok("6th attempt from same IP bucket flagged over limit");
}
{
  const env = { DB: { prepare() { throw new Error("D1 down"); } } };
  const r = await recordAttempt(env, new Request("https://x.test/"), 5, 3600000, Date.now());
  assert.equal(r.over, false);
  ok("rate limiter fails open when D1 unavailable (cookie check still stands)");
}

console.log(`\n${passed} checks passed — subscribe guard OK`);
