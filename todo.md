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

### 32. Deploy key for git on the server

- As `wsbetswatch` (Claude, after OK): `ssh-keygen -t ed25519` into `~/.ssh/` (the private key never leaves the server), `~/.ssh/config` entry for `github.com`, GitHub's host key in `known_hosts`.
- Andreas adds the public key to `wsbetswatch` as a read-only deploy key.
- Check: `git ls-remote git@github.com:andreas-schwab-swx/wsbetswatch.git` works as `wsbetswatch`.

### 33. Key for GitHub Actions

- Andreas creates an ed25519 key pair, stores the private key as secret `PROD_SSH_KEY` and sets `PROD_HOST`, `PROD_USER` (`wsbetswatch`), `PROD_SSH_PORT` if not 22.
- Claude (after OK) adds the public key to `~wsbetswatch/.ssh/authorized_keys` with `command="bash /home/wsbetswatch/wsbetswatch_app/docker/scripts/prod/deploy.sh",restrict`.
- Check: the entry is the only one with that key; tested in step 41.

### 34. Sparse checkout in ~/wsbetswatch_app

- Needs phases 2 and 3 pushed to `origin` (Andreas); without the workflow this push triggers nothing.
- As `wsbetswatch` (Claude, after OK): `git init`, remote `origin`, `fetch`, `sparse-checkout init --no-cone`, `set --stdin` from `docker/config/prod/prod-files.txt` of `origin/main`, checkout `main`; the existing `.venv`, `.env`, `deploy.sh`, `src/`, `logs/`, `staticfiles/`, `media/`, `backup/` do not collide. `data/` exists already and holds the two listing CSVs of `import_stock_listings` (`DATA_DIR`); they stay there.
- `rsync -a media/ data/media/`; move `backup/` to `data/backups/`; archive `logs/` to `data/backups/logs-<date>.tgz`. `staticfiles/` is not moved: the first deploy fills `data/staticfiles/`.
- Check: `git status` clean; `code/manage.py` present; `settings_dev.py`, `docker/compose.yml` absent.

### 35. Root steps on eagle1 (Andreas)

- `/etc/sudoers.d/wsbetswatch`: `wsbetswatch ALL=(root) NOPASSWD: /usr/bin/systemctl restart wsbetswatch-gunicorn.service`; `visudo -c`.
- `ALTER ROLE wsbetswatch CREATEDB;` as postgres.
- Create `/var/log/wsbetswatch_app`, owner `wsbetswatch` (missing on the new eagle1).
- Install `docker/config/logrotate/wsbetswatch_app` to `/etc/logrotate.d/wsbetswatch_app`.
- Install `docker/config/prod/wsbetswatch-gunicorn.service` to `/etc/systemd/system/`, `systemctl daemon-reload`; no restart (the venv still has the old packages).
- Check: `sudo -l -U wsbetswatch` lists exactly the one rule; `logrotate -d /etc/logrotate.d/wsbetswatch_app` without errors.

### 36. Production .env (Andreas)

- Put the value of `REDDIT_USER_AGENT` in double quotes (it contains parentheses).
- Add `DJANGO_SETTINGS_MODULE=wsbetswatch_django.settings.settings_prod`, the mail variables of step 23; set `STATIC_ROOT=/home/wsbetswatch/wsbetswatch_app/data/staticfiles`, `MEDIA_ROOT=/home/wsbetswatch/wsbetswatch_app/data/media`, `LOG_DIR=/var/log/wsbetswatch_app`, `DATA_DIR=/home/wsbetswatch/wsbetswatch_app/data` (if it points elsewhere), `ALLOWED_HOSTS=wsbetswat.ch,www.wsbetswat.ch`, `CSRF_TRUSTED_ORIGINS` and `CORS_ALLOWED_ORIGINS` both `https://wsbetswat.ch,https://www.wsbetswat.ch` (until now in `settings_prod.py`); drop `DJANGO_ENV`.
- The file must work for `set -a; source` and for systemd's `EnvironmentFile`.
- Check: `env -i bash -c 'set -a; . ~/wsbetswatch_app/.env'` exits 0 (no output of values).

## Phase 5 — Cut-over

### 37. GitHub workflow

- `.github/workflows/deploy.yml` as in swxtrader: on push to `main` and `workflow_dispatch`; the runner's OpenSSH; the ed25519 host key of the new eagle1 pinned (`ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBzBMdH0…`, compared with the eagle1 project before pinning; swxtrader on `origin/main` still pins the old one); `timeout-minutes: 30`; secrets `PROD_SSH_KEY`, `PROD_HOST`, `PROD_USER`, `PROD_SSH_PORT`; command `bash /home/wsbetswatch/wsbetswatch_app/docker/scripts/prod/deploy.sh`.
- Key exchange: eagle1 offers `mlkem768x25519-sha256` first and `curve25519-sha256` as fallback, so the runner's OpenSSH connects either way.
- Written only now: its push starts the first deploy (step 39).
- Check: `actionlint` or a YAML parse passes.

### 38. Clean venv

- Right before the first deploy (Claude, after OK): `python3 -m venv --clear ~/wsbetswatch_app/.venv`, `pip install -U pip wheel`; the deploy installs the requirements.
- Check: `pip list` shows only pip and wheel.

### 39. First deploy through the new workflow (Andreas)

- Andreas pushes `main` with the workflow of step 37 (or starts it by hand).
- Check: all 8 steps green in `/var/log/wsbetswatch_app/deploy.log`; `/` and `/healthz/` return 200; admin login works; the unit runs from `code/`.

### 40. Switch the nginx aliases (Andreas)

- Diff `/etc/nginx/sites-available/wsbetswat.ch.conf` against `docker/config/prod/nginx/wsbetswat.ch.conf`: only the header and the three alias lines (`/favicon.ico`, `/static/`, `/media/` into `data/`) may differ; anything else Virtualmin changed goes into the repo copy first. Then install the repo copy, `nginx -t`, reload.
- Check: CSS, JS, fonts and images return 200 from the new build.

### 41. Check the restricted Actions key

- Check: an SSH login with the Actions key and any other command still runs only `deploy.sh`; no shell, no port forwarding.

## Phase 6 — Cleanup after the first successful deploy

### 42. GitHub (Andreas)

- Revoke the personal access token from `~/wsbetswatch_app/src/.git/config`; delete the secret `GHUB_TOKEN`; archive `wsbetswatch-backend`.

### 43. Production (Claude, after OK)

- Remove the `github_ssh` line from `authorized_keys`.
- Delete `~/wsbetswatch_app/src/`, `~/wsbetswatch_app/deploy.sh`, `staticfiles/`, `media/` (after `data/media/` is verified), `logs/` (archived in step 34).
- Check: the site still works; `ls ~/wsbetswatch_app` shows only `.git`, `.github`, `.gitignore`, `.env`, `.venv`, `README.md`, `code`, `data`, `docker`.

### 44. Mac (Claude, after OK)

- Remove the remote `backend-prod`.
- Delete the old folders under `data/containers/` (`wsbetswatch-*`, including `wsbetswatch-code-server` and `wsbetswatch-django/claude` with its credentials); the archive `data/backups/data-20261219.tgz` stays.
- Remove old wsbetswatch images, containers and volumes if any exist.
- Delete `code/node_modules/` left from the old setup (the stack mounts the volume `web-node-modules` over it).
- Drop the `.gitignore` rules for the former service folders (`data/containers/wsbetswatch-*`).
- Check: `data/containers/` holds only `web`, `nginx`, `mkcert`, `pgadmin`.

## Not planned yet

Discussed point by point before any step is written:

- `data/containers/web/host-mounts/.env.production`, the old copy of the production `.env`: keep or delete (Andreas decides; never read).
- Scraper back in operation: Reddit login data, hourly systemd timer `wsbetswatch-scrape.service`/`.timer` installed by Andreas, materialized view `reddit_hourly_ticker_aggregate` created by a `RunSQL` migration, dev data copied to production.
