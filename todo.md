# Repository restructuring — TODO

**Status:** `active` · **Last reviewed:** 2026-12-19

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
> From step 7 on, the old subtree push (`backend-prod`) no longer works:
> until step 39 a hotfix on production is done by hand. Pushes to `origin`
> trigger nothing until the workflow of step 37 is pushed.

## Phase 0 — Preparation

### 1. Deploy the two pending fixes (Andreas)

- Commits `de82186` (home page HTTP 500) and `a8cd511` (deploy log, Gunicorn reload, log timestamps) are on `main` but not on production, which runs `57da59b`.
- `git subtree push --prefix=code/backend backend-prod main` (not `--set-upstream`).
- Check: `https://wsbetswat.ch/` returns 200 with the empty-state notice; `~/wsbetswatch_app/logs/deploy.log` shows the run.

### 2. Back up the repository

- `git bundle create data/backups/wsbetswatch-<date>.bundle --all`; add `data/backups/` to the current (still untracked) `.gitignore` first.
- Check: `git bundle verify` passes.

### 3. Dump the dev database

- No wsbetswatch container, image or volume exists on the Mac today; start only the database on the existing bind mount (`docker compose -f docker/compose.yml up -d wsbetswatch-postgres`).
- `docker compose exec -T wsbetswatch-postgres pg_dump -U postgres -Fc wsbetswatchdb > data/backups/wsbetswatchdb-<date>.dump` (socket auth inside the container, no password needed).
- This dev database (503 MB) is the only copy of the Reddit data; production has none.
- Check: `pg_restore --list` reads the dump; row counts of `ScrapeRun`, `RedditPost`, `PostSnapshot`, `TickerMentionSnapshot` noted for step 25.

### 4. Archive data/

- Stop the stack (`down` without `-v`), then `tar czf data/backups/data-<date>.tgz --exclude=data/backups data`, mode `600`.
- The archive holds secrets (both `.env` files in `host-mounts`, `.credentials.json`): it stays local and is never uploaded.
- Check: `tar tzf` lists `wsbetswatch-postgres/db`, `wsbetswatch-django/host-mounts`, `wsbetswatch-pgadmin`.

## Phase 1 — Repository

### 5. Clean the history with git filter-repo

- Remove from every commit: `data/containers/wsbetswatch-django/log/app.log.1`, `app.log.2`, `app.log.3`, `.claude/settings.local.json`.
- Copy `.claude/settings.local.json` aside first and restore it afterwards: the rewrite removes formerly tracked files from the working tree (the logs are in the archive of step 4).
- Run git-filter-repo in a throwaway container (repository mounted), nothing installed on the Mac; delete the container and its image afterwards.
- filter-repo drops the remotes: re-add `backend-prod`.
- Check: `git log --all -- <paths>` is empty; still 42 commits on `main`; `git fsck` clean; no git-filter-repo container or image left.

### 6. Create the repository wsbetswatch (Andreas)

- Private, empty (no README, no licence), `andreas-schwab-swx/wsbetswatch`.
- Claude adds `origin` = `git@github.com:andreas-schwab-swx/wsbetswatch.git`; Andreas pushes `main` with `-u`.
- Check: `git status` shows `main` tracking `origin/main`.

## Phase 2 — Structure in dev

Each step ends in a commit with the stack starting and the tests green; steps 12 and 13 may land together.

### 7. Move code/backend to code/

- `git mv` everything from `code/backend/` to `code/`.
- Delete `code/backend/.github/` (old workflow and `DEPLOYMENT_SETUP.md`) instead of moving it: at the root of the new repository it would run on every push. `.github/` comes back in step 37.
- Adjust every path reference (`grep -rn "code/backend"`): compose mounts, entrypoint, `deploy.sh`, `CLAUDE.md`, `README.md`.
- Remove the symlink `code/backend/.venv -> /.venv`.
- Check: `grep -rn "code/backend"` finds nothing outside git history; stack starts; tests green.

### 8. One tracked .gitignore at the root

- Remove the line that ignores `.gitignore` itself; merge `code/backend/.gitignore` into the root file and delete it.
- Rules: `.env`, `.env.keys`, `*.pem`; `data/containers/web/`, `db/`, `nginx/`, `mkcert/`, `pgadmin/`; `data/backups/`; `.venv/`, `node_modules/`, `__pycache__/`, `*.log`, `db.sqlite3`; `.vscode/`, `.claude/settings.local.json`, `.DS_Store`; `code/static/`; production paths `/data/staticfiles/`, `/data/media/`, `/.env`, `/.venv/`.
- Check: `git ls-files -ci --exclude-standard` is empty; `git status` clean after a stack run and a build.

### 9. Track settings_dev.py

- Before adding, check by names and counts only (no values) that it holds no literal secret: `SECRET_KEY` must come from `env(...)`.
- Remove its ignore rule; add the file.
- Check: the secret check passes; a fresh clone starts with `settings_dev`.

### 10. static/ as pure build output

- `git mv code/static/img code/static_src/img`; the build copies `static_src/img` to `static/img`.
- `git rm --cached -r code/static/webfonts` (the build copies them from `node_modules`); `code/static/` is ignored (step 8).
- Rewrite `static_src/scripts/build-static.sh` from zsh to POSIX `sh` (it must run in the Alpine `npm` container and on production).
- Check: `npm run build` creates `static/css`, `static/js`, `static/webfonts`, `static/img`; logo, favicon and og-image load.

### 11. Delete leftovers

- `code/db.sqlite3` (empty, untracked), `code/static_src/js/main.js` (never shipped, never referenced), `code/README.md` (the root README covers it).
- Check: no template or script references `main.js`.

### 12. code/requirements.txt with fixed versions

- One file, the only Python dependency list; delete `docker/config/wsbetswatch-django-requirements.txt`.
- Direct dependencies: `django`, `djangorestframework`, `django-cors-headers`, `django-environ`, `django-extensions`, `psycopg2-binary`, `gunicorn`, `requests`, `praw`, `numpy`; pins taken from swxtrader's `code/requirements.txt` where shared (`django==6.1.x`, `gunicorn==26.2.0`, …), `praw` pinned to its current release.
- Transitive dependencies pinned too, each with a `# needed by` comment, as in swxtrader.
- Not carried over (unused): `chromadb`, `scipy`, `webauthn`, `pillow`, `tqdm`, `pygments`, `beautifulsoup4`, `python-dotenv`, `Werkzeug`, `pyOpenSSL`, `djlint`.
- Every pin must install on Python 3.12 (eagle1 until the server move) and 3.14.
- Check: fresh venvs on 3.12 and 3.14 install without a compiler; `manage.py check`.

### 13. Upgrade to Django 6.1 and Python 3.14

- Work through the release notes 6.0 and 6.1 (removed and deprecated APIs); `DEFAULT_AUTO_FIELD` is already `BigAutoField`.
- Check: tests green on 3.14 with `python -W error::DeprecationWarning manage.py test`; `makemigrations --check` reports no changes.

### 14. package.json and lockfile

- `code/package.json` is the only Node list: drop `@anthropic-ai/claude-code` and `@openai/codex`; delete `docker/config/wsbetswatch-django-package.json`.
- Track `code/package-lock.json` (remove its ignore rule).
- Check: `npm ci && npm run build` succeed.

### 15. docker/ folders and file names

- Folders: `docker/config/stack/`, `docker/config/prod/`, `docker/config/logrotate/`, `docker/scripts/stack/`, `docker/scripts/prod/`, `docker/scripts/mac/`.
- Files: `config/stack/web.Dockerfile`, `config/stack/mkcert.Dockerfile`, `config/stack/nginx.conf`, `scripts/stack/web-entrypoint.sh`, `scripts/stack/mkcert-entrypoint.sh`, `scripts/stack/shell.sh` (path to `compose.yml` as in swxtrader), `scripts/mac/trust-root-cert.sh`.
- Remove: code-server (service, Dockerfile, entrypoint), `.devcontainer/`, the nginx Dockerfile and entrypoint, the nginx template `docker/config/wsbetswatch-nginx-default.conf`.
- Check: `grep -rnE "wsbetswatch-(django|postgres|nginx|mkcert|pgadmin|code-server)" docker .github code` finds nothing.

### 16. web image as in swxtrader

- `python:3.14-trixie`; Node 26 via NodeSource `setup_26.x`; `C.UTF-8`; no `cron`, `gcc`, `locales`; `PYTHONUNBUFFERED=1`.
- `VIRTUAL_ENV=/opt/venv` and `PATH` in the image; the venv is built from `code/requirements.txt` through `additional_contexts: code: ../code`.
- `npm ci` from the lockfile into `/code/node_modules`, which seeds the volume `web-node-modules`.
- No Claude Code, no Codex.
- Entrypoint: host-mounts links for the zsh files only; `pip install -q -r /code/requirements.txt` on every start; no copy of `package.json`, no static skeleton, no `/code/.venv` link.
- Remove the volume `wsbetswatch-django-venv` from `compose.yml`.
- Check: `docker compose exec web python -c "import django"` works without activation; a changed `requirements.txt` takes effect after a restart.

### 17. npm and logrotate services

- `npm`: `node:26-alpine`, `npm install && npm run dev`, mounts `../code:/code` and `web-node-modules:/code/node_modules`.
- `logrotate`: as swxtrader's `logrotate.Dockerfile`, rule `docker/config/logrotate/wsbetswatch_app` (step 22) applied to `data/containers/web/log`.
- Check: a change to an SCSS file rebuilds `static/css`; `logrotate -d` in the container lists the app logs.

### 18. mkcert as in swxtrader

- Builder `golang:1.25-alpine3.23` with tag lookup and checkout in one `RUN`; final image `alpine:3.23`.
- Names from `MKCERT_NAMES` in `docker/.env` (today's list without `code-server.wsbetswatch.local`); hostname `wsbetswatch-${MACHINE_NAME}` names the root CA.
- Root CA persisted in `data/containers/mkcert/caroot`; output `data/containers/nginx/certs/wsbetswatch.pem`, `wsbetswatch-key.pem`, `rootCA.pem`, `rootCA.cer`.
- Check: `openssl x509 -noout -ext subjectAltName` lists every name; the root CA subject contains the machine name.

### 19. nginx as in swxtrader

- Official `nginx:1.29-alpine`, `./config/stack/nginx.conf` mounted read-only; no own image, no entrypoint.
- Based on the active `data/containers/wsbetswatch-nginx/conf.d/default.conf` (its pgAdmin block, not the template's).
- Upstreams `web:8000` and `pgadmin:80`; certificate `wsbetswatch.pem`; `server_name wsbetswatch.local`; Docker DNS resolver `127.0.0.11`; no port 80, no 8443 block.
- `depends_on: mkcert: condition: service_completed_successfully`.
- Check: `nginx -t` in the container; `https://wsbetswatch.local` and pgAdmin on `https://127.0.0.1:5443` work.

### 20. compose.yml: names, networks, ports, database

- `name: wsbetswatch`; no `container_name`; images `swx/wsbetswatch-<service>:<version>` with `pull_policy: never`; `init: true` for `web`.
- Networks `internal` (all) and `public` (nginx only).
- Ports: nginx `443` on all interfaces and `127.0.0.1:5443` (pgAdmin); db `127.0.0.1:5432`; no port for `web`; no `5050`, `80`, `8443`.
- db: volume `db-data:/var/lib/postgresql`, `--locale=C.UTF-8`; drop the empty `initdb` mount.
- Database and pgAdmin credentials and the pgAdmin e-mail only as `${…}` from `docker/.env`.
- Check: `docker compose config` resolves; `lsof -iTCP -sTCP:LISTEN` on the Mac shows only the intended binds; `grep -niE "password|@" docker/compose.yml` shows only `${…}`.

### 21. Configuration through environment variables

- Remove the auto-loader in `settings/__init__.py`; `DJANGO_SETTINGS_MODULE` selects `settings_dev` or `settings_prod`.
- `REQUIRED_ENV_VARS` check as in swxtrader: a missing or empty variable stops Django at start with its name.
- `web.environment` passes the variables from `docker/.env` (no `compose-declarations.yml`).
- `docker/config/stack/dev/.env.example` and `docker/config/prod/.env.example`: names and comments only, no values.
- Check: starting without a required variable fails with its name; the old `host-mounts/.env` is no longer read.

### 22. Logging with WatchedFileHandler and logrotate

- Every file handler in `settings_dev.py` and `settings_prod.py` becomes `logging.handlers.WatchedFileHandler`; the `timestamped` formatter stays.
- `LOG_DIR`: dev `/var/log/wsbetswatch` (mounted from `data/containers/web/log`), production `/var/log/wsbetswatch_app`.
- `docker/config/logrotate/wsbetswatch_app` as swxtrader's rule: `su wsbetswatch wsbetswatch`, `create 0644`, `daily`, `rotate 60`, `dateext`, `dateyesterday`, `compress`, `delaycompress`, `missingok`, `notifempty`.
- Check: a forced rotation in the logrotate container moves the file and the app keeps writing into the new one.

### 23. /healthz/ and mail settings

- `/healthz/` as swxtrader's `health.py`.
- `ADMINS`, `SERVER_EMAIL`, `DEFAULT_FROM_EMAIL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` from the environment (names as in swxtrader).
- Check: a test for `/healthz/` returning 200; `mail_admins` works with the dev mail backend.

### 24. Fill docker/.env (Andreas)

- From `docker/config/stack/dev/.env.example`, with the values of `data/containers/wsbetswatch-django/host-mounts/.env`, new dev passwords for database and pgAdmin, `MKCERT_NAMES`, `MACHINE_NAME`.
- `host-mounts/.env.production` stays untouched until Andreas decides about it.
- Check: `docker compose config` reports no missing variable.

### 25. Move local data and restore the database

- Move `data/containers/wsbetswatch-django/{host-mounts,log,data}` to `data/containers/web/`, `data/containers/wsbetswatch-pgadmin` to `data/containers/pgadmin`.
- In `web/host-mounts`, delete `.swx_claude.json` and `.swx_claude.json.backup`; delete the old `.env` there after step 24 (Andreas' OK).
- Build and start the stack; `pg_restore` the dump of step 3 into `db-data`.
- Check: row counts equal those noted in step 3; site and admin work on `https://wsbetswatch.local`.

### 26. Trust the new root CA (Andreas)

- `docker/scripts/mac/trust-root-cert.sh`; remove the old `mkcert root@wsbetswatch-mkcert` from the keychain.
- Check: browser shows no certificate warning on `https://wsbetswatch.local`.

### 27. Mac helper scripts

- `docker/scripts/mac/init/setup-host-venv.sh` as in swxtrader (venv `.venv` in the repo root from `code/requirements.txt`, for VS Code).
- `docker/scripts/mac/dump-dev-db.sh`: `pg_dump -Fc` of the dev database to `data/backups/wsbetswatchdb-<timestamp>.dump` through `docker compose exec db`.
- Check: both scripts run; the dump passes `pg_restore --list`.

### 28. README.md and CLAUDE.md

- `README.md`: basic project information only (purpose, apps, quick start with the new layout), no emojis.
- `CLAUDE.md`: only correct what is wrong in the project part: work on the Mac with `docker compose exec web …`, `code/`, services `web`/`db`/`nginx`/`mkcert`/`pgadmin`/`npm`/`logrotate`, versions, `docker/.env`, deploy flow, commit yes and push never, `sync-files.sh` before commits that add or remove files.
- Check: neither file mentions `code/backend`, the DevContainer or `wsbetswatch-django`.

## Phase 3 — Deploy files in the repository

### 29. Ship lists for the sparse checkout

- From swxtrader: `docker/scripts/mac/sync-files.sh` with `ENV_SCRIPTS` = production only; `docker/scripts/prod/sync-prod-files.sh` with `ENV_PATHS` = `docker/config/prod/*`, `docker/scripts/prod/*`, `.github/*`; lists `docker/config/prod/prod-files.txt` and `docker/config/stack/dev/dev-files.txt`.
- `DEV_ONLY`: `.claude/*`, `CLAUDE.md`, `todo.md`, `docker/compose.yml`, `docker/config/stack/*`, `docker/scripts/stack/*`, `docker/scripts/mac/*`, `docker/scripts/prod/sync-prod-files.sh`, `code/wsbetswatch_django/settings/settings_dev.py`.
- Guard test `code/wsbetswatch_django/tests/test_ship_lists.py` from swxtrader's `core/tests/test_ship_lists.py`; it runs in `web` through the `/workspace` mount.
- Check: guard green; deleting one entry from `prod-files.txt` turns it red with the hint to run `sync-files.sh`.

### 30. Deploy scripts

- `docker/scripts/prod/deploy.sh`, `deploy_base.sh`, `deploy_step1.sh`, `deploy_step2.sh` from swxtrader, without background services, unit watch, held-down services and vitest.
- `deploy_base.sh`: `PROJECT_DIR=/home/wsbetswatch/wsbetswatch_app`, `CODE_DIR`, `VENV_DIR`, `ENV_FILE`, `LOG_FILE=/var/log/wsbetswatch_app/deploy.log`, `REPO_URL=git@github.com:andreas-schwab-swx/wsbetswatch.git`, `SYSTEMD_SERVICE=wsbetswatch-gunicorn.service`, `PROD_LIST`.
- Steps 1 to 8: fetch and sparse checkout, pull, `pip install`, `npm ci` and build, `migrate` (on failure: mail and rollback), `collectstatic`, restart and readiness, Django tests under `nice` (on failure: mail, exit 70).
- Before `migrate`, wait while `wsbetswatch-scrape.service` is active (no-op until the timer exists).
- Restart with exactly `sudo systemctl restart wsbetswatch-gunicorn.service` (must match the sudoers rule); no `sudo cp` of the unit: warn when `docker/config/prod/wsbetswatch-gunicorn.service` differs from `/etc/systemd/system/wsbetswatch-gunicorn.service`.
- `readiness.sh` (unit active, 3 workers, `/healthz/` 200 through the socket) and `run-django-tests.sh` from swxtrader.
- Delete the old `code/deploy.sh`.
- Check: `bash -n` on every script; swxtrader's readiness test adapted and green.

### 31. Production config files

- `docker/config/prod/wsbetswatch-gunicorn.service`: `WorkingDirectory=…/code`, `EnvironmentFile=…/.env`, `After=`/`Requires=postgresql.service`, `StartLimitIntervalSec`/`StartLimitBurst`, `RestartSec=5`, `KillMode=mixed`; gunicorn `--workers 3 --timeout 60 --max-requests 1000 --max-requests-jitter 100 --graceful-timeout 30 --worker-tmp-dir /dev/shm`; `Group=www-data` with `--umask 0007`; `ExecReload` HUP; `ProtectSystem=strict`, `ReadWritePaths=` `data/`, `/var/log/wsbetswatch_app`, `/run/wsbetswatch`, `/tmp`.
- `docker/config/prod/nginx/wsbetswat.ch.conf`: copy of the live vhost with the `alias` paths of step 40.
- Check: `systemd-analyze verify` on the unit file passes.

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
- As `wsbetswatch` (Claude, after OK): `git init`, remote `origin`, `fetch`, `sparse-checkout init --no-cone`, `set --stdin` from `docker/config/prod/prod-files.txt` of `origin/main`, checkout `main`; the existing `.venv`, `.env`, `src/`, `logs/`, `staticfiles/`, `media/`, `backup/` do not collide.
- `rsync -a media/ data/media/`; move `backup/` to `data/backups/`; archive `logs/` to `data/backups/logs-<date>.tgz`. `staticfiles/` is not moved: the first deploy fills `data/staticfiles/`.
- Check: `git status` clean; `code/manage.py` present; `settings_dev.py`, `docker/compose.yml` absent.

### 35. Root steps on eagle1 (Andreas)

- `/etc/sudoers.d/wsbetswatch`: `wsbetswatch ALL=(root) NOPASSWD: /usr/bin/systemctl restart wsbetswatch-gunicorn.service`; `visudo -c`.
- `ALTER ROLE wsbetswatch CREATEDB;` as postgres.
- `/var/log/wsbetswatch_app`: remove the stale files of UID 1008, owner `wsbetswatch`.
- Install `docker/config/logrotate/wsbetswatch_app` to `/etc/logrotate.d/wsbetswatch_app`.
- Install `docker/config/prod/wsbetswatch-gunicorn.service` to `/etc/systemd/system/`, `systemctl daemon-reload`; no restart (the venv still has the old packages).
- Check: `sudo -l -U wsbetswatch` lists exactly the one rule; `logrotate -d /etc/logrotate.d/wsbetswatch_app` without errors.

### 36. Production .env (Andreas)

- Put the value of `REDDIT_USER_AGENT` in double quotes (it contains parentheses).
- Add `DJANGO_SETTINGS_MODULE=wsbetswatch_django.settings.settings_prod`, the mail variables of step 23; set `STATIC_ROOT=/home/wsbetswatch/wsbetswatch_app/data/staticfiles`, `MEDIA_ROOT=/home/wsbetswatch/wsbetswatch_app/data/media`, `LOG_DIR=/var/log/wsbetswatch_app`; drop `DJANGO_ENV`.
- The file must work for `set -a; source` and for systemd's `EnvironmentFile`.
- Check: `env -i bash -c 'set -a; . ~/wsbetswatch_app/.env'` exits 0 (no output of values).

## Phase 5 — Cut-over

### 37. GitHub workflow

- `.github/workflows/deploy.yml` as in swxtrader: on push to `main` and `workflow_dispatch`; the runner's OpenSSH; eagle1's host key pinned (the one swxtrader pins); `timeout-minutes: 30`; secrets `PROD_SSH_KEY`, `PROD_HOST`, `PROD_USER`, `PROD_SSH_PORT`; command `bash /home/wsbetswatch/wsbetswatch_app/docker/scripts/prod/deploy.sh`.
- Written only now: its push starts the first deploy (step 39).
- Check: `actionlint` or a YAML parse passes.

### 38. Clean venv

- Right before the first deploy (Claude, after OK): `python3 -m venv --clear ~/wsbetswatch_app/.venv`, `pip install -U pip wheel`; the deploy installs the requirements.
- Check: `pip list` shows only pip and wheel.

### 39. First deploy through the new workflow (Andreas)

- Andreas pushes `main` with the workflow of step 37 (or starts it by hand).
- Check: all 8 steps green in `/var/log/wsbetswatch_app/deploy.log`; `/` and `/healthz/` return 200; admin login works; the unit runs from `code/`.

### 40. Switch the nginx aliases (Andreas)

- In `/etc/nginx/sites-available/wsbetswat.ch.conf`: `/static/` → `/home/wsbetswatch/wsbetswatch_app/data/staticfiles/`, `/media/` → `/home/wsbetswatch/wsbetswatch_app/data/media/`; `nginx -t`, reload.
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
- Delete the old folders under `data/containers/` (`wsbetswatch-*`, including `wsbetswatch-code-server` and `wsbetswatch-django/claude` with its credentials); the archive of step 4 stays.
- Remove old wsbetswatch images, containers and volumes if any exist.
- Check: `data/containers/` holds only `web`, `nginx`, `mkcert`, `pgadmin`.

## Not planned yet

Discussed point by point before any step is written:

- Scraper back in operation: Reddit login data, hourly systemd timer `wsbetswatch-scrape.service`/`.timer` installed by Andreas, materialized view `reddit_hourly_ticker_aggregate` created by a `RunSQL` migration, dev data copied to production.
- Server move to the new eagle1 (eagle1 project, runbook 30): venv on Python 3.14, deploy through `deploy.sh`, new pinned host key in the workflow, check that the runner's OpenSSH negotiates the post-quantum key exchange.
