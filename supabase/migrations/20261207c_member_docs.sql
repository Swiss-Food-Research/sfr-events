-- Association page (About > Association, 7.12.2026): documents of the members' assembly that only members
-- may open (minutes, presentations, financial and auditors' reports), and the odd public file too large
-- for the repository. The files stay in SharePoint (site team2, library of the members' assembly); the
-- deck function hands out a short-lived link after checking access, as for presentations. The rows
-- themselves (drive and item of each file) are kept in sfr-hub-internal, docs/assembly-documents.sql.
create table if not exists events.member_doc (
  key       text primary key check (key ~ '^[a-z0-9-]{3,60}$'),   -- referenced by config/association.json
  drive_id  text not null,
  item_id   text not null,
  filename  text not null,
  public    boolean not null default false,                       -- true: anyone may open it
  label     text
);
alter table events.member_doc enable row level security;
grant select on events.member_doc to events_job;
drop policy if exists events_job_read on events.member_doc;
create policy events_job_read on events.member_doc for select to events_job using (true);
