// SFR event calendar: deck access.
//
//   GET /deck?id=<deck uuid>   signed-in visitor -> { url, filename, kind } (opens in Microsoft's viewer;
//                              &mode=download gives the one-hour download link instead)
//   GET /deck?me=1             signed-in visitor -> { email, access: "staff"|"member"|"participant"|"none", events, board }
//   GET /deck?health=1         anyone -> { graph: "ok" | "error" } (checks the Microsoft connection, no data; kept 1 minute)
//   GET /deck?doc=<key>        a document of the association (events.member_doc): members and staff, or
//                              anyone for a public one -> { url, filename, kind } like a deck. Media files
//                              (board_only) open for staff and board members only; logos are public.
//   GET /deck?media=list       anyone -> { files: [{ key, filename, folder, modified, public }], all }: the media
//                              library. Everyone gets the public files (logos); signed-in staff and board members
//                              get every file (all = true)
//   GET /deck?scan=assemblies  reads the members' assembly library on SharePoint (one folder per assembly,
//                              named YYMMDD; agenda, minutes and presentation only) into events.assembly and
//                              events.member_doc; at most once every
//                              5 minutes, answers counts only. Called by the scheduler twice an hour.
//                              Library: events.doc_source (name 'assembly': drive id and folder).
//                              The same call lists the media folder (events.doc_source 'media') into
//                              events.member_doc (kind 'media', board_only), so no second scheduler job is needed.
//
// Access rules live in the database (events.access_reason). Microsoft credentials
// (MS_TENANT_ID, MS_CLIENT_ID, MS_CLIENT_SECRET) are Edge Function secrets; the app
// has Sites.Selected with read on the team2 site only.

import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import { createClient } from "npm:@supabase/supabase-js@2.120.1";
import postgres from "npm:postgres@3.4.5";

const sql = postgres(Deno.env.get("SUPABASE_DB_URL")!, { max: 3, prepare: false });
const auth = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_ANON_KEY")!);

const ORIGINS = (Deno.env.get("ALLOWED_ORIGINS") ??
  "https://swiss-food-research.github.io,https://foodinnovation.github.io,https://hub.swissfoodresearch.ch,https://www.swissfoodresearch.ch,http://localhost:8000")
  .split(",").map((s) => s.trim());

function cors(req: Request): Record<string, string> {
  const origin = req.headers.get("origin") ?? "";
  return {
    "Access-Control-Allow-Origin": ORIGINS.includes(origin) ? origin : ORIGINS[0],
    "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Vary": "Origin",
  };
}

function json(req: Request, status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...cors(req), "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

// ------------------------------------------------------------------ Microsoft Graph

let token: { value: string; expires: number } | null = null;

async function graphToken(): Promise<string> {
  if (token && token.expires > Date.now() + 60_000) return token.value;
  const tenant = Deno.env.get("MS_TENANT_ID");
  const id = Deno.env.get("MS_CLIENT_ID");
  const secret = Deno.env.get("MS_CLIENT_SECRET");
  if (!tenant || !id || !secret) throw new Error("Microsoft secrets missing");
  const r = await fetch(`https://login.microsoftonline.com/${tenant}/oauth2/v2.0/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      client_id: id,
      client_secret: secret,
      scope: "https://graph.microsoft.com/.default",
      grant_type: "client_credentials",
    }),
  });
  const body = await r.json();
  if (!r.ok) throw new Error(`token ${r.status}: ${body.error ?? ""} ${body.error_description?.split("\r\n")[0] ?? ""}`);
  token = { value: body.access_token, expires: Date.now() + body.expires_in * 1000 };
  return token.value;
}

/** Short-lived, pre-authenticated download URL for one file. */
async function downloadUrl(drive: string, item: string): Promise<string> {
  const r = await fetch(
    `https://graph.microsoft.com/v1.0/drives/${encodeURIComponent(drive)}/items/${encodeURIComponent(item)}/content`,
    { headers: { Authorization: `Bearer ${await graphToken()}` }, redirect: "manual" },
  );
  const loc = r.headers.get("location");
  if ((r.status === 302 || r.status === 303) && loc) return loc;
  throw new Error(`graph ${r.status}`);
}

/** Short-lived link that opens the file in Microsoft's browser viewer (no download, no sign-in). */
async function viewUrl(drive: string, item: string): Promise<string> {
  const r = await fetch(
    `https://graph.microsoft.com/v1.0/drives/${encodeURIComponent(drive)}/items/${encodeURIComponent(item)}/preview`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${await graphToken()}`, "Content-Type": "application/json" },
      body: "{}",
    },
  );
  const body = await r.json().catch(() => ({}));
  if (r.ok && body.getUrl) return body.getUrl;
  throw new Error(`preview ${r.status}`);
}

// ------------------------------------------------------------------ handlers

async function signedInEmail(req: Request): Promise<string | null> {
  const jwt = (req.headers.get("authorization") ?? "").replace(/^Bearer\s+/i, "");
  if (!jwt) return null;
  const { data, error } = await auth.auth.getUser(jwt);
  if (error || !data.user?.email || !data.user.email_confirmed_at) return null;
  return data.user.email.toLowerCase();
}

// Health answers are kept for a minute, so repeated calls cannot drive Microsoft Graph into throttling.
// Error details go to the function log only; the caller sees "ok" or "error".
let lastHealth: { at: number; status: number; body: unknown } | null = null;
async function health(req: Request): Promise<Response> {
  if (lastHealth && Date.now() - lastHealth.at < 60_000) return json(req, lastHealth.status, lastHealth.body);
  const r = await healthCheck();
  lastHealth = { at: Date.now(), ...r };
  return json(req, r.status, r.body);
}

async function healthCheck(): Promise<{ status: number; body: unknown }> {
  try {
    const [d] = await sql`select drive_id, item_id from events.deck
                          where in_web_folder and removed_at is null limit 1`;
    await downloadUrl(d.drive_id, d.item_id);
    let preview = "ok";
    try { await viewUrl(d.drive_id, d.item_id); } catch (e) { preview = "error"; console.error("health preview", (e as Error).message); }
    return { status: 200, body: { graph: "ok", preview } };
  } catch (e) {
    console.error("health graph", (e as Error).message);
    return { status: 503, body: { graph: "error" } };
  }
}

async function me(req: Request, email: string): Promise<Response> {
  const [r] = await sql`select events.is_staff_email(${email}) staff, events.is_member_email(${email}) member,
                               events.is_board_email(${email}) board`;
  if (r.staff || r.member) return json(req, 200, { email, access: r.staff ? "staff" : "member", events: "all", board: r.board });
  const rows = await sql`select distinct g.event_id from events.attendee a
                         join events.attendee_group g on g.monday_group_id = a.group_id
                         where lower(a.email) = ${email} and a.has_access and g.event_id is not null`;
  const events = rows.map((x) => Number(x.event_id));
  return json(req, 200, { email, access: events.length ? "participant" : "none", events, board: r.board });
}

async function deck(req: Request, email: string, id: string, mode: string): Promise<Response> {
  if (!/^[0-9a-f-]{36}$/i.test(id)) return json(req, 400, { error: "bad_id" });
  const [d] = await sql`select d.drive_id, d.item_id, d.filename, events.access_reason(${email}, d.id) reason
                        from events.deck d where d.id = ${id}`;
  const reason: string | null = d?.reason ?? null;
  await sql`insert into events.download_log (deck_id, email, granted, reason)
            values (${d ? id : null}, ${email}, ${reason !== null}, ${reason ?? (d ? "denied" : "unknown deck")})`;
  if (!d) return json(req, 404, { error: "not_found" });
  if (!reason) return json(req, 403, { error: "no_access" });
  try {
    if (mode !== "download") {
      try {
        return json(req, 200, { url: await viewUrl(d.drive_id, d.item_id), filename: d.filename, kind: "view" });
      } catch (e) {
        console.warn("preview failed, falling back to download", id, (e as Error).message);
      }
    }
    return json(req, 200, { url: await downloadUrl(d.drive_id, d.item_id), filename: d.filename, kind: "download" });
  } catch (e) {
    console.error("deck link failed", id, (e as Error).message);
    return json(req, 502, { error: "file_unavailable" });
  }
}

async function doc(req: Request, email: string | null, key: string, mode: string): Promise<Response> {
  if (!/^[a-z0-9-]{3,60}$/.test(key)) return json(req, 400, { error: "bad_key" });
  const [d] = await sql`select drive_id, item_id, filename, public, board_only from events.member_doc where key = ${key}`;
  if (!d) return json(req, 404, { error: "not_found" });
  let reason: string | null = d.public && !d.board_only ? "public" : null;
  if (!reason) {
    if (!email) return json(req, 401, { error: "sign_in" });
    const [r] = await sql`select events.is_staff_email(${email}) staff, events.is_member_email(${email}) member,
                                 events.is_board_email(${email}) board`;
    // media library: staff and board only; members are refused like the public
    reason = d.board_only ? (r.staff ? "staff" : r.board ? "board" : null)
                          : (r.staff ? "staff" : r.member ? "member" : null);
  }
  if (email && (!d.public || d.board_only)) {   // public documents are not logged (Privacy page)
    await sql`insert into events.download_log (deck_id, email, granted, reason)
              values (null, ${email}, ${reason !== null}, ${"doc " + key + ": " + (reason ?? "denied")})`;
  }
  if (!reason) return json(req, 403, { error: "no_access" });
  try {
    if (mode !== "download") {
      try {
        return json(req, 200, { url: await viewUrl(d.drive_id, d.item_id), filename: d.filename, kind: "view" });
      } catch (e) {
        console.warn("preview failed, falling back to download", key, (e as Error).message);
      }
    }
    return json(req, 200, { url: await downloadUrl(d.drive_id, d.item_id), filename: d.filename, kind: "download" });
  } catch (e) {
    console.error("doc link failed", key, (e as Error).message);
    return json(req, 502, { error: "file_unavailable" });
  }
}

// ------------------------------------------------------------------ media library (staff and board)

async function mediaList(req: Request, email: string | null): Promise<Response> {
  let all = false;
  if (email) {
    const [r] = await sql`select events.is_staff_email(${email}) staff, events.is_board_email(${email}) board`;
    all = !!(r.staff || r.board);
  }
  const rows = await sql`select key, filename, coalesce(folder, '') folder, modified_at, public from events.member_doc
                         where kind = 'media' and (public or ${all}) order by folder nulls first, filename`;
  return json(req, 200, {
    all,
    files: rows.map((x) => ({ key: x.key, filename: x.filename, folder: x.folder, modified: x.modified_at, public: x.public })),
  });
}

// The key: the Edge Function secret TRIGGER_KEY if set, otherwise the Vault secret 'sfr_trigger_key' (the one
// the scheduler sends), read at most once a minute. No key anywhere: calls need none, as before.
let vaultKey: { at: number; value: string } | null = null;
async function triggerKey(): Promise<string> {
  const env = Deno.env.get("TRIGGER_KEY") ?? "";
  if (env) return env;
  if (vaultKey && Date.now() - vaultKey.at < 60_000) return vaultKey.value;
  let value = "";
  try {
    const [r] = await sql`select decrypted_secret v from vault.decrypted_secrets where name = 'sfr_trigger_key'`;
    value = r?.v ?? "";
  } catch (e) {
    console.error("trigger key: vault unreadable", (e as Error).message);
    value = vaultKey?.value ?? "";
  }
  vaultKey = { at: Date.now(), value };
  return value;
}

/** Constant-time comparison for the scheduler's key. */
export function sameKey(given: string, expected: string): boolean {
  const a = new TextEncoder().encode(given), b = new TextEncoder().encode(expected);
  let diff = a.length ^ b.length;
  for (let i = 0; i < b.length; i++) diff |= (a[i] ?? 0) ^ b[i];
  return diff === 0;
}

/** Files that belong in the media library: no Office lock files, hidden files or shortcuts. */
export const isMediaFile = (name: string) =>
  !/^(~\$|\.)/.test(name) && !/\.(url|lnk|tmp|ini|ds_store)$/i.test(name) && /\.[a-z0-9]{2,5}$/i.test(name);

/** Logos are public (Lucas, 16 December 2026): a file or subfolder with "logo" in its name. Everything else
    in the media folder (master slides, templates) is for staff and board only. */
export const isPublicMedia = (name: string, folder: string) => /logo/i.test(name) || /logo/i.test(folder);

/** Key of a media file: stable per SharePoint item, fits events.member_doc.key. */
export const mediaKey = (itemId: string) => `media-${itemId.toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 50)}`;

/** Lists the media folder (top level and one level of subfolders) into events.member_doc. Returns counts. */
async function scanMedia(): Promise<Record<string, unknown>> {
  const [src] = await sql`select drive_id, folder from events.doc_source where name = 'media'`;
  if (!src) return { skipped: "no media folder set" };
  const drive: string = src.drive_id, root: string = src.folder;
  const found: { it: Item; folder: string }[] = [];
  for (const x of await children(drive, root)) {
    if (x.file && isMediaFile(x.name)) found.push({ it: x, folder: "" });
    else if (x.folder && !x.name.startsWith(".")) {
      for (const y of await children(drive, `${root}/${x.name}`)) {
        if (y.file && isMediaFile(y.name)) found.push({ it: y, folder: x.name });
      }
    }
  }
  const keys: string[] = [];
  for (const { it, folder } of found) {
    const key = mediaKey(it.id);
    keys.push(key);
    const open = isPublicMedia(it.name, folder);
    await sql`insert into events.member_doc (key, drive_id, item_id, filename, public, board_only, kind, source, folder, modified_at)
              values (${key}, ${drive}, ${it.id}, ${it.name}, ${open}, ${!open}, 'media', 'media', ${folder}, ${it.lastModifiedDateTime ?? null})
              on conflict (key) do update set filename = excluded.filename, folder = excluded.folder,
                modified_at = excluded.modified_at, drive_id = excluded.drive_id,
                public = excluded.public, board_only = excluded.board_only
                where events.member_doc.source = 'media'`;
  }
  await sql`delete from events.member_doc where source = 'media' and not (key = any(${keys}))`;
  return { files: found.length };
}

// ------------------------------------------------------------------ assembly library scan

type Item = { id: string; name: string; folder?: unknown; file?: unknown; lastModifiedDateTime?: string };

async function children(drive: string, path: string): Promise<Item[]> {
  const enc = path.split("/").map(encodeURIComponent).join("/");
  let next: string | null = `https://graph.microsoft.com/v1.0/drives/${encodeURIComponent(drive)}/root:/${enc}:/children` +
    "?$top=999&$select=id,name,folder,file,lastModifiedDateTime";
  const out: Item[] = [];
  while (next) {
    const r = await fetch(next, { headers: { Authorization: `Bearer ${await graphToken()}` } });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(`list ${path}: ${r.status} ${body?.error?.code ?? ""}`);
    out.push(...(body.value ?? []));
    next = body["@odata.nextLink"] ?? null;
  }
  return out;
}

/** "260907", "260907_GA", "20260907" or "2026-09-07" -> "2026-09-07"; anything else -> null. */
export function folderDate(name: string): string | null {
  const m = name.match(/^(20\d{2})-?(\d{2})-?(\d{2})(?!\d)/) ?? name.match(/^(\d{2})(\d{2})(\d{2})(?!\d)/);
  if (!m) return null;
  const y = m[1].length === 2 ? 2000 + Number(m[1]) : Number(m[1]);
  const d = new Date(Date.UTC(y, Number(m[2]) - 1, Number(m[3])));
  if (d.getUTCMonth() !== Number(m[2]) - 1 || d.getUTCDate() !== Number(m[3])) return null;
  return d.toISOString().slice(0, 10);
}

/** Kind of an assembly file from its name; first match wins. null: not shown. */
export function fileKind(name: string): string | null {
  const n = name.toLowerCase();
  if (!/\.(pdf|pptx?|docx?|xlsx)$/.test(n)) return null;
  // never shown: lists of people or voters, proxies, drafts, templates, board meetings, directions
  if (/teilnehm|participant|attendee|anwesen|attendance|pr[aä]senz|(^|[^a-z])tn([^a-z]|$)|(?<!traktanden)liste|\blist\b|register|stimmberecht|vollmacht|proxy|procuration|adress|doodle|entwurf|draft|vorlage|template|vorstand|board|way to|anfahrt|wegbeschreib|lageplan|directions|^~\$/.test(n)) return null;
  if (/traktand|agenda|einladung|invitation|ordre du jour/.test(n)) return "agenda";
  if (/vote|abstimm|stimmen/.test(n)) return "votes";
  if (/protocol|protokoll|minutes|proc[eè]s/.test(n)) return "minutes";
  if (/revision|auditor/.test(n)) return "auditors";
  if (/annual.?report|jahresbericht|rapport annuel/.test(n)) return "report";
  if (/financ|gesch[aä]ftsbericht|rechnung|bilanz|accounts/.test(n)) return "financial";
  if (/presentation|pr[aä]sentation|folien|slides|assembly|versammlung/.test(n)) return "slides";
  return null;
}

/** Kinds the hub shows per assembly (Lucas, 7 December 2026): agenda, minutes, presentation. */
const SHOWN = new Set(["agenda", "minutes", "slides"]);
const PREFERRED = /signed|unterzeichnet|unterschrieben|final|definitiv|\bdef\b/i;
/** Which of two files of one kind to show: signed or final first, then a PDF, then the newest. */
const rank = (it: Item) => (PREFERRED.test(it.name) ? 2 : 0) + (/\.pdf$/i.test(it.name) ? 1 : 0);
/** Public: only a PDF agenda. Everything else of an assembly is for members. */
export const isPublic = (kind: string, name: string) =>
  kind === "agenda" && /\.pdf$/i.test(name) && /traktand|agenda|ordre du jour/i.test(name);

async function scan(req: Request): Promise<Response> {
  // Since 21 December 2026: with a key set (as for sync-trigger), only the scheduler (header x-trigger-key) may scan,
  // and at most one scan starts every 5 minutes, whether the last one worked or not (claim taken atomically).
  const key = await triggerKey();
  if (key && !sameKey(req.headers.get("x-trigger-key") ?? "", key)) return json(req, 401, { error: "key" });
  const [last] = await sql`select at, ok from events.doc_scan order by at desc limit 1`;
  if (last && last.ok && Date.now() - new Date(last.at).getTime() < 5 * 60_000) {
    return json(req, 200, { skipped: "scanned less than 5 minutes ago" });
  }
  const [{ ok: claimed }] = await sql`select events.claim_dispatch('assembly-scan', '5 minutes'::interval) as ok`;
  if (!claimed) return json(req, 200, { skipped: "a scan started less than 5 minutes ago" });
  const note: Record<string, unknown> = { ignored: [] as string[] };
  // the media folder first and on its own: a failure there never stops the assembly scan, and the reverse
  try {
    note.media = await scanMedia();
  } catch (e) {
    note.media = { error: (e as Error).message };
    console.error("media scan failed", (e as Error).message);
  }
  try {
    const [src] = await sql`select drive_id, folder from events.doc_source where name = 'assembly'`;
    if (!src) throw new Error("events.doc_source has no 'assembly' row");
    const drive: string = src.drive_id, root: string = src.folder;
    const folders = (await children(drive, root)).filter((x) => x.folder);
    // a renamed or emptied library must not wipe what earlier scans found
    if (!folders.some((f) => folderDate(f.name))) throw new Error(`no dated folders in ${root}`);
    const manual = await sql`select item_id, assembly_date::text d, kind from events.member_doc where source = 'manual'`;
    const manualItems = new Set(manual.map((m) => m.item_id));
    const manualKinds = new Set(manual.filter((m) => m.d).map((m) => `${m.d} ${m.kind}`));
    const seen: string[] = [];
    let files = 0, added = 0;
    for (const f of folders) {
      const day = folderDate(f.name);
      if (!day) { (note.ignored as string[]).push(`${f.name}/`); continue; }
      seen.push(day);
      await sql`insert into events.assembly (assembly_date, folder, item_id, seen_at) values (${day}, ${f.name}, ${f.id}, now())
                on conflict (assembly_date) do update set folder = excluded.folder, item_id = excluded.item_id, seen_at = now()`;
      const best = new Map<string, Item>();
      for (const it of await children(drive, `${root}/${f.name}`)) {
        if (!it.file) continue;
        const kind = fileKind(it.name);
        if (!kind || !SHOWN.has(kind) || manualItems.has(it.id) || manualKinds.has(`${day} ${kind}`)) {
          if (!kind || !SHOWN.has(kind)) (note.ignored as string[]).push(`${f.name}/${it.name}${kind ? ` (${kind} not shown)` : ""}`);
          continue;
        }
        const cur = best.get(kind);
        const better = !cur || rank(it) > rank(cur) ||
          (rank(it) === rank(cur) && (it.lastModifiedDateTime ?? "") > (cur.lastModifiedDateTime ?? ""));
        if (cur && better) (note.ignored as string[]).push(`${f.name}/${cur.name} (older ${kind})`);
        else if (cur) (note.ignored as string[]).push(`${f.name}/${it.name} (older ${kind})`);
        if (better) best.set(kind, it);
      }
      const keys: string[] = [];
      for (const [kind, it] of best) {
        const key = `ga-${day.replaceAll("-", "")}-${kind}`;
        keys.push(key);
        files++;
        const r = await sql`
          insert into events.member_doc (key, drive_id, item_id, filename, public, assembly_date, kind, source, modified_at)
          values (${key}, ${drive}, ${it.id}, ${it.name}, ${isPublic(kind, it.name)}, ${day}, ${kind}, 'scan', ${it.lastModifiedDateTime ?? null})
          on conflict (key) do update set item_id = excluded.item_id, filename = excluded.filename,
            public = excluded.public, modified_at = excluded.modified_at
            where events.member_doc.source = 'scan'
          returning (xmax = 0) inserted`;
        if (r[0]?.inserted) added++;
      }
      await sql`delete from events.member_doc where source = 'scan' and assembly_date = ${day}
                and not (key = any(${keys}))`;
    }
    await sql`delete from events.member_doc where source = 'scan' and not (assembly_date::text = any(${seen}))`;
    await sql`delete from events.assembly where not (assembly_date::text = any(${seen}))`;
    Object.assign(note, { assemblies: seen.length, files, added });
    await sql`insert into events.doc_scan (ok, note) values (true, ${sql.json(note)})`;
    await sql`delete from events.doc_scan where at < now() - interval '60 days'`;
    return json(req, 200, { assemblies: seen.length, files, added });
  } catch (e) {
    note.error = (e as Error).message;
    await sql`insert into events.doc_scan (ok, note) values (false, ${sql.json(note)})`;
    console.error("assembly scan failed", note.error);
    return json(req, 502, { error: "scan_failed" });
  }
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: cors(req) });
  if (req.method !== "GET") return json(req, 405, { error: "method" });
  const url = new URL(req.url);
  try {
    if (url.searchParams.has("health")) return await health(req);
    if (url.searchParams.get("scan") === "assemblies") return await scan(req);
    const email = await signedInEmail(req);
    if (url.searchParams.get("media") === "list") return await mediaList(req, email);
    const key = url.searchParams.get("doc");
    if (key) return await doc(req, email, key, url.searchParams.get("mode") ?? "view");
    if (!email) return json(req, 401, { error: "sign_in" });
    if (url.searchParams.has("me")) return await me(req, email);
    const id = url.searchParams.get("id");
    if (id) return await deck(req, email, id, url.searchParams.get("mode") ?? "view");
    return json(req, 400, { error: "missing_id" });
  } catch (e) {
    console.error("deck function error", (e as Error).message);
    return json(req, 500, { error: "server" });
  }
});
