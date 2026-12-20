# wsbetswatch

Analysis of r/wallstreetbets: which stock tickers the subreddit mentions, how
often, and how the discussion around them develops hour by hour. Production
runs at <https://wsbetswat.ch>.

## Apps

- **stocks**: the ticker universe (`Stock`), loaded from the NASDAQ and NYSE
  listings by `import_stock_listings`.
- **reddit**: scraping r/wallstreetbets through the Reddit API (PRAW):
  `ScrapeRun`, `RedditPost`, `RedditComment`, `PostSnapshot`,
  `TickerMentionSnapshot` and the materialized view `HourlyTickerAggregate`.
  `reddit_scrape` is the hourly run, `reddit_scrape_historical` fills the past;
  the heatmap on `/` shows the result.
- **analysis**: aggregated ticker statistics (`TickerStats`).

## Stack

Django 6.1 with Django REST Framework, Python 3.14, PostgreSQL 18, Node 26
with Sass and Bootstrap for the static files. In development a Docker Compose
stack with nginx and mkcert certificates; in production Gunicorn behind nginx.

## Layout

```text
code/                        Django project wsbetswatch_django and the apps,
                             requirements.txt, package.json, static_src/
docker/
  compose.yml                the development stack
  .env                       development configuration (not committed)
  config/stack/              Dockerfiles, nginx.conf, dev/.env.example
  config/prod/               .env.example and the ship list for production
  config/logrotate/          log rotation rule (dev container and production)
  scripts/stack/             container entrypoints, shell.sh
  scripts/prod/              the production deploy (deploy.sh and its steps)
  scripts/mac/               trust-root-cert.sh, dump-dev-db.sh,
                             init/setup-host-venv.sh
data/                        local only, not committed: container data, backups
```

## Quick start (Mac)

1. Copy `docker/config/stack/dev/.env.example` to `docker/.env` and fill it in;
   the comment above each variable says what goes there.
2. `wsbetswatch.local` must resolve to `127.0.0.1` (`/etc/hosts`), or use a
   nip.io name such as `wsbetswatch.192-168-0-101.nip.io`
   (it must be in `ALLOWED_HOSTS` and `MKCERT_NAMES`).
3. Start the stack from `docker/`: `docker compose up -d`. The images are built
   on first start.
4. Trust the root CA mkcert created, once per machine:
   `./docker/scripts/mac/trust-root-cert.sh`
5. Fill the database: `docker compose exec web python manage.py migrate` for an
   empty one, or restore a dump (see the header of `dump-dev-db.sh`). Then
   `docker compose exec web python manage.py createsuperuser`.
6. Optional, for VS Code: `./docker/scripts/mac/init/setup-host-venv.sh`
   creates `.venv` in the repository root.

## Addresses

| What       | Where                                                    |
|------------|----------------------------------------------------------|
| Site       | <https://wsbetswatch.local:8443> (admin under `/admin/`) |
| Health     | <https://wsbetswatch.local:8443/healthz/>                |
| pgAdmin    | <https://127.0.0.1:5443> (this Mac only)                 |
| PostgreSQL | `127.0.0.1:5433` (this Mac only)                         |

The ports leave 443 and 5432 to the swxtrader stack on the same Mac.

## Everyday commands

From `docker/`:

```bash
docker compose exec web python -W error manage.py test   # test suite
docker compose exec web python manage.py reddit_scrape   # one scrape run
docker compose logs -f web                               # runserver output
./scripts/stack/shell.sh                                 # shell in a container
./scripts/mac/dump-dev-db.sh                             # dump to data/backups/
```

- A new package goes into `code/requirements.txt`; the web container installs
  it on its next start (`docker compose restart web`).
- The `npm` service rebuilds the CSS whenever a file in `code/static_src/scss/`
  changes.
- Logs: `data/containers/web/log/app.log`, rotated daily by the `logrotate`
  service.

## License

Copyright (C) 2025 softworx by andreas schwab
Licensed under GPL v3 - see LICENSE file or <https://www.gnu.org/licenses/>
