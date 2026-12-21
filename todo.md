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

## Not planned yet

Discussed point by point before any step is written:

- sass 2, left out on 2026-12-21: it cannot build Bootstrap 5.3.9 (it changed the color functions: `Undefined operation "red(#2280b7) > 0"` in `bootstrap/scss/_functions.scss`); it waits for a Bootstrap that supports it (6.0.0-alpha.2 as of 2026-12-21).
- swxtrader still pins the versions before 2026-12-21 (Django 6.1 and the rest, gunicorn 26.2.0 against 27.0.1 here, `@fontsource-utils/scss` ^0.2.2 against ^0.3.0); both projects are meant to run the same pins.
- Further hardening of `wsbetswatch-gunicorn.service`: `systemd-analyze security` rates it 8.7 EXPOSED after `ProtectHome=read-only` (2026-12-21); open are e.g. `NoNewPrivileges`, `PrivateTmp`, `PrivateDevices`, the `ProtectKernel*` and `ProtectControlGroups` options, `RestrictAddressFamilies`, `SystemCallFilter`. swxtrader's unit lacks `ProtectHome` as well.
- The test suite of the deploy logs into the production app log (`wsbetswatch.log`, e.g. "Stock TSLA not found" warnings of the tests).
- Every deploy prints npm's `allowScripts` warning for `@parcel/watcher` (optional dependency of sass, prebuilt binaries; its install script is not needed).
- `data/containers/web/host-mounts/.env.production`, the old copy of the production `.env`: keep or delete (Andreas decides; never read).
- Scraper back in operation: Reddit login data, hourly systemd timer `wsbetswatch-scrape.service`/`.timer` installed by Andreas, materialized view `reddit_hourly_ticker_aggregate` created by a `RunSQL` migration, dev data copied to production.
