// Funding list: sells access to the list of funding programmes and serves it to buyers and members.
//
//   GET  ?path=/offer     price, months and number of open programmes (public)
//   POST ?path=/order     {email, email_repeat, name, company, terms} -> {link, reference}: TWINT payment link
//   GET  ?path=/list      the programmes; needs a sign-in as buyer, member or staff
//   GET  ?path=/orders    the orders; staff only
//   POST ?path=/confirm   {id} payment found in TWINT: opens the access and emails the receipt; staff only
//   POST ?path=/revoke    {id} payment refunded: closes the access; staff only
//
// A TWINT payment link does not report payments to the website, so only staff can open an access.
// Deploy with verify_jwt off, like the hub's other functions: it checks the session itself.
//
// Secrets: MS_* as in send-email, for the confirmation email.

import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2.120.1";
import postgres from "npm:postgres@3.4.5";
import { chf, newReference, payLink, readOrder, vatIncluded } from "./order.ts";

const env = (k: string) => Deno.env.get(k) ?? "";
const sql = postgres(env("SUPABASE_DB_URL"), { max: 3, prepare: false });
const auth = createClient(env("SUPABASE_URL"), env("SUPABASE_ANON_KEY"));

const ORIGINS = (Deno.env.get("ALLOWED_ORIGINS") ??
  "https://www.swissfoodresearch.ch,https://hub.swissfoodresearch.ch,https://swiss-food-research.github.io,http://localhost:8000")
  .split(",").map((s) => s.trim());
const PAGE = "https://www.swissfoodresearch.ch/funding-list/";
const FROM = Deno.env.get("MAIL_FROM") ?? "contact@swissfoodresearch.ch";
const VAT_NUMBER = "CHE-371.512.462 MWST";

type Row = Record<string, unknown>;

function json(req: Request, status: number, body: unknown): Response {
  const origin = req.headers.get("origin") ?? "";
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Access-Control-Allow-Origin": ORIGINS.includes(origin) ? origin : ORIGINS[0],
      "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Vary": "Origin", "Content-Type": "application/json", "Cache-Control": "no-store",
    },
  });
}

// the same rule as in the knowledge function: a fixed deadline that has passed is no longer open
const OPEN = () => sql`active and not coalesce(deadline_type = 'fixed deadline' and deadline < current_date, false)`;

async function offer(req: Request) {
  const [o] = await sql`select enabled, price_rappen, months, vat_percent::float8 vat_percent,
                        (select count(*) from knowledge.instrument where ${OPEN()})::int programmes from funding.offer`;
  return json(req, 200, { ...o, price: chf(o.price_rappen) });
}

async function order(req: Request) {
  const raw = await req.text();
  if (raw.length > 4000) return json(req, 413, { detail: "size" });
  let body: Record<string, unknown>;
  try { body = JSON.parse(raw) ?? {}; } catch { return json(req, 400, { detail: "json" }); }
  if (body.website) return json(req, 422, { detail: "form" });      // hidden field: only bots fill it in
  const o = readOrder(body);
  if (typeof o === "string") return json(req, 422, { detail: "field", field: o });

  const [f] = await sql`select * from funding.offer`;
  if (!f?.enabled) return json(req, 409, { detail: "closed" });
  // the buyer agreed to the price on the page; if it has changed since, show the new one first
  if (Number(body.price_rappen) !== f.price_rappen) return json(req, 409, { detail: "price" });
  const [m] = await sql`select knowledge.can_read(${o.email}) ok`;
  if (m.ok) return json(req, 409, { detail: "member" });
  const [n] = await sql`select count(*) filter (where email = ${o.email})::int mine, count(*)::int total
                        from funding.purchase where created_at > now() - interval '1 hour'`;
  if (n.mine >= 5 || n.total >= 60) return json(req, 429, { detail: "busy" });

  const reference = newReference();
  await sql`insert into funding.purchase (reference, email, name, company, amount_rappen, vat_percent, months)
    values (${reference}, ${o.email}, ${o.name}, ${o.company}, ${f.price_rappen}, ${f.vat_percent}, ${f.months})`;
  return json(req, 200, { reference, link: payLink(f.paylink, reference, f.price_rappen) });
}

async function signedInEmail(req: Request): Promise<string | null> {
  const jwt = (req.headers.get("authorization") ?? "").replace(/^Bearer\s+/i, "");
  if (!jwt) return null;
  const { data, error } = await auth.auth.getUser(jwt);
  if (error || !data.user?.email || !data.user.email_confirmed_at) return null;
  return data.user.email.toLowerCase();
}

async function staffRoute(req: Request, route: string) {
  const email = await signedInEmail(req);
  if (!email) return json(req, 401, { detail: "sign_in" });
  const [s] = await sql`select events.is_staff_email(${email}) ok`;
  if (!s.ok) return json(req, 403, { detail: "staff_only" });

  if (route === "GET /orders") {
    const rows = await sql`select id, reference, name, company, email, amount_rappen, status, created_at, paid_at,
        to_char(access_until, 'YYYY-MM-DD') access_until, mailed_at is not null mailed
      from funding.purchase order by (status = 'pending') desc, created_at desc limit 300`;
    return json(req, 200, rows.map((r: Row) => ({ ...r, price: chf(r.amount_rappen as number) })));
  }
  const id = String((await req.json().catch(() => null))?.id ?? "");
  if (!/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id)) return json(req, 422, { detail: "id" });
  if (route === "POST /revoke") {
    await sql`select funding.revoke(${id}, ${email})`;
    return json(req, 200, { ok: true });
  }
  await sql`select * from funding.confirm(${id}, ${email})`;
  const [o] = await sql`select *, to_char(access_from at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') from_text,
                        to_char(access_until at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') until_text,
                        to_char(paid_at at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') paid_text
                        from funding.purchase where id = ${id}`;
  if (o?.status !== "paid") return json(req, 409, { detail: "not_pending" });
  if (!o.mailed_at) {
    // the access is open either way; staff see that the email failed and can confirm again to resend it
    try {
      await confirmation(o);
      await sql`update funding.purchase set mailed_at = now() where id = ${id}`;
    } catch (e) {
      console.error("confirmation email failed", o.reference, (e as Error).message);
      return json(req, 200, { ok: true, mailed: false });
    }
  }
  return json(req, 200, { ok: true, mailed: true });
}

const esc = (s: unknown) =>
  String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

async function confirmation(o: Row) {
  const t = await fetch(`https://login.microsoftonline.com/${env("MS_TENANT_ID")}/oauth2/v2.0/token`, {
    method: "POST",
    body: new URLSearchParams({ client_id: env("MS_CLIENT_ID"), client_secret: env("MS_CLIENT_SECRET"),
      scope: "https://graph.microsoft.com/.default", grant_type: "client_credentials" }),
  });
  const token = (await t.json()).access_token;
  if (!token) throw new Error(`token ${t.status}`);
  const amount = o.amount_rappen as number, vat = Number(o.vat_percent);
  const row = (k: string, v: unknown) =>
    `<tr><td style="padding:4px 16px 4px 0;color:#4A5568;">${k}</td><td style="padding:4px 0;">${esc(v)}</td></tr>`;
  const content = `<div style="font-family:'Funnel Sans',Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#0A0E1F;max-width:560px;">
<p>Hello ${esc(o.name)},</p>
<p>Thank you for your payment. Your access to the funding list runs until ${esc(o.until_text)}.</p>
<p><a href="${PAGE}" style="color:#1F3F6E;font-weight:700;">Open the funding list</a> and sign in with this email address (${esc(o.email)}). We send you a sign-in link; there is no password.</p>
<table role="presentation" cellpadding="0" cellspacing="0" style="font-size:14px;margin:24px 0;">
${row("Receipt", o.reference)}${row("Customer", o.company)}${row("Paid with", `TWINT, confirmed on ${o.paid_text}`)}
${row("Service", `Funding list, ${o.from_text} to ${o.until_text}`)}
${row("Total", chf(amount))}${row("VAT included", `${vat}%, CHF ${(vatIncluded(amount, vat) / 100).toFixed(2)}`)}
</table>
<p style="font-size:13px;color:#4A5568;">Swiss Food Research, Technoparkstrasse 1, 8005 Zürich, ${VAT_NUMBER}<br>Questions: ${FROM}</p></div>`;
  const r = await fetch(`https://graph.microsoft.com/v1.0/users/${encodeURIComponent(FROM)}/sendMail`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ message: { subject: "Your access to the Swiss Food Research funding list",
      body: { contentType: "HTML", content }, toRecipients: [{ emailAddress: { address: o.email } }] } }),
  });
  if (r.status !== 202) throw new Error(`sendMail ${r.status}`);
}

async function list(req: Request) {
  const email = await signedInEmail(req);
  if (!email) return json(req, 401, { detail: "sign_in" });
  const [a] = await sql`select knowledge.can_read(${email}) member, funding.has_access(${email}) buyer,
    (select to_char(max(access_until), 'YYYY-MM-DD') from funding.purchase
      where email = ${email} and status = 'paid') access_until`;
  if (!a.member && !a.buyer) return json(req, 403, { detail: "no_access" });
  const programmes = await sql`
    select name, funder, stage, link, max_funding_chf, project_topic, location, status, check_year, funding_type,
           deadline_type, to_char(opens_on, 'YYYY-MM-DD') opens_on, to_char(deadline, 'YYYY-MM-DD') deadline,
           to_char(verified_on, 'YYYY-MM-DD') verified_on
    from knowledge.instrument where ${OPEN()} order by name`;
  return json(req, 200, { access_until: a.member ? null : a.access_until, programmes });
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return json(req, 200, {});
  const route = `${req.method} ${new URL(req.url).searchParams.get("path") ?? ""}`;
  try {
    if (route === "GET /offer") return await offer(req);
    if (route === "POST /order") return await order(req);
    if (route === "GET /list") return await list(req);
    if (["GET /orders", "POST /confirm", "POST /revoke"].includes(route)) return await staffRoute(req, route);
    return json(req, 404, { detail: "not_found" });
  } catch (e) {
    console.error("funding-list error", route, (e as Error).message);
    return json(req, 500, { detail: "server" });
  }
});
