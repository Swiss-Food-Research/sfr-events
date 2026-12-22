// The parts of the sale that need no database or network, so that tests can run them.

export type Order = { name: string; company: string };

const text = (v: unknown, max: number) =>
  typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, max) : "";

/** The order form, checked. Returns the name of the first wrong field instead of an order. */
export function readOrder(body: Record<string, unknown>): Order | string {
  const name = text(body.name, 100), company = text(body.company, 100);
  if (name.length < 2) return "name";
  if (company.length < 2) return "company";
  if (body.terms !== true) return "terms";
  return { name, company };
}

/** Order number, sent to Payrexx and printed on the receipt. No letters or digits that look alike (0/O, 1/I/L). */
export function newReference(): string {
  const set = "23456789ABCDEFGHJKMNPQRSTUVWXYZ";       // 31 characters; bytes from 248 up are drawn again
  let out = "";
  while (out.length < 6) {
    const b = crypto.getRandomValues(new Uint8Array(1))[0];
    if (b < 248) out += set[b % 31];
  }
  return "FL-" + out;
}

/** Payrexx signs the raw body: X-Webhook-Signature is the hex HMAC-SHA256 with the webhook's signing key. */
export async function signatureValid(raw: Uint8Array, signature: string, key: string): Promise<boolean> {
  if (!key || !/^[0-9a-f]{64}$/i.test(signature)) return false;
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(key),
    { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
  const sent = Uint8Array.from(signature.match(/../g)!, (h) => parseInt(h, 16));
  return await crypto.subtle.verify("HMAC", k, sent, raw as BufferSource);
}

export type Payment = { action: "confirm" | "revoke" | "ignore"; reference: string; amount: number; transaction: string };

/** What a (signed) Payrexx message means for an order. A test payment counts only when allowTest is set. */
export function readPayment(body: unknown, allowTest: boolean): Payment {
  const t = ((body as Record<string, unknown>)?.transaction ?? {}) as Record<string, unknown>;
  const invoice = (t.invoice ?? {}) as Record<string, unknown>;
  const p: Payment = { action: "ignore", reference: String(t.referenceId || invoice.referenceId || ""),
    amount: Number(t.amount), transaction: String(t.uuid ?? t.id ?? "") };
  if (!/^FL-[0-9A-Z]{6}$/.test(p.reference) || !Number.isInteger(p.amount)) return p;
  if (String(t.mode ?? "").toUpperCase() !== "LIVE" && !allowTest) return p;
  const currency = invoice.currency ?? t.currency;
  if (t.status === "confirmed" && (!currency || currency === "CHF")) p.action = "confirm";
  if (t.status === "refunded" || t.status === "chargeback") p.action = "revoke";
  return p;
}

/** 9000 -> "CHF 90", 4950 -> "CHF 49.50" */
export function chf(rappen: number): string {
  return "CHF " + (rappen % 100 ? (rappen / 100).toFixed(2) : String(rappen / 100));
}

/** VAT contained in a price that includes it, in rappen. */
export function vatIncluded(rappen: number, percent: number): number {
  return Math.round(rappen - rappen / (1 + percent / 100));
}
