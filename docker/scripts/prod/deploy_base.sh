# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Shared constants of the production deploy, as in swxtrader.
#
# SOURCED, never executed: by deploy.sh at the start and AGAIN after the
# pull, by each step script in its own process, and by run-django-tests.sh.
# That is the point of the file: a step script sourcing it after the pull
# reads the version that was just pulled, so a change here takes effect in
# the deploy that ships it. A constant living in the running deploy.sh
# could not, because git replaces the file inode and the running bash
# keeps reading the old content from its open descriptor.
#
# What belongs here: the installation constants, and whatever BOTH sides
# of the pull need. What does not: anything one step alone uses, like the
# sparse-checkout helpers (step 1) or the failure mail (step 2).

PROJECT_DIR="/home/wsbetswatch/wsbetswatch_app"
CODE_DIR="${PROJECT_DIR}/code"
VENV_DIR="${PROJECT_DIR}/.venv"
ENV_FILE="${PROJECT_DIR}/.env"
LOG_FILE="/var/log/wsbetswatch_app/deploy.log"
REPO_URL="git@github.com:andreas-schwab-swx/wsbetswatch.git"

# The gunicorn unit. The restart in step 2 must match the one rule in
# /etc/sudoers.d/wsbetswatch character for character:
#   wsbetswatch ALL=(root) NOPASSWD: /usr/bin/systemctl restart wsbetswatch-gunicorn.service
SYSTEMD_SERVICE="wsbetswatch-gunicorn.service"
GUNICORN_SOCKET="/run/wsbetswatch/gunicorn.sock"

# The unit file as the repository holds it, and where systemd reads it.
# The deploy has no right to copy it: step 2 only warns when the two
# differ, and Andreas installs the new one by hand.
SYSTEMD_UNIT_SRC="${PROJECT_DIR}/docker/config/prod/${SYSTEMD_SERVICE}"
SYSTEMD_UNIT_DST="/etc/systemd/system/${SYSTEMD_SERVICE}"

# The scraper's oneshot unit, started by its timer. Step 2 waits while a
# run is active before it migrates, and aborts the deploy after
# SCRAPE_WAIT_SECONDS; until the timer is installed the unit is never
# active and the wait is a no-op.
SCRAPE_SERVICE="wsbetswatch-scrape.service"
SCRAPE_WAIT_SECONDS=900

# The prod ship list: the sparse-checkout list the deploy reads out of a
# commit. Both sides of the pull read it: step 1 from the fetched commit
# and HEAD, step 2 from the commit a rollback returns to.
PROD_LIST="docker/config/prod/prod-files.txt"
