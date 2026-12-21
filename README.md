# sfr-website

The code behind the Swiss Food Research hub at www.swissfoodresearch.ch.

* **Home** (`/`): the next SFR and Innovation Group events, Pulse's top stories of the week,
  a free 1:1 session, Radicle and the newsletter.
* **Services** (`/services/`): the SFR services, found by need, with a detail view per service and
  a page of its own for each at `/<lang>/services/<id>/`.
* **Events** (`/events/`): upcoming events, the archive back to 2015 and the presentation decks for
  members and participants. One page per event at `/events/<slug>/`.
* **Radicle – Knowledge** (`/knowledge/`): topic articles, funded projects and a funding finder,
  for members and staff.
* **Pulse** (`/pulse/`): AI-curated agro-food news with links to the originals, for signed-in members.

## How it works

A GitHub Actions job reads the event boards on monday.com, stores them in a Supabase database and
builds a static site, which GitHub Pages serves. The job runs whenever an event changes and every
30 minutes as a backstop. Service texts come from the SFR Service Catalogue 2027, knowledge from
radicle and news from [Swiss-Food-Research/sfr-pulse](https://github.com/Swiss-Food-Research/sfr-pulse).

The public pages carry public content only. Presentations, Radicle and Pulse load after sign-in
from Supabase functions that check each request against SFR membership and event registrations.
No member or participant data is kept in this repository.

Search engines and AI assistants find the public pages through `robots.txt`, `sitemap.xml` and
`llms.txt`, written with every build; pages carry canonical links and schema.org data (organisation,
services, events).

The site loads nothing from third parties. A small counter records page views and clicks without
cookies, IP addresses or email addresses; the [Privacy page](https://www.swissfoodresearch.ch/privacy/)
describes it.

## Layout

* `sync/rules.py`: business rules (types, publishing, access statuses, matching)
* `sync/monday.py`: reads the monday boards (read-only)
* `sync/translate.py`: English translation via the Claude API
* `sync/run.py`: the sync itself
* `sync/knowledge.py`: copy for the knowledge tab
* `web/`: page build (`build.py`) and static assets (styles, scripts, logo, fonts)
* `config/`: `home.json` (home page), `ads.json` (events-list ads), `logo_wall.json`, `pulse.json`
* `supabase/migrations/`: database schema and access functions
* `supabase/functions/`: edge functions for presentations, knowledge, Pulse, sign-in emails and the sync start

## Local development

```
pip install -r requirements.txt
pytest -q                                         # unit tests
TEST_DB_URL="host=... dbname=sfrtest" pytest -q   # plus database tests on a throwaway Postgres
MONDAY_TOKEN=... SUPABASE_DB_URL=... python -m sync.run --dry-run
```

## Internal documentation

Operations, secrets, data rules, the editing handbook and open items live in the private repository
`Swiss-Food-Research/sfr-hub-internal`, for SFR staff. A change to how the hub behaves updates that
documentation in the same piece of work.
