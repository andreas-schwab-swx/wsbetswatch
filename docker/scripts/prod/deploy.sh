#!/bin/bash
# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Deployment entry point for wsbetswatch production (no Docker), as in
# swxtrader.
#
# Pulls the latest code via sparse checkout, installs the dependencies,
# builds the static assets, runs the migrations, restarts gunicorn and
# runs the Django suite last. Started by GitHub Actions over SSH: the
# Actions key in ~/.ssh/authorized_keys may run nothing but this file.
#
# THE DEPLOY IS SPLIT ACROSS FOUR FILES FOR ONE REASON: git replaces a
# file inode rather than rewriting it, so the bash running this file
# keeps reading the OLD content from its open descriptor for the whole
# run. A change to a monolithic deploy script would only ever take effect
# on the NEXT deploy.
#
#   deploy.sh        this file. The log and the two calls. STALE for the
#                    run.
#   deploy_step1.sh  pre-flight, fetch, sparse checkout, pull. STALE too:
#                    it runs before the pull.
#   deploy_step2.sh  everything after the pull. FRESH: a new process
#                    reading the file the pull just wrote.
#   deploy_base.sh   constants, sourced by each of the three separately,
#                    so step 2 reads the pulled one.
#
# So changes to step 2 and to the base take effect in the deploy that
# ships them. Changes to this file and to step 1 still need two runs,
# which is inherent: they are what is running.

set -e  # Exit on any error

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/deploy_base.sh"

# ============================================================================
# Logging Setup
# ============================================================================

mkdir -p "$(dirname "$LOG_FILE")"

# Redirect all output to log file and console
exec 1> >(tee -a "$LOG_FILE")
exec 2>&1

echo ""
echo "========================================"
echo "Starting deployment at $(date)"
echo "========================================"

# The rollback target for step 2. Captured here, before the pull, because
# afterwards HEAD is the new commit and the old one is unrecoverable
# without asking the reflog.
cd "$PROJECT_DIR"
CURRENT_COMMIT=$(git rev-parse HEAD)
echo "Current commit: $CURRENT_COMMIT"

if ! bash "${SCRIPT_DIR}/deploy_step1.sh"; then
    echo "ERROR: deploy step 1 failed"
    exit 1
fi

# Re-read the base now that the pull has replaced it, so the rest of this
# run uses the same constants as step 2.
source "${SCRIPT_DIR}/deploy_base.sh"

STEP2="${SCRIPT_DIR}/deploy_step2.sh"
if [ ! -f "$STEP2" ]; then
    echo "ERROR: $STEP2 missing after the pull"
    echo "Check its entry in $PROD_LIST"
    exit 1
fi
# Syntax-check the freshly pulled file before it runs: a typo in it would
# otherwise abort somewhere mid-deploy.
if ! bash -n "$STEP2"; then
    echo "ERROR: $STEP2 has a syntax error - nothing was changed"
    exit 1
fi

# Exit 70: the suite failed after the restart. Gunicorn runs the new
# code and the deploy still ends red; no command before the restart
# returns this code.
STEP2_EXIT=0
bash "$STEP2" "$CURRENT_COMMIT" || STEP2_EXIT=$?
if [ "$STEP2_EXIT" -eq 70 ]; then
    echo "ERROR: the test suite failed - the new code runs, the deploy ends red"
    exit 70
elif [ "$STEP2_EXIT" -ne 0 ]; then
    echo "ERROR: deploy step 2 failed"
    exit 1
fi

# ============================================================================
# Status
# ============================================================================

echo ""
echo "========================================"
echo "Deployment completed successfully!"
echo "Deployment finished at $(date)"
echo "========================================"

echo ""
echo "Service Status:"
systemctl status "$SYSTEMD_SERVICE" --no-pager -l || true

echo ""
echo "Commit: $(git rev-parse --short HEAD) - $(git log -1 --format='%s')"
