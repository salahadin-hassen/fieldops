// Forwards requests to the FieldOps origin through Workers VPC. The origin (Caddy, then Django)
// does everything else: security headers, caching rules, auth. This Worker only:
//  - redirects plain HTTP to HTTPS,
//  - replaces any client-sent forwarding headers with the address Cloudflare saw, so the origin's
//    rate limits key on the real client and cannot be spoofed,
//  - answers 503 with a short page when the origin machine is offline.
const SPOOFABLE = ["forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "x-request-id"];

const OFFLINE_HEADERS = {
  "content-type": "text/plain; charset=utf-8",
  "cache-control": "no-store",
  "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff",
  "x-frame-options": "DENY",
  "referrer-policy": "same-origin",
  "strict-transport-security": "max-age=31536000; includeSubDomains",
};

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.protocol === "http:") {
      url.protocol = "https:";
      return Response.redirect(url.toString(), 308);
    }
    const headers = new Headers(request.headers);
    for (const name of SPOOFABLE) headers.delete(name);
    headers.set("x-forwarded-for", request.headers.get("cf-connecting-ip") ?? "");
    headers.set("x-forwarded-proto", "https");
    try {
      // The VPC service decides where this goes; the URL only sets Host and the path.
      return await env.ORIGIN.fetch(`http://${url.host}${url.pathname}${url.search}`, {
        method: request.method,
        headers,
        body: request.body,
        redirect: "manual",
      });
    } catch {
      return new Response("FieldOps is offline right now. Try again in a few minutes.\n", {
        status: 503,
        headers: OFFLINE_HEADERS,
      });
    }
  },
};
