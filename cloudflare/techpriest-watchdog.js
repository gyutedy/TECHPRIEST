export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(check(env, false));
  },

  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/reload") {
      if (request.method !== "POST") {
        return new Response("method not allowed", { status: 405 });
      }
      const body = await request.text();
      const valid = await validSignature(
        body,
        request.headers.get("X-Hub-Signature-256"),
        env.WEBHOOK_SECRET,
      );
      if (!valid) {
        return new Response("unauthorized", { status: 401 });
      }
      if (request.headers.get("X-GitHub-Event") !== "push") {
        return new Response("ignored", { status: 200 });
      }
      ctx.waitUntil(check(env, true));
      return new Response("accepted", { status: 202 });
    }
    return check(env, false);
  },
};

async function validSignature(body, header, secret) {
  if (!header || !secret || !header.startsWith("sha256=")) return false;
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["verify"],
  );
  const hex = header.slice(7);
  if (!/^[0-9a-f]{64}$/i.test(hex)) return false;
  const bytes = Uint8Array.from(hex.match(/.{2}/g).map((pair) => parseInt(pair, 16)));
  return crypto.subtle.verify("HMAC", key, bytes, new TextEncoder().encode(body));
}

async function check(env, force) {
  const url = new URL(env.WATCHDOG_URL);
  url.searchParams.set("token", env.WATCHDOG_TOKEN);
  if (force) url.searchParams.set("force", "1");
  const response = await fetch(url.toString(), {
    method: "GET",
    headers: { "User-Agent": "techpriest-watchdog/2" },
  });
  const body = await response.text();
  console.log("watchdog:", response.status, body.slice(0, 300));
  return new Response(body, {
    status: response.status,
    headers: { "Content-Type": "application/json" },
  });
}
