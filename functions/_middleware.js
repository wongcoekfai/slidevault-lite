// Canonicalise www -> apex.
//
// Cloudflare Pages `_redirects` matches paths only, it cannot match a
// hostname, so the www redirect has to be a Pages Function.
// If www.slidevaulte.com is not routed to this Pages project, also add a
// zone-level Redirect Rule in the Cloudflare dashboard:
//   when hostname equals "www.slidevaulte.com" -> 301 to
//   concat("https://slidevaulte.com", http.request.uri.path)
import { visitSetCookie } from "./_lib/antispam.js";

export async function onRequest({ request, env, next }) {
  const url = new URL(request.url);
  if (url.hostname.toLowerCase().startsWith("www.")) {
    const target = new URL(url.toString());
    target.hostname = url.hostname.slice(4);
    return Response.redirect(target.toString(), 301);
  }

  const response = await next();

  // Issue a signed "first visit" cookie on real HTML page views. /subscribe
  // reads it to reject scripts that POST without ever loading a page.
  // Skip assets and the subscribe endpoint itself (no need to issue there).
  const wantsHtml = (request.headers.get("accept") || "").includes("text/html");
  const isPage = request.method === "GET" && wantsHtml && url.pathname !== "/subscribe";
  if (isPage) {
    try {
      const secret = env && (env.UNSUB_SECRET || env.BREVO_API_KEY);
      const setCookie = await visitSetCookie(request, secret);
      if (setCookie) {
        const headers = new Headers(response.headers);
        headers.append("Set-Cookie", setCookie);
        return new Response(response.body, {
          status: response.status,
          statusText: response.statusText,
          headers,
        });
      }
    } catch (e) {
      // Never let an anti-spam helper break a page load.
    }
  }
  return response;
}
