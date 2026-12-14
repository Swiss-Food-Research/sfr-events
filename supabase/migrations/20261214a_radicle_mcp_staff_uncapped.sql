-- Radicle connector (14.12.2026): SFR staff are not held to the daily cap, so colleagues can use Radicle
-- from Claude for as long as their work needs. Members keep the cap of p_cap calls per Zurich day.
-- Staff calls are still logged in knowledge.mcp_log, as before; access is checked on every call as before.
create or replace function knowledge.mcp_take(p_email text, p_tool text, p_cap int default 200)
returns text
language plpgsql
security definer
set search_path to ''
as $$
declare
  e text := lower(trim(p_email));
  used int;
begin
  if e = '' or not knowledge.can_read(e) then
    insert into knowledge.mcp_log (email, domain, tool, ok, error)
    values (coalesce(nullif(e, ''), '?'), split_part(e, '@', 2), p_tool, false, 'no_access');
    return 'no_access';
  end if;
  if left(p_tool, 1) <> '_' and not coalesce(events.is_staff_email(e), false) then
    select count(*) into used from knowledge.mcp_log
    where email = e and ok and left(tool, 1) <> '_'
      and at >= (date_trunc('day', now() at time zone 'Europe/Zurich') at time zone 'Europe/Zurich');
    if used >= p_cap then
      insert into knowledge.mcp_log (email, domain, tool, ok, error) values (e, split_part(e, '@', 2), p_tool, false, 'limit');
      return 'limit';
    end if;
  end if;
  insert into knowledge.mcp_log (email, domain, tool) values (e, split_part(e, '@', 2), p_tool);
  return 'ok';
end $$;
revoke all on function knowledge.mcp_take(text, text, int) from public, anon, authenticated;
