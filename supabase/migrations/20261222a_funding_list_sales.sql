-- Sale of access to the list of funding programmes, paid with TWINT. The function funding-list asks TWINT
-- about each payment and opens the access. Staff can also open or close an access by hand.
-- A buyer pays once and reads the programmes in Radicle's Funding Finder for a fixed number of months, with the email address
-- of the account that bought. Members read them at no extra cost, except start-ups with an annual fee of up to CHF 150: they buy too.
-- Only the edge function funding-list writes here; the function knowledge asks has_access. No visitor policies: nothing is reachable through the Data API.

create schema if not exists funding;
revoke all on schema funding from public;

-- One row: what is on sale. Change it with SQL, no deployment needed. enabled = false stops new orders;
-- access that was paid for stays open.
create table if not exists funding.offer (
  id            boolean primary key default true check (id),
  enabled       boolean not null default false,
  price_rappen  int not null check (price_rappen between 100 and 500000),   -- TWINT's limit is CHF 5,000
  months        int not null check (months between 1 and 36),
  vat_percent   numeric(4,2) not null default 8.1                            -- included in the price
);
insert into funding.offer (price_rappen, months) values (9000, 12) on conflict do nothing;

create table if not exists funding.purchase (
  id             uuid primary key default gen_random_uuid(),
  reference      text not null unique,                                       -- order number, sent to TWINT, e.g. FL-7K3QPM
  email          text not null check (email = lower(email)),
  name           text not null,
  company        text not null,
  amount_rappen  int not null,
  vat_percent    numeric(4,2) not null,
  months         int not null,
  status         text not null default 'pending' check (status in ('pending', 'paid', 'failed', 'revoked')),
  transaction_id text,                                                       -- TWINT's id of the order
  created_at     timestamptz not null default now(),                         -- also when the terms were accepted
  paid_at        timestamptz,                                                -- when the payment was confirmed
  changed_by     text,                                                       -- 'twint' or the staff member who opened or closed it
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

-- Start-up members with an annual fee of up to CHF 150, marked by the weekly copy of the member list (sync/members.py). Null: not known.
-- Only the yes or no is kept here, never the fee.
alter table events.member_item add column if not exists low_fee_startup boolean;

-- A member who has to buy the programmes: while the sale is on, everyone at a start-up member with an annual fee of up to CHF 150.
-- Someone whose domain also belongs to a member that need not pay, or whose fee is not known, does not have to.
create or replace function funding.must_buy(p_email text)
returns boolean
language sql stable security definer set search_path = ''
as $$
  select exists (select 1 from funding.offer where enabled)
     and not coalesce(events.is_staff_email(p_email), false)
     and coalesce((select bool_and(coalesce(i.low_fee_startup, false))
                     from public.crm_members m left join events.member_item i on i.item_id::text = m.item_id::text
                    where m.status in ('active', 'foundations - no voting rights')
                      and lower(m.domain) = lower(split_part(p_email, '@', 2))), false);
$$;

-- Who may read the programmes: buyers, and everyone with access to Knowledge who does not have to buy.
create or replace function funding.may_read(p_email text)
returns boolean
language sql stable security definer set search_path = ''
as $$ select funding.has_access(p_email) or (knowledge.can_read(p_email) and not funding.must_buy(p_email)); $$;

-- Opens the access of a pending order. Safe to call twice. A second purchase starts when the first one ends.
-- Returns the row only when this call opened the access. Called by confirm and confirm_payment only.
create or replace function funding.open_access(p_id uuid, p_by text)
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
       set status = 'paid', paid_at = now(), changed_by = lower(p_by),
           access_from = coalesce(v_from, now()),
           access_until = coalesce(v_from, now()) + make_interval(months => p.months)
     where p.id = p_id and p.status = 'pending'
    returning p.*;
end $$;

-- TWINT says an order is paid: the order must exist and the amount must match.
create or replace function funding.confirm_payment(p_reference text, p_amount int, p_transaction text)
returns void
language sql security definer set search_path = ''
as $$
  update funding.purchase set transaction_id = p_transaction
   where reference = p_reference and status = 'pending' and amount_rappen = p_amount;
  select count(*) from funding.purchase p, funding.open_access(p.id, 'twint')
   where p.reference = p_reference and p.status = 'pending' and p.amount_rappen = p_amount;
$$;

-- A staff member opens the access by hand.
create or replace function funding.confirm(p_id uuid, p_staff text)
returns setof funding.purchase
language sql security definer set search_path = ''
as $$ select o.* from funding.purchase p, funding.open_access(p.id, p_staff) o
       where p.id = p_id and events.is_staff_email(p_staff); $$;

-- A staff member closes the access.
create or replace function funding.revoke(p_id uuid, p_staff text)
returns void
language sql security definer set search_path = ''
as $$ update funding.purchase set status = 'revoked', changed_by = lower(p_staff)
      where id = p_id and events.is_staff_email(p_staff); $$;

revoke all on all functions in schema funding from public, anon, authenticated;

-- Sign-up gate. A buyer signs in before paying, so while the sale is on (funding.offer.enabled) anyone may create an
-- account. An account alone opens nothing: every function checks the email address on each call, and all tables have
-- row level security. With the sale off, only buyers with access join members, the board and registered participants.
create or replace function events.may_sign_up(p_email text)
returns boolean
language sql stable security definer set search_path = ''
as $$
  select events.is_staff_email(p_email)
      or events.is_member_email(p_email)
      or events.is_board_email(p_email)
      or funding.has_access(p_email)
      or exists (select 1 from funding.offer where enabled)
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
  delete from funding.purchase where status in ('pending', 'failed') and created_at < now() - interval '30 days';
$$;
revoke all on function events.purge_old_usage() from public, anon, authenticated;
