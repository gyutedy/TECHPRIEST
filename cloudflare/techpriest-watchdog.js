export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runCheck(env));
  },

  async fetch(request, env, ctx) {
    return runCheck(env);
  },
};

async function runCheck(env) {
  const url = new URL(env.WATCHDOG_URL);
  url.searchParams.set("token", env.WATCHDOG_TOKEN);
  const response = await fetch(url.toString(), {
    method: "GET",
    headers: { "User-Agent": "techpriest-watchdog/1" },
  });
  const body = await response.text();
  console.log("watchdog:", response.status, body.slice(0, 300));
  return new Response(body, {
    status: response.status,
    headers: { "Content-Type": "application/json" },
  });
}
