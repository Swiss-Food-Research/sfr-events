-- Media library on the Association page (16.12.2026): the SFR logo, the master slides and other brand files
-- for SFR staff and the board only. The files stay in one SharePoint folder (events.doc_source 'media',
-- filled by hand); the deck function's scan lists them into events.member_doc with board_only = true, and
-- hands out a short-lived link to staff (public.staff) and board members (events.board_member) only.
-- Members, participants and the public get 403.

-- Board members: the people ticked "SFR Vorstand" on the monday board People, copied by sync/board.py on
-- every sync. Only the email address (for the access check) and the monday item, never a name.
create table if not exists events.board_member (
  email          text primary key check (email = lower(email) and email like '%@%'),
  monday_item_id bigint not null,
  synced_at      timestamptz not null default now()
);
alter table events.board_member enable row level security;
grant select, insert, update, delete on events.board_member to events_job;
drop policy if exists events_job_all on events.board_member;
create policy events_job_all on events.board_member for all to events_job using (true) with check (true);

create or replace function events.is_board_email(p_email text)
returns boolean
language sql stable security definer set search_path = ''
as $$ select exists (select 1 from events.board_member b where b.email = lower(p_email)); $$;
revoke all on function events.is_board_email(text) from public, anon, authenticated;

-- Board members may create an account even when their organisation is not a member (sign-up gate).
create or replace function events.may_sign_up(p_email text)
returns boolean
language sql stable security definer set search_path = ''
as $$
  select events.is_staff_email(p_email)
      or events.is_member_email(p_email)
      or events.is_board_email(p_email)
      or exists (select 1 from events.attendee a where lower(a.email) = lower(p_email) and a.has_access);
$$;
revoke all on function events.may_sign_up(text) from public, anon, authenticated;

-- Media files as rows of events.member_doc: kind 'media', source 'media', board_only.
alter table events.member_doc add column if not exists board_only boolean not null default false;
alter table events.member_doc add column if not exists folder text;   -- subfolder in the media folder ('' = top)
alter table events.member_doc drop constraint if exists member_doc_kind_check;
alter table events.member_doc add constraint member_doc_kind_check
  check (kind in ('agenda', 'minutes', 'slides', 'financial', 'auditors', 'votes', 'report', 'media'));
alter table events.member_doc drop constraint if exists member_doc_source_check;
alter table events.member_doc add constraint member_doc_source_check check (source in ('manual', 'scan', 'media'));
-- a board-only file is never public
alter table events.member_doc drop constraint if exists member_doc_board_not_public;
alter table events.member_doc add constraint member_doc_board_not_public check (not (board_only and public));

alter table events.doc_source drop constraint if exists doc_source_name_check;
alter table events.doc_source add constraint doc_source_name_check check (name in ('assembly', 'media'));
