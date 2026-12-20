#!/bin/bash
# Copyright (C) 2026 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Run the Django test suite on production, as in swxtrader; step [8/8] of
# deploy_step2.sh calls it after the restart.
#
# Unlike swxtrader there is no separate test role: the suite connects as
# the application's own role, which needs CREATEDB, and Django creates
# and drops its own test database (``test_`` plus DB_NAME), so the run
# never touches production's tables. Settings come from settings_test,
# the production settings without the HTTPS redirect.

set -e

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/deploy_base.sh"

cd "$CODE_DIR"
set -a && source "$ENV_FILE" && set +a
export DJANGO_SETTINGS_MODULE=wsbetswatch_django.settings.settings_test

# --noinput: the deploy runs without a terminal, where any prompt of
# Django ends in EOFError; a test database left by an aborted run is
# dropped and created again instead of asked about.
"${VENV_DIR}/bin/python" manage.py test --noinput "$@"
