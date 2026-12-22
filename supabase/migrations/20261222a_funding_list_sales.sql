-- Sale of access to the list of funding programmes through a TWINT payment link.
-- TWINT does not tell the website about a payment, so a staff member confirms each one by hand.
-- A buyer pays once and reads the list for a fixed number of months with the email address given at purchase.
-- Only the edge function funding-list writes here. No visitor policies: nothing is reachable through the Data API.

create schema if not exists funding;
revoke all on schema funding from public;

-- One row: what is on sale. Change it with SQL, no deployment needed. enabled = false stops new orders;
-- access that was paid for stays open.
create table if not exists funding.offer (
  id            boolean primary key default true check (id),
  enabled       boolean not null default false,
  price_rappen  int not null check (price_rappen between 100 and 500000),   -- TWINT's limit is CHF 5,000
  months        int not null check (months between 1 and 36),
  vat_percent   numeric(4,2) not null default 8.1,                           -- included in the price
  paylink       text check (paylink ~ '^https://([a-z0-9-]+\.)*twint\.ch/'), -- from the TWINT Business Portal
  check (not enabled or paylink is not null)
);
insert into funding.offer (price_rappen, months) values (9000, 12) on conflict do nothing;

create table if not exists funding.purchase (
  id             uuid primary key default gen_random_uuid(),
  reference      text not null unique,                                       -- payment purpose in TWINT, e.g. FL-7K3QPM
  email          text not null check (email = lower(email)),
  name           text not null,
  company        text not null,
  amount_rappen  int not null,
  vat_percent    numeric(4,2) not null,
  months         int not null,
  status         text not null default 'pending' check (status in ('pending', 'paid', 'revoked')),
  created_at     timestamptz not null default now(),                         -- also when the terms were accepted
  paid_at        timestamptz,                                                -- when staff confirmed the payment
  changed_by     text,                                                       -- staff member who confirmed or revoked
  access_from    timestamptz,
  access_until   timestamptz,
  mailed_at      timestamptz
);
create index if not exists purchase_email on funding.purchase (email);
create index if not exists purchase_created on funding.purchase (created_at);

alter table funding.offer    enable row level security;
alter table funding.purchase enable row level security;
revoke all on all tables in schema funding from public, anon, authenticated;

create or replace function funding.has_access(p_email text)
returns boolean
language sql stable security definer set search_path = ''
as $$
  select exists (select 1 from funding.purchase p
                 where p.email = lower(p_email) and p.status = 'paid' and p.access_until > now());
$$;

-- A staff member found the payment in TWINT. Safe to call twice. A second purchase starts when the first
-- one ends. Returns the row only when this call opened the access.
create or replace function funding.confirm(p_id uuid, p_staff text)
returns setof funding.purchase
language plpgsql security definer set search_path = ''
as $$
declare
  v_email text;
  v_from  timestamptz;
begin
  select email into v_email from funding.purchase where id = p_id;
  if v_email is null then return; end if;
  perform pg_advisory_xact_lock(hashtext('funding:' || v_email));   -- two payments of one buyer at once
  select greatest(now(), max(access_until)) into v_from
    from funding.purchase where email = v_email and status = 'paid';
  return query
    update funding.purchase p
       set status = 'paid', paid_at = now(), changed_by = lower(p_staff),
           access_from = coalesce(v_from, now()),
           access_until = coalesce(v_from, now()) + make_interval(months => p.months)
     where p.id = p_id and p.status = 'pending' and events.is_staff_email(p_staff)
    returning p.*;
end $$;

-- Refund: the access closes.
create or replace function funding.revoke(p_id uuid, p_staff text)
returns void
language sql security definer set search_path = ''
as $$ update funding.purchase set status = 'revoked', changed_by = lower(p_staff)
      where id = p_id and events.is_staff_email(p_staff); $$;

revoke all on all functions in schema funding from public, anon, authenticated;

-- Buyers may create an account (sign-up gate), like members, the board and registered participants.
create or replace function events.may_sign_up(p_email text)
returns boolean
language sql stable security definer set search_path = ''
as $$
  select events.is_staff_email(p_email)
      or events.is_member_email(p_email)
      or events.is_board_email(p_email)
      or funding.has_access(p_email)
      or exists (select 1 from events.attendee a where lower(a.email) = lower(p_email) and a.has_access);
$$;
revoke all on function events.may_sign_up(text) from public, anon, authenticated;

-- Orders that were never paid are deleted after 30 days. Paid ones are accounting records and stay.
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
  delete from funding.purchase where status = 'pending' and created_at < now() - interval '30 days';
$$;
revoke all on function events.purge_old_usage() from public, anon, authenticated;
