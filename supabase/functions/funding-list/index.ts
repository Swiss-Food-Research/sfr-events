// Sells access to the funding schemes in Radicle's Funding Finder. The schemes themselves come from the function
// knowledge, which asks funding.has_access.
//
//   GET  ?path=/offer     price, months and number of open programmes (public); with a sign-in also its access:
//                         'member', 'buyer' (with access_until) or 'none'
//   POST ?path=/order     {name, company, terms, price_rappen} -> {link}: Payrexx payment page; needs a sign-in
//   POST ?path=/webhook   message from Payrexx about a payment, signed: opens or closes the access
//   GET  ?path=/orders    the orders; staff only
//   POST ?path=/confirm   {id} opens an access by hand and emails the receipt; staff only
//   POST ?path=/revoke    {id} closes an access; staff only
//
// Access never opens because a buyer returns from the payment page, only through the signed message or staff.
// Deploy with verify_jwt off: Payrexx sends no Supabase token, and the other routes check the session themselves.
//
// Secrets: PAYREXX_INSTANCE, PAYREXX_API_KEY, PAYREXX_WEBHOOK_KEY (signing key of the webhook);
// PAYREXX_ALLOW_TEST=1 accepts test payments, for a trial before the start only.
// MS_* as in send-email, for the confirmation email.

import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2.120.1";
import postgres from "npm:postgres@3.4.5";
import {
  chf, newReference, readOrder, readPayment, signatureValid, vatIncluded,
} from "./order.ts";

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
  const access = email ? await accessOf(email) : {};
  return json(req, 200, { ...o, price: chf(o.price_rappen), ...access });
}

async function accessOf(email: string) {
  const [a] = await sql`select knowledge.can_read(${email}) member, funding.has_access(${email}) buyer,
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

  const reference = newReference();
  await sql`insert into funding.purchase (reference, email, name, company, amount_rappen, vat_percent, months)
    values (${reference}, ${email}, ${o.name}, ${o.company}, ${f.price_rappen}, ${f.vat_percent}, ${f.months})`;
  const r = await fetch(`https://api.payrexx.com/v1.19/Gateway/?instance=${encodeURIComponent(env("PAYREXX_INSTANCE"))}`, {
    method: "POST",
    headers: { "X-API-KEY": env("PAYREXX_API_KEY"), "Content-Type": "application/json" },
    body: JSON.stringify({
      amount: f.price_rappen, currency: "CHF", vatRate: Number(f.vat_percent), pm: ["twint"], referenceId: reference,
      purpose: `Swiss Food Research funding schemes, ${f.months} months`, buttonText: "Pay",
      successMessage: "Thank you. Your access to the funding schemes is open.",
      fields: { email: { value: email }, company: { value: o.company } },
      successRedirectUrl: `${PAGE}?payment=done`, failedRedirectUrl: `${PAGE}?payment=failed`,
      cancelRedirectUrl: `${PAGE}?payment=cancelled`, language: "en", validity: 60, skipResultPage: true,
    }),
  });
  const link = (await r.json().catch(() => null))?.data?.[0]?.link;
  if (!r.ok || !/^https:\/\//.test(link ?? "")) {
    console.error("payrexx gateway failed", r.status);
    return json(req, 502, { detail: "provider" });
  }
  return json(req, 200, { link });
}

async function webhook(req: Request) {
  const raw = new Uint8Array(await req.arrayBuffer());
  if (!await signatureValid(raw, req.headers.get("x-webhook-signature") ?? "", env("PAYREXX_WEBHOOK_KEY"))) {
    return json(req, 401, { detail: "signature" });
  }
  let body: unknown;
  try { body = JSON.parse(new TextDecoder().decode(raw)); } catch { return json(req, 400, { detail: "json" }); }
  const p = readPayment(body, env("PAYREXX_ALLOW_TEST") === "1");
  if (p.action === "revoke") await sql`select funding.revoke_payment(${p.reference})`;
  if (p.action === "confirm") {
    await sql`select funding.confirm_payment(${p.reference}, ${p.amount}, ${p.transaction})`;
    const [o] = await sql`select id, status from funding.purchase where reference = ${p.reference}`;
    if (o?.status === "paid") await sendReceipt(o.id);
    else console.error("payment without a matching open order", p.reference, p.amount);
  }
  return json(req, 200, { ok: true });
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
  const [o] = await sql`select status from funding.purchase where id = ${id}`;
  if (o?.status !== "paid") return json(req, 409, { detail: "not_pending" });
  return json(req, 200, { ok: true, mailed: await sendReceipt(id) });
}

/** Emails the receipt once. A failure closes nothing: staff see it in the orders table and can send it again. */
async function sendReceipt(id: string): Promise<boolean> {
  const [o] = await sql`select *, to_char(access_from at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') from_text,
                        to_char(access_until at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') until_text,
                        to_char(paid_at at time zone 'Europe/Zurich', 'FMDD FMMonth YYYY') paid_text
                        from funding.purchase where id = ${id}`;
  if (o.mailed_at) return true;
  try {
    await confirmation(o);
    await sql`update funding.purchase set mailed_at = now() where id = ${id}`;
    return true;
  } catch (e) {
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
    if (route === "POST /webhook") return await webhook(req);
    if (["GET /orders", "POST /confirm", "POST /revoke"].includes(route)) return await staffRoute(req, route);
    return json(req, 404, { detail: "not_found" });
  } catch (e) {
    console.error("funding-list error", route, (e as Error).message);
    return json(req, 500, { detail: "server" });      // Payrexx repeats a message that was not accepted
  }
});
