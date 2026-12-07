-- Member list on the hub (About > Members, 7.12.2026). sync/members.py copies the active members of the
-- monday board Mitglieder once a week: name, company size (to leave out natural persons), website,
-- innovation groups, sector and the logo file, already shrunk for the web. web/build.py reads this
-- table and builds /de/members/, /fr/members/ and /en/members/. Organisations only, no people.
create table if not exists events.member_item (
  item_id      bigint primary key,           -- monday item on Mitglieder
  name         text not null,
  size         text,                          -- Company Size label; "Natural Person" is never shown
  website      text,
  igs          text[] not null default '{}',  -- monday IG labels (Aqua, Digi, P4F, ...)
  sector       text,
  logo_asset   text,                          -- monday asset id: the logo is downloaded again only when it changes
  logo_sha     text,                          -- sha256 of the original file: departments sharing one file share a tile
  logo         bytea,                         -- the file as published (SVG unchanged, raster as WebP)
  logo_ext     text,
  logo_dark    boolean not null default false,
  logo_problem text,                          -- why the logo could not be used (shown in the run, never published)
  synced_at    timestamptz not null default now()
);
alter table events.member_item enable row level security;
grant select, insert, update, delete on events.member_item to events_job;
drop policy if exists events_job_all on events.member_item;
create policy events_job_all on events.member_item for all to events_job using (true) with check (true);

-- Clicks on a member's logo (member_click, ref = the organisation's name).
alter table events.metric drop constraint if exists metric_kind_check;
alter table events.metric add constraint metric_kind_check check (kind in (
  'view', 'register', 'ad_view', 'ad_click', 'mail_click', 'search', 'filter',
  'kn_topic', 'kn_search', 'kn_finder', 'home_click', 'booking_open', 'svc_click',
  'pl_story', 'pl_source', 'pl_vote', 'pl_filter', 'pl_search',
  'team_click', 'membership_click', 'lang_switch', 'member_click'));
