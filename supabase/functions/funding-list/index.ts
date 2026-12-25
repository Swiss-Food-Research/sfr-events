// Sells access to the funding schemes in Radicle's Funding Finder. The schemes themselves come from the function
// knowledge, which asks funding.may_read.
//
//   GET  ?path=/offer     price, months and number of open programmes (public); with a sign-in also its access:
//                         'member' (included), 'buyer' (with access_until) or 'none', and the state of its last order.
//                         A start-up member with an annual fee of up to CHF 150 has to buy too (funding.must_buy)
//   POST ?path=/order     {name, company, terms, price_rappen, phone} -> {qr, code} for the TWINT app, or on a phone
//                         {link}: TWINT's payment page; needs a sign-in
//   GET  ?path=/orders    the orders; staff only
//   POST ?path=/confirm   {id} opens an access by hand and emails the receipt; staff only
//   POST ?path=/revoke    {id} closes an access; staff only
//
// Access never opens because a buyer returns from the payment page. The function asks TWINT, confirms an approved payment
// (only then does money move) and opens the access. It asks in the background after an order, and whenever the buyer's
// browser asks for /offer, so a payment is settled even if one of the two stops.
// Deploy with verify_jwt off: /offer is public, and the other routes check the session themselves.
//
// Secrets: TWINT_STORE_UUID, TWINT_CERT (the .p12 file, base64), TWINT_CERT_PASSWORD; TWINT_ENV=testing uses TWINT's test
// service, where payments cost nothing. MS_* as in send-email, for the confirmation email.

import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2.120.1";
import postgres from "npm:postgres@3.4.5";
import { openCertificate } from "./certificate.ts";
import { chf, newReference, readOrder, vatIncluded } from "./order.ts";
import { HOSTS, sender, Twint } from "./twint.ts";

declare const EdgeRuntime: { waitUntil(p: Promise<unknown>): void };

const env = (k: string) => Deno.env.get(k) ?? "";
const sql = postgres(env("SUPABASE_DB_URL"), { max: 3, prepare: false });
const auth = createClient(env("SUPABASE_URL"), env("SUPABASE_ANON_KEY"));

const ORIGINS = (Deno.env.get("ALLOWED_ORIGINS") ??
  "https://www.swissfoodresearch.ch,https://hub.swissfoodresearch.ch,https://swiss-food-research.github.io,http://localhost:8000")
  .split(",").map((s) => s.trim());
const PAGE = "https://www.swissfoodresearch.ch/knowledge/";
const FROM = Deno.env.get("MAIL_FROM") ?? "contact@swissfoodresearch.ch";
const VAT_NUMBER = "CHE-371.512.462 MWST";

type Row = Record<string, unknown>;

// opened on first use, so that /offer works before the secrets are set
let shop: { twint: Twint; until: Date } | null = null;
function twintShop() {
  if (!shop) {
    const c = openCertificate(env("TWINT_CERT"), env("TWINT_CERT_PASSWORD"));
    const host = env("TWINT_ENV") === "testing" ? HOSTS.testing : HOSTS.production;
    shop = { twint: new Twint(env("TWINT_STORE_UUID"), sender(host, c.cert, c.key)), until: c.until };
  }
  return shop;
}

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
  const email = await signedInEmail(req);
  if (!email) return json(req, 200, { ...o, price: chf(o.price_rappen) });
  let access: Row = await accessOf(email), payment = null;
  if (access.access === "none") {
    for (const p of await pendingOf(email)) await settle(p);
    access = await accessOf(email);
    [{ payment }] = await sql`select (select status from funding.purchase where email = ${email}
                                      order by created_at desc limit 1) payment`;
  }
  return json(req, 200, { ...o, price: chf(o.price_rappen), ...access, payment });
}

async function accessOf(email: string) {
  const [a] = await sql`select knowledge.can_read(${email}) and not funding.must_buy(${email}) member, funding.has_access(${email}) buyer,
    (select to_char(max(access_until) at time zone 'Europe/Zurich', 'YYYY-MM-DD') from funding.purchase
      where email = ${email} and status = 'paid') access_until`;
  return a.member ? { access: "member" } : a.buyer ? { access: "buyer", access_until: a.access_until } : { access: "none" };
}

async function order(req: Request) {
  const email = await signedInEmail(req);
  if (!email) return json(req, 401, { detail: "sign_in" });
  const raw = await req.text();
  if (raw.length > 4000) return json(req, 413, { detail: "size" });
  let body: Record<string, unknown>;
  try { body = JSON.parse(raw) ?? {}; } catch { return json(req, 400, { detail: "json" }); }
  const o = readOrder(body);
  if (typeof o === "string") return json(req, 422, { detail: "field", field: o });

  const [f] = await sql`select * from funding.offer`;
  if (!f?.enabled) return json(req, 409, { detail: "closed" });
  // the buyer agreed to the price on the page; if it has changed since, show the new one first
  if (Number(body.price_rappen) !== f.price_rappen) return json(req, 409, { detail: "price" });
  if ((await accessOf(email)).access !== "none") return json(req, 409, { detail: "open" });
  const [n] = await sql`select count(*) filter (where email = ${email})::int mine, count(*)::int total
                        from funding.purchase where created_at > now() - interval '1 hour'`;
  if (n.mine >= 5 || n.total >= 60) return json(req, 429, { detail: "busy" });

  // an earlier order that is still open: settle or cancel it, so that nobody pays twice
  for (const p of await pendingOf(email)) {
    let state = await settle(p);
    if (state === "open") {
      try {
        await twintShop().twint.cancel(p.transaction_id as string);
        await sql`update funding.purchase set status = 'failed' where id = ${p.id as string} and status = 'pending'`;
        state = "failed";
      } catch (e) { console.error("cancel failed", p.reference, (e as Error).message); }
    }
    if (state === "paid") return json(req, 409, { detail: "open" });
    if (state !== "failed") return json(req, 409, { detail: "pending" });
  }

  const reference = newReference();
  const [p] = await sql`insert into funding.purchase (reference, email, name, company, amount_rappen, vat_percent, months)
    values (${reference}, ${email}, ${o.name}, ${o.company}, ${f.price_rappen}, ${f.vat_percent}, ${f.months}) returning *`;
  const phone = body.phone === true;
  let started;
  try {
    started = await twintShop().twint.start(reference, f.price_rappen, phone);
    await sql`update funding.purchase set transaction_id = ${started.uuid} where id = ${p.id}`;
  } catch (e) {
    console.error("twint start failed", reference, (e as Error).message);
    await sql`update funding.purchase set status = 'failed' where id = ${p.id}`;
    return json(req, 502, { detail: "provider" });
  }
  EdgeRuntime.waitUntil(follow({ ...p, transaction_id: started.uuid }));
  if (!phone) return json(req, 200, { qr: started.qr, code: started.code });
  const link = new URL(started.link);
  link.searchParams.set("redirectURL", `${PAGE}?payment=done`);
  link.searchParams.set("cancelOrderCallbackURL", `${PAGE}?payment=cancelled`);
  return json(req, 200, { link: link.href });
}

const pendingOf = (email: string) => sql`select * from funding.purchase
  where email = ${email} and status = 'pending' and transaction_id is not null and created_at > now() - interval '2 days'
  order by created_at`;

/** Asks TWINT about a pending order and acts on the answer: confirm an approved payment, open the access of a paid one.
 *  Safe to run twice at once: TWINT confirms once, and the database opens once. 'unknown' when TWINT did not answer. */
async function settle(p: Row): Promise<"open" | "paid" | "failed" | "unknown"> {
  const uuid = p.transaction_id as string, due = p.amount_rappen as number;
  try {
    const { twint } = twintShop();
    let t = await twint.monitor(uuid);
    if (t.reference !== p.reference || t.rappen !== due) throw new Error("order and payment differ");
    if (t.state === "approved") t = await twint.confirm(uuid, due);
    if (t.state === "paid") {
      await sql`select funding.confirm_payment(${p.reference as string}, ${due}, ${uuid})`;
      await sendReceipt(p.id as string);
      return "paid";
    }
    if (t.state === "failed") {
      await sql`update funding.purchase set status = 'failed' where id = ${p.id as string} and status = 'pending'`;
      return "failed";
    }
    return "open";
  } catch (e) {
    console.error("settle failed", p.reference, (e as Error).message);
    return "unknown";
  }
}

/** Follows an order in the background. On a phone nobody else does while the buyer is in the TWINT app. */
async function follow(p: Row) {
  for (const stop = Date.now() + 6 * 60000; Date.now() < stop;) {
    await new Promise((r) => setTimeout(r, 2000));
    const [now] = await sql`select status from funding.purchase where id = ${p.id as string}`;
    if (now?.status !== "pending") return;
    if (["paid", "failed"].includes(await settle(p))) return;
  }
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
    let certificate_until = null;
    try { certificate_until = twintShop().until; } catch (e) { console.error("certificate", (e as Error).message); }
    return json(req, 200, { certificate_until, orders: rows.map((r: Row) => ({ ...r, price: chf(r.amount_rappen as number) })) });
  }
  const id = String((await req.json().catch(() => null))?.id ?? "");
  if (!/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id)) return json(req, 422, { detail: "id" });
  if (route === "POST /revoke") {
    await sql`select funding.revoke(${id}, ${email})`;
    return json(req, 200, { ok: true });
  }
  await sql`select * from funding.confirm(${id}, ${email})`;
  const [o] = await sql`select status from funding.purchase where id = ${id}`;
  if (o?.status !== "paid") return json(req, 409, { detail: "not_pending" });
  return json(req, 200, { ok: true, mailed: await sendReceipt(id) });
}

/** Emails the receipt once. A failure closes nothing: staff see it in the orders table and can send it again.
 *  mailed_at is claimed before sending, because the background and the browser can settle at the same time. */
async function sendReceipt(id: string): Promise<boolean> {
  const claimed = await sql`update funding.purchase set mailed_at = now()
    where id = ${id} and status = 'paid' and mailed_at is null returning id`;
  if (!claimed.length) return true;
  const [o] = await sql`select *, to_char(access_from at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') from_text,
                        to_char(access_until at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') until_text,
                        to_char(paid_at at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') paid_text
                        from funding.purchase where id = ${id}`;
  try {
    await confirmation(o);
    return true;
  } catch (e) {
    await sql`update funding.purchase set mailed_at = null where id = ${id}`;
    console.error("confirmation email failed", o.reference, (e as Error).message);
    return false;
  }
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
<p>Thank you for your payment. Your access to the funding schemes runs until ${esc(o.until_text)}.</p>
<p><a href="${PAGE}#/funding-finder" style="color:#1F3F6E;font-weight:700;">Open the Funding Finder</a> and sign in with ${esc(o.email)}. There is no password.</p>
<table role="presentation" cellpadding="0" cellspacing="0" style="font-size:14px;margin:24px 0;">
${row("Receipt", o.reference)}${row("Customer", o.company)}${row("Paid with", `TWINT on ${o.paid_text}`)}
${row("Service", `Funding schemes, ${o.from_text} to ${o.until_text}`)}
${row("Total", chf(amount))}${row("VAT included", `${vat}%, CHF ${(vatIncluded(amount, vat) / 100).toFixed(2)}`)}
</table>
<p style="font-size:13px;color:#4A5568;">Swiss Food Research, Technoparkstrasse 1, 8005 Zürich, ${VAT_NUMBER}<br>Questions: ${FROM}</p></div>`;
  const r = await fetch(`https://graph.microsoft.com/v1.0/users/${encodeURIComponent(FROM)}/sendMail`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ message: { subject: "Your access to the Swiss Food Research funding schemes",
      body: { contentType: "HTML", content }, toRecipients: [{ emailAddress: { address: o.email } }] } }),
  });
  if (r.status !== 202) throw new Error(`sendMail ${r.status}`);
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return json(req, 200, {});
  const route = `${req.method} ${new URL(req.url).searchParams.get("path") ?? ""}`;
  try {
    if (route === "GET /offer") return await offer(req);
    if (route === "POST /order") return await order(req);
    if (["GET /orders", "POST /confirm", "POST /revoke"].includes(route)) return await staffRoute(req, route);
    return json(req, 404, { detail: "not_found" });
  } catch (e) {
    console.error("funding-list error", route, (e as Error).message);
    return json(req, 500, { detail: "server" });
  }
});
