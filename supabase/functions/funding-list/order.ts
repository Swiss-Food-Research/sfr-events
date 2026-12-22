// The parts of the sale that need no database or network, so that tests can run them.

export type Order = { email: string; name: string; company: string };

const text = (v: unknown, max: number) =>
  typeof v === "string" ? v.replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, max) : "";

/** The order form, checked. Returns the name of the first wrong field instead of an order. */
export function readOrder(body: Record<string, unknown>): Order | string {
  const email = text(body.email, 200).toLowerCase();
  if (!/^[^\s@<>"',;]+@[^\s@<>"',;]+\.[a-z]{2,}$/.test(email)) return "email";
  if (text(body.email_repeat, 200).toLowerCase() !== email) return "email_repeat";
  const name = text(body.name, 100), company = text(body.company, 100);
  if (name.length < 2) return "name";
  if (company.length < 2) return "company";
  if (body.terms !== true) return "terms";
  return { email, name, company };
}

/** Order number the buyer sends along in TWINT. No letters or digits that look alike (0/O, 1/I/L). */
export function newReference(): string {
  const set = "23456789ABCDEFGHJKMNPQRSTUVWXYZ";       // 31 characters; bytes from 248 up are drawn again
  let out = "";
  while (out.length < 6) {
    const b = crypto.getRandomValues(new Uint8Array(1))[0];
    if (b < 248) out += set[b % 31];
  }
  return "FL-" + out;
}

/** The TWINT payment link with purpose and amount filled in (TWINT, "Instructions on how to personalise a paylink"). */
export function payLink(link: string, reference: string, rappen: number): string {
  const amount = rappen % 100 ? (rappen / 100).toFixed(2) : String(rappen / 100);
  return `${link}${link.includes("?") ? "&" : "?"}trxInfo=${encodeURIComponent(reference)}&amount=${amount}`;
}

/** 9000 -> "CHF 90", 4950 -> "CHF 49.50" */
export function chf(rappen: number): string {
  return "CHF " + (rappen % 100 ? (rappen / 100).toFixed(2) : String(rappen / 100));
}

/** VAT contained in a price that includes it, in rappen. */
export function vatIncluded(rappen: number, percent: number): number {
  return Math.round(rappen - rappen / (1 + percent / 100));
}
