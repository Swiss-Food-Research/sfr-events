-- Members' assemblies found on SharePoint (deck function, GET /deck?scan=assemblies, twice an hour).
-- Each dated folder (YYMMDD) in the assembly library is one assembly; its files become rows of
-- events.member_doc with the assembly's date and a kind read from the file name. Rows entered by hand
-- (source 'manual') are never changed by the scan.

create table if not exists events.assembly (
  assembly_date date primary key,
  folder        text not null,
  item_id       text not null,
  seen_at       timestamptz not null default now()
);
alter table events.assembly enable row level security;
grant select on events.assembly to events_job;
drop policy if exists events_job_read on events.assembly;
create policy events_job_read on events.assembly for select to events_job using (true);

alter table events.member_doc add column if not exists assembly_date date;
alter table events.member_doc add column if not exists kind text
  check (kind in ('agenda', 'minutes', 'slides', 'financial', 'auditors', 'votes', 'report'));
alter table events.member_doc add column if not exists source text not null default 'manual'
  check (source in ('manual', 'scan'));
alter table events.member_doc add column if not exists modified_at timestamptz;
create index if not exists member_doc_assembly on events.member_doc (assembly_date);

-- The rows entered by hand on 7 December 2026 (keys ga-<year>-<kind>): date and kind from the key.
update events.member_doc d set kind = split_part(d.key, '-', 3), assembly_date = v.d
from (values (2026, date '2026-09-07'), (2025, date '2025-09-08'), (2024, date '2024-09-10'),
             (2023, date '2023-09-19'), (2022, date '2022-06-01'), (2021, date '2021-04-29'),
             (2020, date '2020-10-06'), (2019, date '2019-03-21'), (2018, date '2018-03-22'),
             (2017, date '2017-03-15')) v(y, d)
where d.key ~ '^ga-\d{4}-[a-z]+$' and split_part(d.key, '-', 2)::int = v.y and d.assembly_date is null;
update events.member_doc set kind = 'report' where key ~ '^annual-report-' and kind is null;

-- Last scans (for the operations log and the 5-minute gap between scans).
create table if not exists events.doc_scan (
  id     bigint generated always as identity primary key,
  at     timestamptz not null default now(),
  ok     boolean not null,
  note   jsonb
);
alter table events.doc_scan enable row level security;
grant select on events.doc_scan to events_job;
drop policy if exists events_job_read on events.doc_scan;
create policy events_job_read on events.doc_scan for select to events_job using (true);
