#!/bin/bash
# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Production deploy, part 1 of 2: everything UP TO AND INCLUDING the pull.
#
# Called by deploy.sh, which owns the log. This half runs BEFORE the
# pull, so it is read from the pre-pull working tree like deploy.sh
# itself: a change here takes effect on the NEXT deploy, not on the one
# that ships it. Only deploy_step2.sh and deploy_base.sh are read fresh.
#
# The step numbers [1/8] and [2/8] continue in deploy_step2.sh; they
# count the whole deploy, not this file.

set -e

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/deploy_base.sh"

# ============================================================================
# Pre-flight Checks
# ============================================================================

if [ ! -d "$VENV_DIR" ]; then
    echo "ERROR: Virtual environment not found at $VENV_DIR"
    echo "Run initial server setup first."
    exit 1
fi

if [ ! -f "$ENV_FILE" ]; then
    echo "ERROR: Environment file not found at $ENV_FILE"
    exit 1
fi

# ============================================================================
# Helper Functions
# ============================================================================

# Parse the prod list's content and return space-separated file list
parse_prod_files() {
    echo "$1" | grep -v '^\s*#' | grep -v '^\s*$' | tr '\n' ' '
}

# Update sparse-checkout with file list
update_sparse_checkout() {
    local files="$1"

    echo "Configuring sparse-checkout with $(echo $files | wc -w) files..."

    # Ensure sparse-checkout is enabled
    git sparse-checkout init --no-cone 2>/dev/null || true

    # Set the file list (--no-cone mode for exact file matching)
    echo "$files" | tr ' ' '\n' | git sparse-checkout set --stdin

    echo "Sparse-checkout configured successfully"
}

# Verify critical files exist after sparse-checkout
verify_files() {
    local missing=0

    # The deploy's own files included: step 2, the base, the readiness
    # probe and the test runner are read AFTER this checkout, so a missing
    # entry in the prod list would only surface as a broken deploy half
    # way through.
    local critical_files=(
        "$PROD_LIST"
        "docker/scripts/prod/deploy.sh"
        "docker/scripts/prod/deploy_base.sh"
        "docker/scripts/prod/deploy_step1.sh"
        "docker/scripts/prod/deploy_step2.sh"
        "docker/scripts/prod/readiness.sh"
        "docker/scripts/prod/run-django-tests.sh"
        "code/manage.py"
        "code/requirements.txt"
        "code/package.json"
        "code/package-lock.json"
    )

    for file in "${critical_files[@]}"; do
        if [ ! -f "${PROJECT_DIR}/${file}" ]; then
            echo "ERROR: Critical file missing: ${file}"
            missing=1
        fi
    done

    return $missing
}

# ============================================================================
# [1/8] Fetch + Sparse Checkout
# ============================================================================

echo ""
echo "[1/8] Fetching latest changes and updating sparse-checkout..."
cd "$PROJECT_DIR"

# The pre-pull commit is NOT captured here: deploy.sh took it before
# calling this script and hands it to step 2, which is where a rollback
# can still happen.

# Fetch latest changes
echo "Fetching from remote..."
git fetch "$REPO_URL" main

# Get the remote commit hash
REMOTE_COMMIT=$(git rev-parse FETCH_HEAD)
echo "Remote commit: $REMOTE_COMMIT"

# Read the prod list directly from the FETCHED commit, so a file the
# commit adds is checked out by the pull that brings it
echo "Reading production files list from remote..."
REMOTE_PROD_FILES_CONTENT=$(git show FETCH_HEAD:"$PROD_LIST" 2>/dev/null)

if [ -z "$REMOTE_PROD_FILES_CONTENT" ]; then
    echo "ERROR: Could not read $PROD_LIST from remote commit"
    exit 1
fi

# Parse the file list
REMOTE_FILE_LIST=$(parse_prod_files "$REMOTE_PROD_FILES_CONTENT")

if [ -z "$REMOTE_FILE_LIST" ]; then
    echo "ERROR: Production files list is empty"
    exit 1
fi

# Always reapply the sparse-checkout pattern from the remote list.
# ``git sparse-checkout set`` is idempotent, so unconditional invocation
# is cheap; swxtrader's former "only update on diff" shortcut left newly
# added files un-checked-out once the list had been pulled by an earlier
# run while the pattern stayed stale.
update_sparse_checkout "$REMOTE_FILE_LIST"

# ============================================================================
# [2/8] Pull Changes
# ============================================================================

echo ""
echo "[2/8] Pulling latest changes from repository..."

# --ff-only: production never merges; a history that does not continue
# the checked-out one stops the deploy here
if git pull --ff-only "$REPO_URL" main; then
    NEW_COMMIT=$(git rev-parse HEAD)
    echo "New commit: $NEW_COMMIT"
else
    echo "ERROR: Git pull failed!"
    exit 1
fi

# Verify files after pull
if ! verify_files; then
    echo "ERROR: Critical files missing after pull. Attempting recovery..."

    CURRENT_PROD_FILES_CONTENT=$(git show HEAD:"$PROD_LIST")
    CURRENT_FILE_LIST=$(parse_prod_files "$CURRENT_PROD_FILES_CONTENT")
    update_sparse_checkout "$CURRENT_FILE_LIST"

    if ! verify_files; then
        echo "ERROR: Recovery failed. Manual intervention required."
        exit 1
    fi
fi
