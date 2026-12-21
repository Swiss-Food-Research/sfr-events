// Pulse connector: an MCP server (Streamable HTTP, stateless JSON) that lets SFR staff, and members while Pulse
// is open to them, read Pulse (the hub's AI-curated agro-food news) from Claude, ChatGPT or any MCP client with
// OAuth sign-in.
//
// Sign-in works as for the Radicle connector (radicle-mcp, same code for the OAuth part): /authorize sends the
// person to www.swissfoodresearch.ch/connect/pulse/, where they sign in with the hub login and allow the
// connection; the page posts the hub session to /approve, which applies the Pulse tab's rule through
// pulse.mcp_take and returns a one-time code. This function then issues its own tokens (access 8 h,
// refresh 30 days, access re-checked on renewal), signed with a key of its own.
//
// Every tool call goes through pulse.mcp_take: access check (pulse.setting 'public': staff always, members
// while it says 'members' or 'true'), 200 calls per member per day (staff uncapped), log in pulse.mcp_log.
// Stories come from pulse.hub_stories, exactly what the Pulse tab shows; filtering and shaping are in stories.ts.
import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2.120.1";
import { jwtVerify, SignJWT } from "npm:jose@5.10.0";
import postgres from "npm:postgres@3.4.5";
import { knownReturn } from "./return_hosts.ts";
import { brief, byIg, full, IGS, igKey, keep, match, SCOPES, type Story, terms } from "./stories.ts";
const SUPABASE_URL = Deno.env.get("SUPABASE_URL") ?? "";
const SERVICE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
const HUB = (Deno.env.get("HUB_URL") ?? "https://www.swissfoodresearch.ch").replace(/\/$/, "");
const HUB_ORIGINS = (Deno.env.get("ALLOWED_ORIGINS") ??
  "https://www.swissfoodresearch.ch,https://hub.swissfoodresearch.ch,https://swiss-food-research.github.io,https://foodinnovation.github.io,http://localhost:8000").split(",").map((s) => s.trim());
const CAP = Number(Deno.env.get("PULSE_DAILY_CAP") ?? 200) || 200;
const BASE = `${SUPABASE_URL}/functions/v1/pulse-mcp`;
const ACCESS_TTL = 8 * 3600, REFRESH_TTL = 30 * 86400, REQUEST_TTL = 20 * 60, CODE_TTL = 300;
// Token signing key: PULSE_MCP_SECRET if set, otherwise derived from the service-role key (never leaves the function).
const SIGNING = new Uint8Array(await crypto.subtle.digest("SHA-256",
  new TextEncoder().encode(Deno.env.get("PULSE_MCP_SECRET") || `pulse-mcp:${SERVICE_KEY}`)));

const sql = postgres(Deno.env.get("SUPABASE_DB_URL")!, { max: 3, prepare: false });
const auth = createClient(SUPABASE_URL, Deno.env.get("SUPABASE_ANON_KEY") ?? "", { auth: { persistSession: false } });

// Return addresses an MCP client may register: any https page, a local port (desktop clients) or an app scheme.
const REDIRECT_OK = [
  /^https:\/\/[a-z0-9.-]+(:\d+)?\/[^\s#]*$/i,
  /^http:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?\/[^\s#]*$/i,
  /^(cursor|vscode|vscode-insiders|windsurf|zed|claude|raycast):\/\/[^\s#]+$/i,
];
const redirectOk = (u: string) => u.length < 600 && REDIRECT_OK.some((r) => r.test(u));

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, content-type, mcp-protocol-version, mcp-session-id",
  "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
  "Access-Control-Expose-Headers": "WWW-Authenticate, Mcp-Session-Id",
};
const hubCors = (req: Request) => {
  const o = req.headers.get("origin") ?? "";
  return { "Access-Control-Allow-Origin": HUB_ORIGINS.includes(o) ? o : HUB_ORIGINS[0], "Vary": "Origin",
    "Access-Control-Allow-Headers": "content-type", "Access-Control-Allow-Methods": "POST, OPTIONS" };
};
const json = (body: unknown, status = 200, extra: Record<string, string> = CORS) =>
  new Response(JSON.stringify(body), { status, headers: { ...extra, "Content-Type": "application/json", "Cache-Control": "no-store" } });
const redirect = (to: string) => new Response(null, { status: 302, headers: { Location: to, "Cache-Control": "no-store" } });
const page = (title: string, text: string, status = 400) =>
  new Response(`<!doctype html><meta charset="utf-8"><title>${title}</title><body style="font-family:system-ui;max-width:36rem;margin:4rem auto;line-height:1.5"><h2>${title}</h2><p>${text}</p></body>`,
    { status, headers: { "Content-Type": "text/html; charset=utf-8" } });
const withParams = (u: string, q: Record<string, string>) => u + (u.includes("?") ? "&" : "?") + new URLSearchParams(q);

// ------------------------------------------------------------------ tokens
const sign = (claims: Record<string, unknown>, ttl: number) =>
  new SignJWT(claims).setProtectedHeader({ alg: "HS256" }).setIssuer(BASE).setIssuedAt().setExpirationTime(`${ttl}s`).sign(SIGNING);
async function verifyOwn(token: string, typ: string) {
  const { payload } = await jwtVerify(token, SIGNING, { issuer: BASE });
  if (payload.typ !== typ) throw new Error("wrong token type");
  return payload as Record<string, any>;
}
const b64url = (buf: ArrayBuffer | Uint8Array) =>
  btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const s256 = async (v: string) => b64url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(v)));
const take = async (email: string, tool: string): Promise<string> =>
  (await sql`select pulse.mcp_take(${email}, ${tool}, ${CAP}) r`)[0].r;

// ------------------------------------------------------------------ OAuth metadata
const asMetadata = () => ({
  issuer: BASE,
  authorization_endpoint: `${BASE}/authorize`,
  token_endpoint: `${BASE}/token`,
  registration_endpoint: `${BASE}/register`,
  response_types_supported: ["code"],
  grant_types_supported: ["authorization_code", "refresh_token"],
  code_challenge_methods_supported: ["S256"],
  token_endpoint_auth_methods_supported: ["none", "client_secret_post", "client_secret_basic"],
  scopes_supported: ["pulse"],
  service_documentation: `${HUB}/connect/pulse/`,
});
const prMetadata = () => ({ resource: BASE, authorization_servers: [BASE], scopes_supported: ["pulse"],
  bearer_methods_supported: ["header"], resource_name: "Pulse (Swiss Food Research)" });

// ------------------------------------------------------------------ OAuth endpoints
async function register(req: Request) {
  const body = await req.json().catch(() => ({}));
  const uris: string[] = Array.isArray(body.redirect_uris) ? body.redirect_uris.map(String) : [];
  if (!uris.length || !uris.every(redirectOk)) return json({ error: "invalid_redirect_uri" }, 400);
  const name = String(body.client_name ?? "AI assistant").replace(/[^\p{L}\p{N} ._()-]/gu, "").slice(0, 60) || "AI assistant";
  // stateless: the client's name travels inside its id, so the consent page can show it
  const clientId = `pulse.${b64url(new TextEncoder().encode(name))}.${crypto.randomUUID()}`;
  return json({
    client_id: clientId, client_id_issued_at: Math.floor(Date.now() / 1000), client_name: name,
    redirect_uris: uris, token_endpoint_auth_method: "none", grant_types: ["authorization_code", "refresh_token"], response_types: ["code"],
  }, 201);
}

function clientName(cid: string): string {
  const m = /^pulse\.([A-Za-z0-9_-]+)\./.exec(cid);
  if (!m) return "AI assistant";
  try { return new TextDecoder().decode(Uint8Array.from(atob(m[1].replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0))); }
  catch { return "AI assistant"; }
}

async function authorize(url: URL) {
  const p = url.searchParams;
  const ru = p.get("redirect_uri") ?? "";
  if (!redirectOk(ru)) return page("Connection refused", "The AI client gave an unknown return address.");
  if (p.get("response_type") !== "code" || p.get("code_challenge_method") !== "S256" || !p.get("code_challenge"))
    return redirect(withParams(ru, { error: "invalid_request", state: p.get("state") ?? "" }));
  const cid = p.get("client_id") ?? "";
  const reqToken = await sign({ typ: "request", ru, cs: p.get("state") ?? "", cc: p.get("code_challenge"), cid,
    cn: clientName(cid), host: hostOf(ru), known: knownReturn(ru) }, REQUEST_TTL);
  return redirect(`${HUB}/connect/pulse/?req=${encodeURIComponent(reqToken)}`);
}

function hostOf(u: string): string {
  try { const x = new URL(u); return x.protocol.startsWith("http") ? x.host : `${x.protocol.replace(/:$/, "")} app`; }
  catch { return "unknown"; }
}

// The hub's /connect/pulse/ page calls this with the signed request and the member's hub session.
async function approve(req: Request) {
  const h = hubCors(req);
  const body = await req.json().catch(() => ({}));
  let r: Record<string, any>;
  try { r = await verifyOwn(String(body.req ?? ""), "request"); }
  catch { return json({ detail: "expired" }, 400, h); }
  // Cancel returns to the app only when it is a known one, so the page cannot be used to forward people elsewhere.
  if (body.deny === true) return json(r.known ? { redirect: withParams(r.ru, { error: "access_denied", state: r.cs }) } : { cancelled: true }, 200, h);
  if (r.known !== true && String(body.confirm ?? "").trim().toLowerCase() !== String(r.host ?? "").toLowerCase())
    return json({ detail: "confirm_host", host: r.host }, 400, h);
  const { data, error } = await auth.auth.getUser(String(body.token ?? ""));
  const email = !error && data.user?.email_confirmed_at ? String(data.user.email ?? "").toLowerCase() : "";
  if (!email) return json({ detail: "sign_in" }, 401, h);
  if ((await take(email, "_sign_in")) !== "ok") return json({ detail: "members_only", email }, 403, h);
  const code = await sign({ typ: "code", sub: email, cc: r.cc, ru: r.ru, cid: r.cid }, CODE_TTL);
  return json({ redirect: withParams(r.ru, { code, state: r.cs }), email }, 200, h);
}

async function token(req: Request) {
  const ct = req.headers.get("content-type") ?? "";
  const form = ct.includes("json") ? new URLSearchParams(await req.json()) : new URLSearchParams(await req.text());
  const err = (e: string, d = "") => json({ error: e, error_description: d }, 400);
  let email: string;
  try {
    if (form.get("grant_type") === "authorization_code") {
      const c = await verifyOwn(form.get("code") ?? "", "code");
      if (c.ru !== form.get("redirect_uri")) return err("invalid_grant", "redirect_uri mismatch");
      if (form.get("client_id") && c.cid && form.get("client_id") !== c.cid) return err("invalid_grant", "client mismatch");
      if ((await s256(form.get("code_verifier") ?? "")) !== c.cc) return err("invalid_grant", "PKCE check failed");
      email = c.sub;
    } else if (form.get("grant_type") === "refresh_token") {
      email = (await verifyOwn(form.get("refresh_token") ?? "", "refresh")).sub;
      if ((await take(email, "_refresh")) !== "ok") return err("invalid_grant", "no longer allowed to read Pulse");
    } else return err("unsupported_grant_type");
  } catch (e) { return err("invalid_grant", (e as Error).message); }
  return json({
    access_token: await sign({ typ: "access", sub: email, aud: BASE }, ACCESS_TTL), token_type: "Bearer", expires_in: ACCESS_TTL,
    refresh_token: await sign({ typ: "refresh", sub: email }, REFRESH_TTL), scope: "pulse",
  });
}


// ------------------------------------------------------------------ Pulse reads (what the Pulse tab shows)
const clip = (v: unknown, n: number) => String(v ?? "").trim().slice(0, n);
const intArg = (v: unknown, d: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Math.round(Number(v ?? d)) || d));
const ID = /^[0-9a-f]{16}$/;

// pulse.hub_stories(days) returns up to 400 stories of the last 1-60 days, best score first, with the same rules
// as the tab (rating threshold pulse.setting 'min_score', checked links, no click-trackers or mailbox ids).
const stories = async (days: number): Promise<Story[]> =>
  ((await sql`select pulse.hub_stories(${days}) j`)[0].j ?? []) as Story[];

type Args = Record<string, unknown>;
function filters(a: Args) {
  const ig = igKey(a.innovation_group);
  if (ig === null) return { error: `Unknown Innovation Group '${clip(a.innovation_group, 60)}'. Use one of: ${Object.values(IGS).join(", ")}.` };
  const scope = clip(a.scope, 10).toLowerCase();
  if (scope && !SCOPES.includes(scope)) return { error: `scope is one of ${SCOPES.join(", ")}.` };
  return { ig: ig || undefined, scope: scope || undefined };
}
const described = (f: { ig?: string; scope?: string }, days: number) =>
  ({ days, ...(f.ig ? { innovation_group: IGS[f.ig] } : {}), ...(f.scope ? { scope: f.scope } : {}) });

async function toolLatest(a: Args) {
  const f = filters(a);
  if ("error" in f) return f;
  const days = intArg(a.days, 7, 1, 60), limit = intArg(a.limit, 15, 1, 50);
  let list = (await stories(days)).filter((s) => keep(s, f));
  if (a.sort === "newest") list = [...list].sort((x, y) => Date.parse(y.added) - Date.parse(x.added));
  return { filters: described(f, days), total: list.length, shown: Math.min(limit, list.length), stories: list.slice(0, limit).map(brief),
    ...(list.length > limit ? { note: `Showing ${limit} of ${list.length}; raise limit (up to 50) or narrow the filters.` } : {}) };
}

async function toolSearch(a: Args) {
  const ts = terms(clip(a.query, 200));
  if (!ts.length) return { stories: [], note: "Give search words (at least one word of three letters or more)." };
  const f = filters(a);
  if ("error" in f) return f;
  const days = intArg(a.days, 30, 1, 60), limit = intArg(a.limit, 15, 1, 50);
  const hits = (await stories(days)).filter((s) => keep(s, f)).map((s) => ({ s, n: match(s, ts) })).filter((x) => x.n > 0)
    .sort((x, y) => y.n - x.n || y.s.score - x.s.score || Date.parse(y.s.added) - Date.parse(x.s.added));
  return { query_terms: ts, filters: described(f, days), total: hits.length, stories: hits.slice(0, limit).map((x) => brief(x.s)),
    note: "Searches titles, English summaries, source names and report titles of the stories Pulse shows (up to the 400 best-rated in the window). Summaries are English; original titles may be German, French or English, so try words in more than one language." };
}

async function toolByIg(a: Args) {
  const days = intArg(a.days, 7, 1, 60), per = intArg(a.per_group, 3, 0, 10);
  const list = await stories(days);
  return { days, total_stories: list.length, groups: byIg(list, per) };
}

async function toolStory(id: string) {
  if (!ID.test(id)) return { error: "Story ids are 16 hex characters, as returned in the id field of the other tools." };
  const [r] = await sql`select pulse.hub_stories(60, null, ${id}) j`;
  const s = ((r.j ?? []) as Story[])[0];
  if (!s) return { error: `No story '${id}' in Pulse. It may have dropped below the rating threshold.` };
  return full(s, HUB);
}

// ------------------------------------------------------------------ MCP
const INSTRUCTIONS = [
  "Pulse is Swiss Food Research's AI-curated news feed on agro-food and nutrition, the Pulse tab of www.swissfoodresearch.ch. It reads open sources (news sites, agencies, journals, EU and Swiss authorities) and the newsletters SFR subscribes to, groups reports of the same event into one story, writes an English summary, rates relevance for SFR from 1 to 5 (with a 0-100 score) and tags the Innovation Groups the story concerns. Only stories rated well enough and with a checked link are shown.",
  "How to answer: for \"what is new\" use pulse_latest (default last 7 days, best first; sort newest for a timeline); for a theme, company or term use pulse_search; for an overview by Innovation Group use pulse_by_innovation_group; open one story with all its reports with pulse_story.",
  "Always give the story title, source, date and link. Summaries are written by AI from the reports: point people to the original link before they rely on a detail. Newsletter stories arrive in a weekly batch on Monday, so the last days are thinner than earlier weeks.",
  "Answer only from what the tools return and say plainly when Pulse has nothing on a question. Pulse covers at most the last 60 days.",
  `Members have ${CAP} tool calls per day (staff have no limit). Prefer one well-aimed call over many small ones.`,
].join("\n");

const str = (d: string) => ({ type: "string", description: d });
const int = (d: string) => ({ type: "integer", description: d });
const RO = { readOnlyHint: true, openWorldHint: false };
const IG_ARG = str(`Optional Innovation Group: ${Object.values(IGS).join(", ")} (German names and abbreviations such as P4F, SuNu or Verpackung work too)`);
const SCOPE_ARG = { type: "string", enum: SCOPES, description: "Optional: only Swiss, European or global stories" };
const TOOLS = [
  { name: "pulse_latest", title: "Latest Pulse stories", annotations: RO,
    description: "Start here. The stories Pulse shows for the last days (default 7, up to 60), best-rated first or newest first: title, English summary, link, source, date, scope (swiss, europe, global), rating 1-5 and score, Innovation Groups, number of reports and Useful votes. Optional filters by Innovation Group and scope.",
    inputSchema: { type: "object", properties: {
      days: int("Look-back in days, 1-60, default 7"), innovation_group: IG_ARG, scope: SCOPE_ARG,
      sort: { type: "string", enum: ["best", "newest"], description: "best (default): highest score first; newest: most recent first" },
      limit: int("1-50, default 15"),
    } } },
  { name: "pulse_search", title: "Search Pulse", annotations: RO,
    description: "Search the stories Pulse shows for words in the title, summary, source or report titles (a company, product, technology, regulation or place). Default last 30 days, up to 60. Optional filters by Innovation Group and scope.",
    inputSchema: { type: "object", required: ["query"], properties: {
      query: str("Search words, e.g. 'precision fermentation', 'Migros', 'PPWR packaging regulation'"),
      days: int("Look-back in days, 1-60, default 30"), innovation_group: IG_ARG, scope: SCOPE_ARG, limit: int("1-50, default 15"),
    } } },
  { name: "pulse_by_innovation_group", title: "Pulse by Innovation Group", annotations: RO,
    description: "What is moving for each of SFR's thirteen Innovation Groups: number of stories in the last days (default 7) and the best few stories of each group.",
    inputSchema: { type: "object", properties: { days: int("Look-back in days, 1-60, default 7"), per_group: int("Stories per group, 0-10, default 3") } } },
  { name: "pulse_story", title: "Open a Pulse story", annotations: RO,
    description: "One story with every report on it (source, original title, link, date) and its link on the hub.",
    inputSchema: { type: "object", required: ["id"], properties: { id: str("Story id (16 hex characters) from another Pulse tool") } } },
];

async function runTool(name: string, a: Args) {
  switch (name) {
    case "pulse_latest": return await toolLatest(a);
    case "pulse_search": return await toolSearch(a);
    case "pulse_by_innovation_group": return await toolByIg(a);
    case "pulse_story": return await toolStory(clip(a.id, 40).toLowerCase());
  }
  throw new Error(`Unknown tool ${name}`);
}

async function handleRpc(msg: any, email: string) {
  const id = msg.id;
  const ok = (result: unknown) => ({ jsonrpc: "2.0", id, result });
  const fail = (code: number, message: string) => ({ jsonrpc: "2.0", id, error: { code, message } });
  const text = (t: string, isError = false) => ok({ content: [{ type: "text", text: t }], ...(isError ? { isError: true } : {}) });
  switch (msg.method) {
    case "initialize":
      return ok({ protocolVersion: msg.params?.protocolVersion ?? "2025-06-18", capabilities: { tools: { listChanged: false } },
        serverInfo: { name: "pulse", title: "Pulse (Swiss Food Research)", version: "1.0.0" }, instructions: INSTRUCTIONS });
    case "ping": return ok({});
    case "tools/list": return ok({ tools: TOOLS });
    case "tools/call": {
      const name = String(msg.params?.name ?? ""), args = msg.params?.arguments ?? {};
      if (!TOOLS.find((t) => t.name === name)) return fail(-32602, `Unknown tool ${name}`);
      const t = await take(email, name);
      if (t === "no_access") return text(`No access: ${email} may not (or no longer) read Pulse. Pulse is for Swiss Food Research staff and, while it is open to them, members. Reconnect with your work address.`, true);
      if (t === "limit") return text(`Daily limit reached: ${CAP} Pulse calls per member per day. It resets at midnight, Zurich time.`, true);
      try {
        return text(JSON.stringify(await runTool(name, typeof args === "object" && args ? args : {})));
      } catch (e) {
        console.error("pulse tool failed", name, (e as Error).message);
        await sql`update pulse.mcp_log set ok = false, error = ${clip((e as Error).message, 200)}
                  where id = (select max(id) from pulse.mcp_log where email = ${email} and tool = ${name})`;
        return text("Pulse could not answer this call. Try again in a moment.", true);
      }
    }
    default:
      if (typeof msg.method === "string" && msg.method.startsWith("notifications/")) return null;
      return fail(-32601, `Method not found: ${msg.method}`);
  }
}

async function mcp(req: Request) {
  const m = (req.headers.get("authorization") ?? "").match(/^Bearer\s+(.+)$/i);
  let email = "";
  try { if (!m) throw new Error("missing token"); email = (await verifyOwn(m[1], "access")).sub; }
  catch (e) {
    return json({ error: "unauthorized", reason: (e as Error).message }, 401,
      { ...CORS, "WWW-Authenticate": `Bearer resource_metadata="${BASE}/.well-known/oauth-protected-resource", scope="pulse"` });
  }
  let body: any;
  try { body = await req.json(); } catch { return json({ jsonrpc: "2.0", id: null, error: { code: -32700, message: "Parse error" } }, 400); }
  const msgs = Array.isArray(body) ? body.slice(0, 20) : [body];
  const out = [];
  for (const msg of msgs) { const r = await handleRpc(msg, email); if (r) out.push(r); }
  if (!out.length) return new Response(null, { status: 202, headers: CORS });
  return json(Array.isArray(body) ? out : out[0]);
}

// ------------------------------------------------------------------ router
Deno.serve(async (req: Request) => {
  const url = new URL(req.url);
  const path = url.pathname.replace(/^.*\/pulse-mcp/, "").replace(/\/$/, "") || "/";
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: path === "/approve" ? hubCors(req) : CORS });
  try {
    if (path.startsWith("/.well-known/oauth-protected-resource")) return json(prMetadata());
    if (path.startsWith("/.well-known/oauth-authorization-server") || path.startsWith("/.well-known/openid-configuration")) return json(asMetadata());
    if (path === "/register" && req.method === "POST") return await register(req);
    if (path === "/authorize" && req.method === "GET") return await authorize(url);
    if (path === "/approve" && req.method === "POST") return await approve(req);
    if (path === "/token" && req.method === "POST") return await token(req);
    if (path === "/" || path === "/mcp") {
      if (req.method === "POST") return await mcp(req);
      if (req.method === "DELETE") return new Response(null, { status: 204, headers: CORS });
      if (req.method === "GET" && !(req.headers.get("accept") ?? "").includes("text/event-stream"))
        return redirect(`${HUB}/connect/pulse/`);
      return json({ error: "use POST" }, 405, { ...CORS, Allow: "POST" });
    }
    return json({ error: "not found" }, 404);
  } catch (e) {
    console.error("pulse-mcp error", (e as Error).message);
    return json({ error: "server_error" }, 500);
  }
});
