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
> Versions and package pins follow swxtrader (Django 6.1, Python 3.14,
> Node 26, PostgreSQL 18).
>
> Claude commits, Andreas pushes. Steps marked **Andreas** are done by
> Andreas (GitHub, root on eagle1, `docker/.env`, keychain). Anything that
> writes on eagle1 or deletes data needs Andreas' OK first. `.env` files and
> other files holding passwords are never read; only variable names.
>
> The old deploy path (subtree push to `backend-prod`, then GitHub Actions)
> is broken: the token it pulls with is rejected. Until step 39 a hotfix on
> production is done by hand: `git bundle` of the split, `git fetch` from
> the bundle and `merge --ff-only` in `~/wsbetswatch_app/src`, then build,
> `migrate`, `collectstatic`, HUP to the Gunicorn master. Pushes to
> `origin` trigger nothing until the workflow of step 37 is pushed.
>
> Production runs on the new eagle1 (Ubuntu 26.04, reinstalled 2026-12-20)
> in the old layout, restored by runbook 30 of the eagle1 project
> (`~/Documents/IT-Administration/eagle1`): `src/`, the venv on Python 3.14
> with gunicorn 23.0.0 installed by hand, the old unit from the reference
> tar. Phases 4 to 6 start from that state.

## Phase 4 — Prepare production

### 36. Production .env (Andreas)

- Rebuilt on 2026-12-21 from `docker/config/prod/.env.example`, line for line like the template (as dev's `.env` follows its own), with every value that is no secret filled in; the former file was kept as `.env.old` until Andreas had carried the secrets over, then deleted.
- Andreas fills in from `.env.old`: `SECRET_KEY`, `DB_PASSWORD`, `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` (in double quotes, it contains parentheses), `REDDIT_USERNAME`, `REDDIT_PASSWORD`; new: `ADMIN_EMAIL`, `EMAIL_HOST_PASSWORD` (mail password of `wsbetswatch`, the SMTP login on `mail.wsbetswat.ch:587`).
- Optional, as for swxtrader: aliases `server@wsbetswat.ch` and `noreply@wsbetswat.ch` to `wsbetswatch@wsbetswat.ch` in Virtualmin, so bounces reach a mailbox.
- The file must work for `set -a; source` and for systemd's `EnvironmentFile`: a value with `$` or backticks in single quotes.
- Check (Claude, no values shown): `env -i bash -c 'set -a; . ~/wsbetswatch_app/.env'` exits 0; the masked file matches the template; no variable is empty.

## Phase 5 — Cut-over

### 39. First deploy through the new workflow (Andreas)

- Ran 2026-12-21 10:34 UTC (884379d): all 8 steps green, readiness OK, 47 tests (6 skipped: `test_ship_lists`, dev only), no migrations; Django 6.1.4, gunicorn 26.2.0, the unit runs from `code/`; `/`, `/healthz/`, `/admin/login/` and the static files return 200.
- Open: Andreas logs in to the admin once.

### 40. Switch the nginx aliases (Andreas)

- Diff `/etc/nginx/sites-available/wsbetswat.ch.conf` against `docker/config/prod/nginx/wsbetswat.ch.conf`: only the header and the three alias lines (`/favicon.ico`, `/static/`, `/media/` into `data/`) may differ; anything else Virtualmin changed goes into the repo copy first. Then install the repo copy, `nginx -t`, reload.
- Check: CSS, JS, fonts and images return 200 from the new build.

### 41. Check the restricted Actions key

- The private key of the Actions key (`SHA256:873k4leo/hdscLnKg8vySsQ4tv1Srw1fd5zjEZegW7w`) exists only as the secret `PROD_SSH_KEY`; if it is lost or in doubt, a new pair replaces the secret and the `authorized_keys` line.
- Test with a throwaway key on the Mac (Claude, after OK): its public key goes into `authorized_keys` with `restrict` like the Actions line, but `command="echo forced"` so the test starts no deploy; a login with another command, with `-t` and with `-L` must only print `forced` (no shell, no pty, no port forwarding); then the line and the key pair are removed. That the Actions line names the right script shows the run of step 39.
- Check: `authorized_keys` holds again only the login key and the Actions line.

## Phase 6 — Cleanup after the first successful deploy

### 42. GitHub (Andreas)

- Revoke the personal access token from `~/wsbetswatch_app/src/.git/config`; delete the secrets of `wsbetswatch-backend` (`GHUB_TOKEN`, `PROD_SSH_KEY` with the key `github_ssh` that eagle1 no longer accepts, `PROD_HOST`, `PROD_USER`, `PROD_SSH_PORT`); archive `wsbetswatch-backend`.

### 43. Production (Claude, after OK)

- Archive `logs/` to `data/backups/logs-<date>.tgz`: the old app writes `logs/wsbetswatch.log` until its `LOG_DIR` changes in step 36, so the archive is taken only now.
- Delete `~/wsbetswatch_app/src/`, `~/wsbetswatch_app/deploy.sh`, `staticfiles/`, `media/` (after a last `rsync -a media/ data/media/`; empty on 2026-12-21), `logs/`.
- Check: the site still works; `git status` shows nothing untracked; `ls ~/wsbetswatch_app` shows only `.git`, `.github`, `.gitignore`, `.env`, `.venv`, `README.md`, `code`, `data`, `docker`.

### 44. Mac (Claude, after OK)

- Remove the remote `backend-prod`.
- Delete the old folders under `data/containers/` (`wsbetswatch-*`, including `wsbetswatch-code-server` and `wsbetswatch-django/claude` with its credentials); the archive `data/backups/data-20261219.tgz` stays.
- Remove old wsbetswatch images, containers and volumes if any exist.
- Delete `code/node_modules/` left from the old setup (the stack mounts the volume `web-node-modules` over it).
- Drop the `.gitignore` rules for the former service folders (`data/containers/wsbetswatch-*`).
- Check: `data/containers/` holds only `web`, `nginx`, `mkcert`, `pgadmin`.

## Not planned yet

Discussed point by point before any step is written:

- `ProtectSystem=strict` leaves `/home` writable (systemd hands `/home` to `ProtectHome=`, which the unit does not set): the gunicorn service can write `code/` and `.env`, and gunicorn 26 creates its control socket in `~/.gunicorn/`. `ProtectHome=read-only` would close it, with the control socket moved under `/run/wsbetswatch` or switched off; swxtrader's unit has the same gap.
- The test suite of the deploy logs into the production app log (`wsbetswatch.log`, e.g. "Stock TSLA not found" warnings of the tests).
- Every deploy prints npm's `allowScripts` warning for `@parcel/watcher` (optional dependency of sass, prebuilt binaries; its install script is not needed).
- `data/containers/web/host-mounts/.env.production`, the old copy of the production `.env`: keep or delete (Andreas decides; never read).
- Scraper back in operation: Reddit login data, hourly systemd timer `wsbetswatch-scrape.service`/`.timer` installed by Andreas, materialized view `reddit_hourly_ticker_aggregate` created by a `RunSQL` migration, dev data copied to production.
