-- Hub in three languages (7.12.2026): count clicks on the team page (team_click, ref = "email: <name>" or
-- "linkedin: <name>", staff only), on the membership page (membership_click, ref = "form-enterprise",
-- "form-institutes", "form-open", "form-tab", "book", "mail") and language switches (lang_switch,
-- ref = "<from>><to>", e.g. "de>fr"; "en>de only" when an English-only page was asked for German).
-- Page views of /de/, /fr/ and /en/ pages are counted as view, like every other page.
alter table events.metric drop constraint if exists metric_kind_check;
alter table events.metric add constraint metric_kind_check check (kind in (
  'view', 'register', 'ad_view', 'ad_click', 'mail_click', 'search', 'filter',
  'kn_topic', 'kn_search', 'kn_finder', 'home_click', 'booking_open', 'svc_click',
  'pl_story', 'pl_source', 'pl_vote', 'pl_filter', 'pl_search',
  'team_click', 'membership_click', 'lang_switch'));
