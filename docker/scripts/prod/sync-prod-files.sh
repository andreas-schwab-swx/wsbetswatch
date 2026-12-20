# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/
#
# The production environment of the ship lists - SOURCED by
# docker/scripts/mac/sync-files.sh, never run, and shipped nowhere.
#
# ENV_LIST is the production server's sparse-checkout list; the deploy
# reads it from the fetched commit (docker/scripts/prod/deploy_step1.sh).
# ENV_PATHS are the paths only production receives.

ENV_NAME="prod"
ENV_LIST="docker/config/prod/prod-files.txt"
ENV_PATHS=(
    "docker/config/prod/*"
    "docker/scripts/prod/*"
    ".github/*"
)
