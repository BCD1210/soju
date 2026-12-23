// Security regression tests for site-worker/ (CVE-2026-143945 JSON depth guard,
// body size caps, prototype property lookup, auth exp/handoff validation, and proxy method restriction).
import test from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { checkJsonDepth, readJson } from "../site-worker/json-guard.js";
import { notify, wishlist } from "../site-worker/community.js";
import { stats } from "../site-worker/stats.js";
import { auth } from "../site-worker/auth.js";

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === "cloudflare:email") return { shortCircuit: true, url: "data:text/javascript,export class EmailMessage {}" };
    return nextResolve(specifier, context);
  },
});

const { default: worker } = await import("../site-worker/worker.js");

test("checkJsonDepth rejects deeply nested or unbalanced JSON before JSON.parse()", () => {
  assert.equal(checkJsonDepth('{"a":{"b":[1,2,3]}}', 8), true);
  assert.equal(checkJsonDepth('{"body":"{{{{[[[[\\\\\\"[[[[{{{"}', 2), true);
  // CVE-2026-143945 style deeply nested malformed payload
  assert.equal(checkJsonDepth("[".repeat(5000), 16), false);
  assert.equal(checkJsonDepth('{"a":'.repeat(10) + "1" + "}".repeat(10), 8), false);
  assert.equal(checkJsonDepth('{"a": 1', 8), false);
  assert.equal(checkJsonDepth('{"a": "unterminated}', 8), false);
});

test("readJson enforces byte limit, nesting depth, and plain-object root", async () => {
  const big = new Request("https://didimlabs.com/x", { method: "POST", body: JSON.stringify({ x: "a".repeat(200) }) });
  assert.equal((await readJson(big, { maxBytes: 100 })).status, 413);

  const deep = new Request("https://didimlabs.com/x", { method: "POST", body: "[".repeat(100) + "]".repeat(100) });
  assert.equal((await readJson(deep, { maxBytes: 1024, maxDepth: 8 })).status, 400);

  const arr = new Request("https://didimlabs.com/x", { method: "POST", body: "[1,2,3]" });
  assert.equal((await readJson(arr, { maxBytes: 1024, maxDepth: 8 })).status, 400);

  const ok = new Request("https://didimlabs.com/x", { method: "POST", body: '{"game":"dont-sell-the-cat"}' });
  assert.deepEqual(await readJson(ok, { maxBytes: 1024, maxDepth: 8 }), { value: { game: "dont-sell-the-cat" } });
});

test("worker.js download rejects prototype keys and deeply nested JSON", async () => {
  const env = { POLAR_TOKEN: "test-token" };
  for (const game of ["toString", "constructor", "__proto__"]) {
    const req = new Request("https://didimlabs.com/api/didim/download", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ game, key: "DSTC-12345678" }),
    });
    const res = await worker.fetch(req, env);
    assert.equal(res.status, 404, game);
  }
  const nested = new Request("https://didimlabs.com/api/didim/download", {
    method: "POST", headers: { "content-type": "application/json" },
    body: "[".repeat(2000),
  });
  assert.equal((await worker.fetch(nested, env)).status, 400);

  const oversized = new Request("https://didimlabs.com/api/didim/checkout", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ game: "dont-sell-the-cat", pad: "x".repeat(10000) }),
  });
  assert.equal((await worker.fetch(oversized, env)).status, 413);
});

test("worker.js static proxy rejects non-GET/HEAD methods", async () => {
  const req = new Request("https://didimlabs.com/index.html", { method: "DELETE" });
  const res = await worker.fetch(req, {});
  assert.equal(res.status, 405);
});

test("community.js and stats.js reject deeply nested and oversized JSON", async () => {
  const fakeAuth = { get: async () => null, put: async () => {} };
  const nestedNotify = new Request("https://didimlabs.com/api/notify", {
    method: "POST", headers: { "content-type": "application/json" },
    body: "{".repeat(500),
  });
  assert.equal((await notify(nestedNotify, { AUTH: fakeAuth })).status, 400);

  const bigWishlist = new Request("https://didimlabs.com/api/wishlist", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ email: "a@b.com", game: "x".repeat(9000) }),
  });
  assert.equal((await wishlist(bigWishlist, { AUTH: fakeAuth })).status, 413);

  const nestedStats = new Request("https://didimlabs.com/api/stats", {
    method: "POST", headers: { "content-type": "application/json", "cf-connecting-ip": "10.0.1.1" },
    body: "[".repeat(1000),
  });
  assert.equal((await stats(nestedStats, { STATS: {} })).status, 400);
});

test("auth.js rejects oversized Apple callback POST and wrong handoff codes", async () => {
  const kv = new Map();
  const state = "a".repeat(40);
  kv.set("s:" + state, { status: "done", handoff: "correct-handoff-code-1234567890", email: "u@example.com", owned: [] });
  const env = {
    AUTH: {
      get: async (k) => kv.get(k) || null,
      put: async (k, v) => kv.set(k, JSON.parse(v)),
      delete: async (k) => kv.delete(k),
    },
  };
  const pollUrl = new URL(`https://didimlabs.com/auth/poll/${state}?v=2&code=wrong-handoff-code-123456789012`);
  const pollRes = await auth(new Request(pollUrl), env, pollUrl, { home: "didimlabs.com", games: {}, polar: async () => {}, org: "" });
  assert.deepEqual(await pollRes.json(), { status: "pending" });

  const cbUrl = new URL("https://didimlabs.com/auth/callback/apple");
  const bigCb = new Request(cbUrl, { method: "POST", body: "x".repeat(20000) });
  const cbRes = await auth(bigCb, env, cbUrl, { home: "didimlabs.com", games: {}, polar: async () => {}, org: "" });
  assert.match(await cbRes.text(), /broken/);
});

test("worker.js static proxy sets explicit Content-Security-Policy header", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response("<html>ok</html>", { status: 200, headers: { "content-type": "text/html" } });
  try {
    const res = await worker.fetch(new Request("https://didimlabs.com/index.html"), {});
    assert.equal(res.status, 200);
    const csp = res.headers.get("content-security-policy") || "";
    assert.match(csp, /default-src 'self'/);
    assert.match(csp, /object-src 'none'/);
    assert.match(csp, /frame-ancestors 'self'/);
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("worker.js checkoutStatus enforces claim window and per-IP rate limit", async () => {
  const id = "11111111-2222-3333-4444-555555555555";
  const kv = new Map([[`c:${id}`, { at: Date.now() - 20 * 60 * 1000 }]]);
  const env = {
    POLAR_TOKEN: "test-token",
    AUTH: { get: async (k) => kv.get(k) || null, put: async (k, v) => kv.set(k, JSON.parse(v)) },
  };
  const req = () => new Request(`https://didimlabs.com/api/didim/checkout/${id}`, {
    headers: { "cf-connecting-ip": "198.51.100.10" },
  });
  const first = await worker.fetch(req(), env);
  assert.equal(first.status, 200);
  assert.deepEqual(await first.json(), { status: "claimed" });

  let status = 200;
  for (let i = 0; i < 25; i++) {
    status = (await worker.fetch(req(), env)).status;
    if (status === 429) break;
  }
  assert.equal(status, 429);
});

test("community.js enforces per-IP rate limit", async () => {
  const fakeAuth = { get: async () => "exists", put: async () => {} };
  let status = 200;
  for (let i = 0; i < 7; i++) {
    const req = new Request("https://didimlabs.com/api/notify", {
      method: "POST",
      headers: { "content-type": "application/json", "cf-connecting-ip": "198.51.100.20" },
      body: JSON.stringify({ email: `u${i}@example.com`, source: "test" }),
    });
    status = (await notify(req, { AUTH: fakeAuth })).status;
  }
  assert.equal(status, 429);
});

test("auth.js /auth/start uses PKCE + nonce and callback rejects mismatched nonce", async () => {
  const kv = new Map();
  const env = {
    GOOGLE_CLIENT_ID: "gid",
    GOOGLE_CLIENT_SECRET: "gsec",
    AUTH: {
      get: async (k) => kv.get(k) || null,
      put: async (k, v) => kv.set(k, JSON.parse(v)),
      delete: async (k) => kv.delete(k),
    },
  };
  const state = "b".repeat(40);
  const startUrl = new URL(`https://didimlabs.com/auth/start?provider=google&state=${state}`);
  const startRes = await auth(new Request(startUrl), env, startUrl, { home: "didimlabs.com", games: {}, polar: async () => {}, org: "" });
  assert.equal(startRes.status, 302);
  const loc = new URL(startRes.headers.get("location"));
  assert.equal(loc.searchParams.get("code_challenge_method"), "S256");
  assert.ok(loc.searchParams.get("code_challenge"));
  assert.ok(loc.searchParams.get("nonce"));
  const stored = kv.get("s:" + state);
  assert.ok(stored.verifier);
  assert.equal(stored.nonce, loc.searchParams.get("nonce"));

  const realFetch = globalThis.fetch;
  const header = Buffer.from(JSON.stringify({ alg: "RS256" })).toString("base64url");
  const payload = Buffer.from(JSON.stringify({
    aud: "gid", iss: "https://accounts.google.com", email: "u@example.com",
    email_verified: true, exp: Math.floor(Date.now() / 1000) + 300, nonce: "wrong-nonce",
  })).toString("base64url");
  globalThis.fetch = async () => new Response(JSON.stringify({ id_token: `${header}.${payload}.sig` }), { status: 200 });
  try {
    const cbUrl = new URL(`https://didimlabs.com/auth/callback/google?state=${state}&code=testcode`);
    const cbRes = await auth(new Request(cbUrl), env, cbUrl, { home: "didimlabs.com", games: {}, polar: async () => {}, org: "" });
    assert.match(await cbRes.text(), /Sign-in didn't work/);
    assert.equal(kv.get("s:" + state).status, "failed");
  } finally {
    globalThis.fetch = realFetch;
  }
});
