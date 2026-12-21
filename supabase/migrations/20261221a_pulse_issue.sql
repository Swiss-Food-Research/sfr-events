-- Pulse e-newspaper: one issue a week, drawn from the stories Pulse shows.
-- sfr-pulse writes an issue through public.pulse_paper_save (service role only). Staff see it at once and may
-- publish it, hold it back or take out a figure; members see it from live_at on, unless it is held;
-- without a live_at it waits until staff publish it.
-- The edge function "pulse" serves it under the same access rules as the feed.
create table if not exists pulse.issue (
  issue_date date primary key,
  status     text not null default 'draft' check (status in ('draft', 'live', 'held')),
  live_at    timestamptz,                         -- null: stays a draft until staff publish it
  body       jsonb not null check (jsonb_typeof(body) = 'object' and pg_column_size(body) < 1000000),
  dropped    text[] not null default '{}',          -- stories whose figure and chart staff took out
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now());
alter table pulse.issue enable row level security;
revoke all on pulse.issue from public, anon, authenticated;

-- the newest issue the reader may see; staff also see drafts and held issues
create or replace function pulse.hub_issue(p_staff boolean default false)
 returns jsonb
 language sql
 stable security definer
 set search_path to ''
as $function$
  select jsonb_build_object(
      'date', i.issue_date,
      'body', jsonb_set(i.body, '{stories}', coalesce((
        select jsonb_object_agg(s.key, case when s.key = any(i.dropped) then s.value - 'figure' - 'figure2' - 'chart' else s.value end)
        from jsonb_each(i.body->'stories') s), '{}'::jsonb)))
    || case when p_staff then jsonb_build_object(
      'live', i.status = 'live' or (i.status = 'draft' and coalesce(i.live_at <= now(), false)),
      'held', i.status = 'held', 'live_at', i.live_at, 'dropped', cardinality(i.dropped)) else '{}'::jsonb end
  from pulse.issue i
  where p_staff or i.status = 'live' or (i.status = 'draft' and i.live_at <= now())
  order by i.issue_date desc limit 1
$function$;

-- date of that issue, for the switch on the feed
create or replace function pulse.hub_issue_date(p_staff boolean default false)
 returns date
 language sql
 stable security definer
 set search_path to ''
as $function$
  select max(issue_date) from pulse.issue
  where p_staff or status = 'live' or (status = 'draft' and live_at <= now())
$function$;

-- staff actions; the edge function checks that the caller is staff. False: no such issue or story.
create or replace function pulse.issue_act(p_date date, p_action text, p_item text default null)
 returns boolean
 language plpgsql
 security definer
 set search_path to ''
as $function$
begin
  if p_action = 'publish' then
    update pulse.issue set status = 'live', updated_at = now() where issue_date = p_date;
  elsif p_action = 'hold' then
    update pulse.issue set status = 'held', updated_at = now() where issue_date = p_date;
  elsif p_action = 'drop' then
    update pulse.issue set dropped = array_append(array_remove(dropped, p_item), p_item), updated_at = now()
      where issue_date = p_date and (body->'stories') ? p_item;
  elsif p_action = 'restore' then
    update pulse.issue set dropped = '{}', updated_at = now() where issue_date = p_date;
  else
    raise exception 'unknown action';
  end if;
  return found;
end
$function$;

-- for sfr-pulse: the stories Pulse shows, without votes, and the stories the previous issue carried
create or replace function public.pulse_paper_stories(p_days integer default 7, p_date date default current_date)
 returns jsonb
 language sql
 stable security definer
 set search_path to ''
as $function$
  select jsonb_build_object(
    'stories', coalesce((select jsonb_agg(s.value - 'votes' - 'mine' order by s.ordinality)
                         from jsonb_array_elements(pulse.hub_stories(p_days)) with ordinality s), '[]'::jsonb),
    'previous', coalesce((select jsonb_agg(k) from jsonb_object_keys((
        select body->'stories' from pulse.issue where issue_date < p_date order by issue_date desc limit 1)) k), '[]'::jsonb))
$function$;

-- a second run for the same date replaces the content, but keeps what staff decided: status and removed figures
create or replace function public.pulse_paper_save(p_date date, p_live_at timestamptz, p_body jsonb)
 returns jsonb
 language plpgsql
 security definer
 set search_path to ''
as $function$
declare st text;
begin
  insert into pulse.issue (issue_date, live_at, body) values (p_date, p_live_at, p_body)
  on conflict (issue_date) do update set body = excluded.body, live_at = excluded.live_at, updated_at = now()
  returning status into st;
  return jsonb_build_object('date', p_date, 'status', st);
end
$function$;

revoke all on function pulse.hub_issue(boolean) from public, anon, authenticated;
revoke all on function pulse.hub_issue_date(boolean) from public, anon, authenticated;
revoke all on function pulse.issue_act(date, text, text) from public, anon, authenticated;
revoke all on function public.pulse_paper_stories(integer, date) from public, anon, authenticated;
revoke all on function public.pulse_paper_save(date, timestamptz, jsonb) from public, anon, authenticated;
grant execute on function public.pulse_paper_stories(integer, date) to service_role;
grant execute on function public.pulse_paper_save(date, timestamptz, jsonb) to service_role;
