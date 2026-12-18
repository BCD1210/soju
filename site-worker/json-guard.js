// Bounded, depth-checked JSON reader for Cloudflare Workers.
// Rejects oversized bodies and deeply nested / unbalanced JSON before V8's JSON.parse() runs
// (defense-in-depth against V8 JSON parser memory-corruption flaws such as CVE-2026-143945).

export function checkJsonDepth(text, maxDepth = 16) {
  let depth = 0;
  let inString = false;
  let escape = false;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    if (inString) {
      if (escape) { escape = false; continue; }
      if (c === 0x5c) { escape = true; continue; } // '\'
      if (c === 0x22) inString = false;            // '"'
      continue;
    }
    if (c === 0x22) { inString = true; continue; }
    if (c === 0x7b || c === 0x5b) {                // '{' or '['
      if (++depth > maxDepth) return false;
    } else if (c === 0x7d || c === 0x5d) {         // '}' or ']'
      if (--depth < 0) return false;
    }
  }
  return !inString && depth === 0;
}

export async function readBodyText(request, maxBytes) {
  const cl = Number(request.headers.get("content-length") || 0);
  if (cl > maxBytes) return { error: "Too large.", status: 413 };
  if (!request.body) return { text: "" };
  const reader = request.body.getReader();
  const chunks = [];
  let total = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > maxBytes) {
        try { await reader.cancel(); } catch {}
        return { error: "Too large.", status: 413 };
      }
      chunks.push(value);
    }
  } catch {
    return { error: "Could not read body.", status: 400 };
  }
  const out = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) { out.set(chunk, offset); offset += chunk.byteLength; }
  return { text: new TextDecoder().decode(out) };
}

export async function readJson(request, { maxBytes = 16 * 1024, maxDepth = 16 } = {}) {
  const body = await readBodyText(request, maxBytes);
  if (body.error) return body;
  if (!body.text || !checkJsonDepth(body.text, maxDepth)) return { error: "Send JSON.", status: 400 };
  let value;
  try { value = JSON.parse(body.text); } catch { return { error: "Send JSON.", status: 400 }; }
  if (!value || typeof value !== "object" || Array.isArray(value)) return { error: "Send JSON.", status: 400 };
  return { value };
}
