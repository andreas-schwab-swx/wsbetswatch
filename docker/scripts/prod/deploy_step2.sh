#!/bin/bash
# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Production deploy, part 2 of 2: everything AFTER the pull.
#
# Called by deploy.sh once deploy_step1.sh has pulled. This is the half
# that is read FRESH: the pull replaced the file a moment ago, and this
# is a new process, so a change here takes effect in the very deploy that
# ships it. Everything whose behaviour should not wait for a second run
# belongs in this file or in deploy_base.sh.
#
# Usage: deploy_step2.sh <commit-before-the-pull>
# The argument is the rollback target for a failing dependency install,
# asset build or migration. deploy.sh captures it before the pull,
# because by the time this script runs HEAD has already moved.
#
# Every failure before the restart rolls back; the suite runs after it,
# so gunicorn serves the old code until the restart, and a failing suite
# mails its log, changes nothing more and ends the run with 70.
#
# The step numbers continue [1/8] and [2/8] from deploy_step1.sh.

set -e

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/deploy_base.sh"

CURRENT_COMMIT="${1:-}"
if [ -z "$CURRENT_COMMIT" ]; then
    echo "ERROR: deploy_step2.sh needs the pre-pull commit as its argument"
    exit 1
fi

# The commit just pulled. Derived rather than passed: HEAD is exactly it
# by the time this script runs, and the failure mail names both.
NEW_COMMIT="$(git -C "$PROJECT_DIR" rev-parse HEAD)"

# Roll the checkout back to $CURRENT_COMMIT - the commit AND its file set.
# Step 1 already applied the NEW commit's prod list to the
# sparse-checkout; resetting the commit alone keeps that list, and a file
# the new list dropped stays missing for the old code (swxtrader's deploy
# of 2026-09-26 restarted its services onto such a checkout).
rollback() {
    echo "Rolling back to commit: $CURRENT_COMMIT"
    cd "$PROJECT_DIR"
    git reset --hard "$CURRENT_COMMIT"
    git show "$CURRENT_COMMIT:$PROD_LIST" \
        | grep -v '^\s*#' | grep -v '^\s*$' | git sparse-checkout set --stdin
    echo "Sparse-checkout restored to the file list of $CURRENT_COMMIT"
}

# ============================================================================
# [3/8] Install Python Dependencies
# ============================================================================

echo ""
echo "[3/8] Installing Python dependencies..."

"${VENV_DIR}/bin/pip" install -q -U pip wheel
if "${VENV_DIR}/bin/pip" install -q -r "${CODE_DIR}/requirements.txt"; then
    echo "Python dependencies installed successfully"
else
    echo "ERROR: pip install failed!"
    rollback
    exit 1
fi

# ============================================================================
# [4/8] Build Static Assets
# ============================================================================
# The build writes ``code/static`` only; the LIVE static files
# (``data/staticfiles``) are updated by collectstatic in [6/8], so a
# failing build rolls back before the live assets ever change.

echo ""
echo "[4/8] Building static assets..."
cd "$CODE_DIR"

# npm ci: exactly the committed package-lock.json, node_modules rebuilt
if npm ci && npm run build; then
    echo "Static assets built successfully"
else
    echo "ERROR: Static asset build failed!"
    rollback
    exit 1
fi

# ============================================================================
# [5/8] Database Migrations
# ============================================================================

echo ""
echo "[5/8] Running database migrations..."

# Load env vars - needed by manage.py, the readiness probe and the
# failure-email python invocation below.
set -a
source "$ENV_FILE"
set +a

# Mails a failure log to the admins, so the log can be read from the
# email without SSH onto the box: the migrations' before their rollback,
# the suite's after the restart, where nothing follows it.
mail_failure_log() {
    local stage="$1"
    local log_path="$2"
    local exit_code="$3"
    echo "ERROR: $stage failed (exit $exit_code)"
    echo "Full log: $log_path"
    echo "Sending failure log to admins..."
    cd "$CODE_DIR"
    DEPLOY_FAIL_LOG="$log_path" \
    DEPLOY_FAIL_STAGE="$stage" \
    DEPLOY_NEW_COMMIT="$NEW_COMMIT" \
    DEPLOY_CURRENT_COMMIT="$CURRENT_COMMIT" \
    DEPLOY_FAIL_EXIT="$exit_code" \
    DJANGO_SETTINGS_MODULE=wsbetswatch_django.settings.settings_prod \
    "${VENV_DIR}/bin/python" - <<'PYEOF' || echo "WARNING: failed to send admin email"
import os

import django

django.setup()

from django.core.mail import mail_admins

log_path = os.environ["DEPLOY_FAIL_LOG"]
stage = os.environ["DEPLOY_FAIL_STAGE"]
new_commit = os.environ["DEPLOY_NEW_COMMIT"]
current_commit = os.environ["DEPLOY_CURRENT_COMMIT"]
exit_code = os.environ["DEPLOY_FAIL_EXIT"]

with open(log_path) as f:
    log = f.read()
# Truncate very long output to 80 KB so the email body stays
# manageable. Keep the START (which stage, how the run began) and
# above all the END: Django and migrate print the failure LAST.
MAX_BYTES = 80_000
HEAD_BYTES = 10_000
if len(log) > MAX_BYTES:
    omitted = len(log) - MAX_BYTES
    log = (
        log[:HEAD_BYTES]
        + f"\n\n... [{omitted} bytes omitted; "
        + f"full log on prod at {log_path}] ...\n\n"
        + log[-(MAX_BYTES - HEAD_BYTES):]
    )

if stage == "migrations":
    what = (
        f"The migrations failed during deploy of commit {new_commit}.\n"
        f"The failing migration and its error stand at the end of the log\n"
        f"below. The migrations applied before it STAY applied; the checkout\n"
        f"is rolled back to {current_commit}, which runs on that schema\n"
        f"until the next deploy, which continues at the failing migration.\n"
    )
    subject = f"Deploy aborted: {stage} failed at {new_commit[:7]}"
else:
    what = (
        f"The {stage} failed after the deploy of commit {new_commit}.\n"
        f"Nothing is rolled back: gunicorn runs {new_commit}\n"
        f"until the fix comes with the next push.\n"
    )
    subject = f"Deploy tests failed: {stage} at {new_commit[:7]}"

mail_admins(
    subject=subject,
    message=(
        what
        + f"Exit code: {exit_code}\n"
        + f"Full log on prod: {log_path}\n\n"
        + f"---\n\n{log}"
    ),
)
PYEOF
}

# The failure path of the migrations: mails the log, rolls back the
# working tree, and exits - so the function never returns. Gunicorn is
# restarted only in [7/8], so it keeps running the old code.
on_deploy_failure() {
    mail_failure_log "$@"
    rollback
    exit 1
}

# A scraper run writes for minutes; a migration beside it can block on
# its locks or change a table under it. Wait for the run to end, and
# give up with a rollback after SCRAPE_WAIT_SECONDS. The timer may start
# the next run right after the wait: hourly runs leave that window
# narrow, and stopping the timer would need a sudo rule of its own.
waited=0
while systemctl is-active --quiet "$SCRAPE_SERVICE" 2>/dev/null; do
    if [ "$waited" -ge "$SCRAPE_WAIT_SECONDS" ]; then
        echo "ERROR: $SCRAPE_SERVICE still active after ${SCRAPE_WAIT_SECONDS}s"
        rollback
        exit 1
    fi
    if [ "$waited" -eq 0 ]; then
        echo "Waiting for $SCRAPE_SERVICE to finish..."
    fi
    sleep 10
    waited=$((waited + 10))
done

# A failing migration ends the deploy: nothing is restarted onto the
# new code over a half-migrated schema. Django applies each migration in
# its own transaction, so the ones before the failing one stay applied;
# the rollback puts the previous code onto that schema and the next
# deploy continues at the failing migration.
# A migrate with nothing to apply exits 0, so a failure is a failure.
MIGRATE_LOG="${LOG_FILE%/*}/deploy-migrate.log"
: > "$MIGRATE_LOG"

cd "$CODE_DIR"

if "${VENV_DIR}/bin/python" manage.py migrate --no-input >"$MIGRATE_LOG" 2>&1; then
    cat "$MIGRATE_LOG"
    echo "Migrations completed successfully"
else
    migrate_exit=$?
    cat "$MIGRATE_LOG"
    on_deploy_failure "migrations" "$MIGRATE_LOG" "$migrate_exit"
fi

# ============================================================================
# [6/8] Collect Static Files
# ============================================================================

echo ""
echo "[6/8] Collecting static files..."

if "${VENV_DIR}/bin/python" manage.py collectstatic --no-input; then
    echo "Static files collected successfully"
else
    echo "WARNING: collectstatic failed"
fi

# ============================================================================
# [7/8] Restart Gunicorn
# ============================================================================

echo ""
echo "[7/8] Restarting gunicorn..."

# The deploy has no right to install the unit file (the one sudo rule is
# the restart below), so a changed unit in the repository only warns:
# Andreas copies it to $SYSTEMD_UNIT_DST and runs daemon-reload.
if [ -f "$SYSTEMD_UNIT_SRC" ] && ! cmp -s "$SYSTEMD_UNIT_SRC" "$SYSTEMD_UNIT_DST"; then
    echo "WARNING: $SYSTEMD_UNIT_DST differs from the repository's unit"
    echo "WARNING: install ${SYSTEMD_UNIT_SRC#${PROJECT_DIR}/} by hand and run systemctl daemon-reload"
fi

# A restart, not a HUP: only a new master reads a changed .env
# (EnvironmentFile). The command must match the sudoers rule exactly.
if sudo systemctl restart "$SYSTEMD_SERVICE"; then
    echo "Gunicorn restarted successfully"
else
    echo "ERROR: Failed to restart gunicorn!"
    exit 1
fi

# Readiness: a restart alone is not success. A boot-blocked worker is
# never replaced by the gunicorn arbiter, so the deploy verifies master,
# full worker set and HTTP dispatch. On failure the unit and its
# processes stay running for inspection.
if bash "${PROJECT_DIR}/docker/scripts/prod/readiness.sh" "$SYSTEMD_SERVICE" "$GUNICORN_SOCKET"; then
    echo "Deployment readiness verified"
else
    echo "ERROR: readiness check failed - unit left running for inspection"
    MAIN_PID="$(systemctl show -p MainPID --value "$SYSTEMD_SERVICE" 2>/dev/null || true)"
    if [ -n "$MAIN_PID" ] && [ "$MAIN_PID" != "0" ]; then
        ps -f --ppid "$MAIN_PID" || true
    fi
    systemctl status "$SYSTEMD_SERVICE" --no-pager || true
    journalctl -u "$SYSTEMD_SERVICE" --since "-10 min" --no-pager | tail -n 60 || true
    exit 1
fi

# ============================================================================
# [8/8] Run Test Suite
# ============================================================================
# Run AFTER the restart, beside the live site, under ``nice`` so it
# yields the CPU to it. The Django suite runs in its own test database
# (the role needs CREATEDB), isolated from the live one. A failure mails
# the full log to the admins and ends the step with 70 (EX_SOFTWARE):
# nothing is rolled back or restarted, deploy.sh ends the deploy red, and
# the fix comes with the next push.

echo ""
echo "[8/8] Running the Django test suite..."

TEST_LOG="${LOG_FILE%/*}/deploy-tests.log"
: > "$TEST_LOG"  # truncate so re-runs don't accumulate stale output

if nice -n 19 bash "${PROJECT_DIR}/docker/scripts/prod/run-django-tests.sh" >>"$TEST_LOG" 2>&1; then
    echo "Django suite passed (log: $TEST_LOG)"
else
    mail_failure_log "Django tests" "$TEST_LOG" $?
    exit 70
fi
