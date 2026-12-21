// Starts the GitHub "Sync and publish" run (or the daily health check) on request.
//
// Callers
//   monday webhook  POST {"challenge": ...}        -> echoes the challenge (webhook set-up)
//                   POST {"event": {boardId, pulseId, type, ...}} -> sync, if the board is Events Planung
//   scheduler       POST ?source=cron&workflow=sync|health        (pg_cron via pg_net, every 30 min / daily)
//   status          GET  ?status=1  -> whether the GitHub token is set, and the last dispatches
//
// Key (since the security review of 21 December 2026): when a key is set (Vault secret sfr_trigger_key, or the
// Edge Function secret TRIGGER_KEY, which wins), every call except
// monday's set-up challenge must carry it, as the header x-trigger-key (scheduler) or as ?key= in the address
// (monday webhooks, which cannot send headers). Calls without it get 401 and touch neither GitHub nor the
// database. Without a key the function behaves as before, so it can be deployed before the key is set.
// The GitHub token never leaves this function.

import "jsr:@supabase/functions-js/edge-runtime.d.ts";
import postgres from "npm:postgres@3.4.5";

const sql = postgres(Deno.env.get("SUPABASE_DB_URL")!, { max: 2, prepare: false });
const TOKEN = Deno.env.get("GITHUB_DISPATCH_TOKEN") ?? "";
// owner/repository the workflows run in; moved to Swiss-Food-Research and renamed from sfr-events in December 2026.
// GitHub forwards the old name, so the secret GITHUB_REPO, if set, keeps working until it is updated.
const REPO = Deno.env.get("GITHUB_REPO") ?? "Swiss-Food-Research/sfr-website";
const BOARDS = new Set([1689148147]);                       // Events Planung
const WORKFLOWS: Record<string, { file: string; gap: string }> = {
  sync: { file: "sync.yml", gap: "15 seconds" },   // < the ~25 s test job, so a held-back edit is still read
  health: { file: "health.yml", gap: "1 hour" },
};

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** Constant-time comparison, so the key cannot be guessed from response times. */
export function sameKey(given: string, expected: string): boolean {
  const a = new TextEncoder().encode(given), b = new TextEncoder().encode(expected);
  let diff = a.length ^ b.length;
  for (let i = 0; i < b.length; i++) diff |= (a[i] ?? 0) ^ b[i];
  return diff === 0;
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

/** True when no key is configured, or the call carries the right one. */
async function keyOk(req: Request, url: URL): Promise<boolean> {
  const key = await triggerKey();
  if (!key) return true;
  return sameKey(req.headers.get("x-trigger-key") ?? url.searchParams.get("key") ?? "", key);
}

async function log(source: string, workflow: string, item: number | null, dispatched: boolean,
                   status: number | null, note: string) {
  await sql`insert into events.trigger_log (source, workflow, item_id, dispatched, status, note)
            values (${source}, ${workflow}, ${item}, ${dispatched}, ${status}, ${note})`;
  await sql`delete from events.trigger_log where at < now() - interval '60 days'`;
}

async function dispatch(source: string, workflow: string, item: number | null): Promise<Response> {
  const wf = WORKFLOWS[workflow];
  if (!wf) return json(400, { error: "unknown workflow" });
  if (!TOKEN) {
    await log(source, workflow, item, false, null, "GITHUB_DISPATCH_TOKEN not set");
    return json(503, { error: "token not set" });
  }
  const [{ ok }] = await sql`select events.claim_dispatch(${workflow}, ${wf.gap}::interval) as ok`;
  if (!ok) {
    await log(source, workflow, item, false, null, "throttled: a run was started moments ago");
    return json(200, { dispatched: false, reason: "throttled" });
  }
  const r = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${wf.file}/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "sfr-website-sync-trigger",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  const note = r.ok ? "started" : (await r.text()).slice(0, 300);
  if (!r.ok) {
    // release the claim so the next call can try again
    await sql`delete from events.trigger_log where id = (select max(id) from events.trigger_log
              where workflow = ${workflow} and source = 'claim')`;
  }
  await log(source, workflow, item, r.ok, r.status, note);
  return json(r.ok ? 200 : 502, { dispatched: r.ok, status: r.status });
}

Deno.serve(async (req) => {
  const url = new URL(req.url);
  try {
    if (req.method === "GET" && url.searchParams.get("status")) {
      if (!(await keyOk(req, url))) return json(401, { error: "key" });
      const last = await sql`select at, source, workflow, dispatched, status, note from events.trigger_log
                             where source <> 'claim' order by at desc limit 10`;
      return json(200, { token: TOKEN ? "set" : "missing", last });
    }
    if (req.method !== "POST") return json(405, { error: "POST only" });

    const body = await req.json().catch(() => ({}));
    if (body && typeof body.challenge === "string") return json(200, { challenge: body.challenge });
    if (!(await keyOk(req, url))) return json(401, { error: "key" });

    const source = url.searchParams.get("source") ?? (body?.event ? "monday" : "manual");
    const workflow = url.searchParams.get("workflow") ?? "sync";

    if (source === "monday") {
      // subitem events (programme rows) carry the subitems board; the main board is parentItemBoardId
      const ev = body?.event ?? {};
      const boards = [ev.boardId, ev.parentItemBoardId].map(Number);
      const item = Number(ev.parentItemId ?? ev.pulseId) || null;
      if (!boards.some((b) => BOARDS.has(b))) return json(200, { dispatched: false, reason: "other board" });
      return await dispatch("monday", "sync", item);
    }
    if (source === "cron") return await dispatch("cron", workflow, null);
    return await dispatch("manual", "sync", null);
  } catch (e) {
    console.error("sync-trigger", (e as Error).message);
    return json(500, { error: "internal" });
  }
});
