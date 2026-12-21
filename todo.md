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
- swxtrader still pins the versions before 2026-12-21 (Django 6.1 and the rest, gunicorn 26.2.0 against 27.0.1 here, `@fontsource-utils/scss` ^0.2.2 against ^0.3.0, and the `allowScripts` denial of `@parcel/watcher` in `package.json`); both projects are meant to run the same pins. swxtrader's unit lacks the hardening of `wsbetswatch-gunicorn.service` as well.
- Install the hardened `wsbetswatch-gunicorn.service` on eagle1 (Andreas, as root; the deploy warns until then). Since 2026-12-21 the repo unit adds `ProtectHome=tmpfs` with code, venv and data/ bound read-only, `UMask=0077`, `PrivateTmp`, `PrivateDevices`, `NoNewPrivileges`, empty `CapabilityBoundingSet`, `RestrictSUIDSGID`, the `ProtectKernel*`, `ProtectControlGroups`, `ProtectClock`, `ProtectHostname`, `ProtectProc=invisible`, `ProcSubset=pid`, `MemoryDenyWriteExecute`, `RestrictNamespaces`, `RestrictRealtime`, `LockPersonality`, `SystemCallArchitectures=native`, `RestrictAddressFamilies` and `SystemCallFilter=@system-service ~@resources`: 1.4 OK in a systemd 257 test (8.7 EXPOSED installed). Left out on purpose (reasons in the unit): `RemoveIPC`, `PrivateUsers`, `IPAddressDeny`; `PrivateNetwork` and `RootDirectory` do not fit a web app. After the install: healthz, start page, admin login, the unit's journal and `systemd-analyze security`.
- Scraper back in operation (not now, Andreas on 2026-12-21: no time for wsbetswatch): Reddit login data, hourly systemd timer `wsbetswatch-scrape.service`/`.timer` installed by Andreas, materialized view `reddit_hourly_ticker_aggregate` created by a `RunSQL` migration, dev data copied to production.
