-- Supabase scheduler (pg_cron) jobs that start the GitHub workflows through the sync-trigger
-- function. Applied by hand to ig-wiki (not a migration: the local test database has no pg_cron).
-- Times are UTC. GitHub's own schedule proved unreliable for this repository, so it is not used.
-- Each call carries the trigger key (header x-trigger-key) from the Vault secret 'sfr_trigger_key', which must equal
-- the Edge Function secret TRIGGER_KEY. Create it once in the SQL editor, never in this file:
--   select vault.create_secret('<random key>', 'sfr_trigger_key');

create extension if not exists pg_cron;
create extension if not exists pg_net;

select cron.unschedule(jobname) from cron.job where jobname in ('sfr-events-sync', 'sfr-events-health', 'sfr-assembly-scan');

select cron.schedule('sfr-events-sync', '7,37 * * * *', $$
  select net.http_post(
    url := 'https://iudsjtrdtncqqhswcnfu.supabase.co/functions/v1/sync-trigger?source=cron&workflow=sync',
    headers := jsonb_build_object('Content-Type', 'application/json', 'x-trigger-key',
      (select decrypted_secret from vault.decrypted_secrets where name = 'sfr_trigger_key')),
    body := '{}'::jsonb,
    timeout_milliseconds := 10000)
$$);

select cron.schedule('sfr-events-health', '17 5 * * *', $$
  select net.http_post(
    url := 'https://iudsjtrdtncqqhswcnfu.supabase.co/functions/v1/sync-trigger?source=cron&workflow=health',
    headers := jsonb_build_object('Content-Type', 'application/json', 'x-trigger-key',
      (select decrypted_secret from vault.decrypted_secrets where name = 'sfr_trigger_key')),
    body := '{}'::jsonb,
    timeout_milliseconds := 10000)
$$);

-- Members' assembly library on SharePoint, read two minutes before each sync (deck function, ?scan=assemblies).
select cron.schedule('sfr-assembly-scan', '5,35 * * * *', $$
  select net.http_get(
    url := 'https://iudsjtrdtncqqhswcnfu.supabase.co/functions/v1/deck?scan=assemblies',
    headers := jsonb_build_object('x-trigger-key',
      (select decrypted_secret from vault.decrypted_secrets where name = 'sfr_trigger_key')),
    timeout_milliseconds := 60000)
$$);
