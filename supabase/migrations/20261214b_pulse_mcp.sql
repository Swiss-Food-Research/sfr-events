-- Pulse connector (14.12.2026): staff (and members while Pulse is open to them) plug Pulse into Claude, ChatGPT
-- or any MCP client. The edge function pulse-mcp signs people in through the hub login and calls pulse.mcp_take
-- before every tool call: it applies the Pulse tab's rule, enforces the members' daily cap and logs the call.
-- Who may connect follows pulse.setting 'public', as the tab does: 'members' or 'true' lets in members and staff,
-- anything else staff only. Staff have no daily cap.
-- The log is per person (email, organisation domain, tool, time), kept apart from the Radicle log so the two
-- caps do not mix; the privacy page says so. Rows older than 13 months are deleted with the other usage data.

create table if not exists pulse.mcp_log (
  id bigint generated always as identity primary key,
  at timestamptz not null default now(),
  email text not null,
  domain text not null,
  tool text not null,
  ok boolean not null default true,
  error text
);
create index if not exists pulse_mcp_log_email_at on pulse.mcp_log (email, at desc);
create index if not exists pulse_mcp_log_at on pulse.mcp_log (at);
alter table pulse.mcp_log enable row level security;   -- no policies: only the service role reads it
revoke all on pulse.mcp_log from public, anon, authenticated;

-- One call: returns 'ok', 'no_access' or 'limit'. Counts per Zurich calendar day.
-- Sign-in and token renewal are logged with tool '_sign_in' / '_refresh' and do not count towards the cap.
create or replace function pulse.mcp_take(p_email text, p_tool text, p_cap int default 200)
returns text
language plpgsql
security definer
set search_path to ''
as $$
declare
  e text := lower(trim(p_email));
  staff boolean;
  aud text;
  used int;
begin
  staff := e <> '' and coalesce(events.is_staff_email(e), false);
  select value into aud from pulse.setting where key = 'public';
  if not staff and not (e <> '' and coalesce(aud, '') in ('members', 'true') and coalesce(events.is_member_email(e), false)) then
    insert into pulse.mcp_log (email, domain, tool, ok, error)
    values (coalesce(nullif(e, ''), '?'), split_part(e, '@', 2), p_tool, false, 'no_access');
    return 'no_access';
  end if;
  if left(p_tool, 1) <> '_' and not staff then
    select count(*) into used from pulse.mcp_log
    where email = e and ok and left(tool, 1) <> '_'
      and at >= (date_trunc('day', now() at time zone 'Europe/Zurich') at time zone 'Europe/Zurich');
    if used >= p_cap then
      insert into pulse.mcp_log (email, domain, tool, ok, error) values (e, split_part(e, '@', 2), p_tool, false, 'limit');
      return 'limit';
    end if;
  end if;
  insert into pulse.mcp_log (email, domain, tool) values (e, split_part(e, '@', 2), p_tool);
  return 'ok';
end $$;
revoke all on function pulse.mcp_take(text, text, int) from public, anon, authenticated;

-- 13-month retention, together with the hub's other usage data
create or replace function events.purge_old_usage()
returns void
language sql
security definer
set search_path to ''
as $$
  delete from events.metric where at < now() - interval '13 months';
  delete from events.download_log where created_at < now() - interval '13 months';
  delete from knowledge.mcp_log where at < now() - interval '13 months';
  delete from pulse.mcp_log where at < now() - interval '13 months';
$$;
