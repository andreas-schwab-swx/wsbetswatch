# Repository restructuring — TODO

**Status:** `active` · **Last reviewed:** 2026-12-21

> Plan to move wsbetswatch to the layout of swxtrader: one repository
> `wsbetswatch` with the Django project in `code/` and the Docker stack in
> `docker/`, production deployed from a sparse checkout. Steps in execution
> order. A finished step is deleted, not ticked; the others keep their
> numbers, so a gap means done. A new step takes a free number that keeps
> the order (`7a`).
>
> Reference for every "as in swxtrader": `~/Documents/Django/swxtrader`.
> Versions and package pins follow swxtrader (Django 6.1.4, Python 3.14,
> Node 26, PostgreSQL 18).
>
> Claude commits, Andreas pushes. Steps marked **Andreas** are done by
> Andreas (GitHub, root on eagle1, `docker/.env`, keychain). Anything that
> writes on eagle1 or deletes data needs Andreas' OK first. `.env` files and
> other files holding passwords are never read; only variable names.
>
> Production deploys through `.github/workflows/deploy.yml` on every push
> to `main` since 2026-12-21 (first run 884379d); the old layout, the
> repository `wsbetswatch-backend` and its token are gone.

## Phase 5 — Cut-over

### 39. First deploy through the new workflow (Andreas)

- Ran 2026-12-21 10:34 UTC (884379d): all 8 steps green, readiness OK, 47 tests (6 skipped: `test_ship_lists`, dev only), no migrations; Django 6.1.4, gunicorn 26.2.0, the unit runs from `code/`; `/`, `/healthz/`, `/admin/login/` and the static files return 200.
- Open: Andreas logs in to the admin once.

## Not planned yet

Discussed point by point before any step is written:

- Unhandled errors (HTTP 500) are not mailed in production: the `django` logger of `settings_prod.py` (file and console, `propagate: False`) replaces Django's default handlers and with them `mail_admins`, against the comment above `ADMINS` in `settings.py`.
- HSTS is sent twice: nginx (`max-age=63072000; includeSubDomains; preload`) and Django (one year).
- Major updates left out on 2026-12-21: gunicorn 27 (touches the unit's options), sass 2, `@fontsource-utils/scss` 0.3.
- swxtrader still pins the versions before 2026-12-21 (Django 6.1 and the rest); both projects are meant to run the same pins.
- `ProtectSystem=strict` leaves `/home` writable (systemd hands `/home` to `ProtectHome=`, which the unit does not set): the gunicorn service can write `code/` and `.env`, and gunicorn 26 creates its control socket in `~/.gunicorn/`. `ProtectHome=read-only` would close it, with the control socket moved under `/run/wsbetswatch` or switched off; swxtrader's unit has the same gap.
- The test suite of the deploy logs into the production app log (`wsbetswatch.log`, e.g. "Stock TSLA not found" warnings of the tests).
- Every deploy prints npm's `allowScripts` warning for `@parcel/watcher` (optional dependency of sass, prebuilt binaries; its install script is not needed).
- `data/containers/web/host-mounts/.env.production`, the old copy of the production `.env`: keep or delete (Andreas decides; never read).
- Scraper back in operation: Reddit login data, hourly systemd timer `wsbetswatch-scrape.service`/`.timer` installed by Andreas, materialized view `reddit_hourly_ticker_aggregate` created by a `RunSQL` migration, dev data copied to production.
