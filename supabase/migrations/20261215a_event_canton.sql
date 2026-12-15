-- Canton of an event's place, read by the sync from the map pin of the monday location column
-- (web/cantons.py). Drives the canton partner logo on event pages (config/canton_partners.json).
alter table events.event add column if not exists canton text;
