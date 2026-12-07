-- Where the deck function's assembly scan looks: one row, filled by hand (values in sfr-hub-internal,
-- docs/assembly-documents.sql), so SharePoint identifiers stay out of the public repository.
create table if not exists events.doc_source (
  name     text primary key check (name in ('assembly')),
  drive_id text not null,
  folder   text not null
);
alter table events.doc_source enable row level security;
