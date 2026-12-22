// TWINT, spoken directly: the few calls a sale needs, after TWINT's own PHP kit (packagist.org/packages/twint-ag/sdk,
// MIT licence), version 10 of its merchant service. SOAP over HTTPS with the shop's client certificate.
//
// A payment: start -> the buyer approves it in the TWINT app -> state "approved" -> confirm -> "paid". Money moves only
// with our confirm. TWINT ends an order that nobody approves or confirms.

export type Send = (action: string, envelope: string) => Promise<{ status: number; body: string }>;
export type State = "open" | "approved" | "paid" | "failed";
export type Payment = { state: State; uuid: string; reference: string; rappen: number; reason: string };

const NS = (kind: string) => `http://service.twint.ch/${kind}/types/v10`;
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

const xml = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const plain = (s: string) =>
  s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, "&");

/** Text of the first element with this name that holds text, whatever its prefix. */
export function field(body: string, name: string): string {
  const m = new RegExp(`<(?:[\\w.-]+:)?${name}(?:\\s[^>]*)?>([^<]+)</`).exec(body);
  return m ? plain(m[1]).trim() : "";
}

const amount = (rappen: number) =>
  `<b:Amount>${(rappen / 100).toFixed(2)}</b:Amount><b:Currency>CHF</b:Currency>`;

export class Twint {
  #enrolled: Promise<unknown> | null = null;
  #store: string;
  #send: Send;

  constructor(store: string, send: Send) {
    if (!UUID.test(store)) throw new Error("TWINT_STORE_UUID is not a UUID");
    this.#store = store;
    this.#send = send;
  }

  async #call(operation: string, content: string): Promise<string> {
    const { status, body } = await this.#send(operation, `<?xml version="1.0" encoding="UTF-8"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" xmlns:h="${NS("header")}" xmlns:m="${NS("merchant")}" xmlns:b="${NS("base")}">
<s:Header><h:RequestHeaderElement><h:MessageId>${crypto.randomUUID()}</h:MessageId><h:ClientSoftwareName>Swiss Food Research website</h:ClientSoftwareName><h:ClientSoftwareVersion>1.0</h:ClientSoftwareVersion></h:RequestHeaderElement></s:Header>
<s:Body><m:${operation}RequestElement>${content}</m:${operation}RequestElement></s:Body></s:Envelope>`);
    if (status !== 200 || !body.includes(`${operation}ResponseElement`)) {
      throw new Error(`twint ${operation} ${status} ${field(body, "faultstring") || field(body, "Text")}`.slice(0, 300));
    }
    return body;
  }

  get #merchant() {
    return `<m:MerchantInformation><b:MerchantUuid>${this.#store}</b:MerchantUuid><b:CashRegisterId>Web-${this.#store}</b:CashRegisterId></m:MerchantInformation>`;
  }

  /** TWINT wants to know a "cash register" before its first order; repeating it does no harm. */
  async #ready() {
    this.#enrolled ??= this.#call("EnrollCashRegister", `${this.#merchant}<m:CashRegisterType>EPOS</m:CashRegisterType>`);
    try { await this.#enrolled; } catch (e) { this.#enrolled = null; throw e; }
  }

  /** Starts a payment. hosted: a page at TWINT that opens the app on a phone; otherwise a QR code and a number. */
  async start(reference: string, rappen: number, hosted: boolean): Promise<{ uuid: string; link: string; qr: string; code: string }> {
    await this.#ready();
    const body = await this.#call("StartOrder", `${this.#merchant}<m:Order type="PAYMENT_IMMEDIATE" confirmationNeeded="true">` +
      `<m:PostingType>GOODS</m:PostingType><m:RequestedAmount>${amount(rappen)}</m:RequestedAmount>` +
      `<m:MerchantTransactionReference>${xml(reference)}</m:MerchantTransactionReference></m:Order>` +
      `<m:UnidentifiedCustomer>true</m:UnidentifiedCustomer>` +
      (hosted ? `<m:PaymentLayerRendering>PAYMENT_PAGE</m:PaymentLayerRendering>` : `<m:QRCodeRendering>true</m:QRCodeRendering>`));
    const r = { uuid: field(body, "OrderUuid"), link: field(body, "TwintURL"), qr: field(body, "QRCode").replace(/\s+/g, ""),
      code: field(body, "Token") };
    const good = UUID.test(r.uuid) && (hosted ? isTwintPage(r.link)
      : /^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(r.qr) && /^\d+$/.test(r.code));
    if (!good) throw new Error("twint StartOrder: answer not understood");
    return r;
  }

  async monitor(uuid: string): Promise<Payment> {
    await this.#ready();
    return readPayment(await this.#call("MonitorOrder",
      `${this.#merchant}<m:OrderUuid>${xml(uuid)}</m:OrderUuid><m:WaitForResponse>false</m:WaitForResponse>`));
  }

  async confirm(uuid: string, rappen: number): Promise<Payment> {
    await this.#ready();
    return readPayment(await this.#call("ConfirmOrder", `${this.#merchant}<m:OrderUuid>${xml(uuid)}</m:OrderUuid>` +
      `<m:RequestedAmount>${amount(rappen)}</m:RequestedAmount><m:PartialConfirmation>false</m:PartialConfirmation>`));
  }

  async cancel(uuid: string): Promise<Payment> {
    await this.#ready();
    return readPayment(await this.#call("CancelOrder", `${this.#merchant}<m:OrderUuid>${xml(uuid)}</m:OrderUuid>`));
  }
}

function isTwintPage(link: string): boolean {
  try {
    const u = new URL(link);
    return u.protocol === "https:" && (u.hostname === "twint.ch" || u.hostname.endsWith(".twint.ch"));
  } catch { return false; }
}

/** The order in an answer to MonitorOrder, ConfirmOrder or CancelOrder. */
export function readPayment(body: string): Payment {
  const order = /<(?:[\w.-]+:)?Order[\s>][\s\S]*?<\/(?:[\w.-]+:)?Order>/.exec(body)?.[0] ?? "";
  const requested = /<(?:[\w.-]+:)?RequestedAmount>([\s\S]*?)<\/(?:[\w.-]+:)?RequestedAmount>/.exec(order)?.[1] ?? "";
  const status = field(order, "Status"), reason = field(order, "Reason");
  const state: State | null = status === "SUCCESS" ? "paid" : status === "FAILURE" ? "failed"
    : status === "IN_PROGRESS" ? (reason === "ORDER_CONFIRMATION_PENDING" ? "approved" : "open") : null;
  const rappen = field(requested, "Currency") === "CHF" ? Math.round(Number(field(requested, "Amount")) * 100) : NaN;
  if (!state) throw new Error("twint: order status not understood");
  return { state, uuid: field(order, "Uuid"), reference: field(order, "MerchantTransactionReference"), rappen, reason };
}

// ------------------------------------------------------------------ connection

export const HOSTS = { production: "service.twint.ch", testing: "service-pat.twint.ch" };

/** Sends over a connection of our own, because fetch in the edge runtime has no documented client certificate. */
export function sender(host: string, cert: string, key: string, extra: { port?: number; caCerts?: string[] } = {}): Send {
  return async (action, envelope) => {
    const conn = await Deno.connectTls({ hostname: host, port: extra.port ?? 443, cert, key, caCerts: extra.caCerts });
    const timer = setTimeout(() => { try { conn.close(); } catch { /* closed already */ } }, 15000);
    try {
      const data = new TextEncoder().encode(envelope);
      const head = new TextEncoder().encode(`POST /merchant/service/TWINTMerchantServiceV10 HTTP/1.1\r\nHost: ${host}\r\n` +
        `Content-Type: text/xml; charset=utf-8\r\nSOAPAction: "${action}"\r\nContent-Length: ${data.length}\r\nConnection: close\r\n\r\n`);
      const out = new Uint8Array(head.length + data.length);
      out.set(head); out.set(data, head.length);
      for (let n = 0; n < out.length;) n += await conn.write(out.subarray(n));
      let got = new Uint8Array(0);
      const buf = new Uint8Array(16384);
      for (;;) {
        const n = await conn.read(buf);
        if (n) {
          if (got.length + n > 1_000_000) throw new Error("twint: answer too long");
          const next = new Uint8Array(got.length + n);
          next.set(got); next.set(buf.subarray(0, n), got.length); got = next;
        }
        const answer = readHttp(got, n === null);
        if (answer) return answer;
        if (n === null) throw new Error("twint: connection closed early");
      }
    } finally {
      clearTimeout(timer);
      try { conn.close(); } catch { /* closed already */ }
    }
  };
}

/** An HTTP/1.1 answer, or null while it is incomplete. */
export function readHttp(got: Uint8Array, ended: boolean): { status: number; body: string } | null {
  const text = new TextDecoder("latin1").decode(got);        // one character per byte, so positions match
  const end = text.indexOf("\r\n\r\n");
  if (end < 0) return null;
  const head = text.slice(0, end), start = end + 4;
  const status = Number(/^HTTP\/1\.[01] (\d{3})/.exec(head)?.[1]);
  if (!status) throw new Error("twint: not an HTTP answer");
  const utf8 = (parts: Uint8Array[]) => {
    const d = new TextDecoder();
    return parts.map((p) => d.decode(p, { stream: true })).join("") + d.decode();
  };
  if (/^transfer-encoding:.*chunked/im.test(head)) {
    const parts: Uint8Array[] = [];
    for (let at = start;;) {
      const eol = text.indexOf("\r\n", at);
      if (eol < 0) return null;
      const size = parseInt(text.slice(at, eol), 16);
      if (Number.isNaN(size)) throw new Error("twint: bad chunk");
      if (size === 0) return { status, body: utf8(parts) };
      if (got.length < eol + 2 + size + 2) return null;
      parts.push(got.subarray(eol + 2, eol + 2 + size));
      at = eol + 2 + size + 2;
    }
  }
  const length = /^content-length:\s*(\d+)/im.exec(head);
  if (length) {
    const stop = start + Number(length[1]);
    return got.length >= stop ? { status, body: utf8([got.subarray(start, stop)]) } : null;
  }
  return ended ? { status, body: utf8([got.subarray(start)]) } : null;
}
