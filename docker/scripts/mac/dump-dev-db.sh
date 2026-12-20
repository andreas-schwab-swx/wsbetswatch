#!/bin/zsh
# --------------------------------------------------------------------------------
# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/
#
# Dumps the dev database to data/backups/wsbetswatchdb-<timestamp>.dump
# (pg_dump custom format) through the running db container. The database,
# user and password are the container's own (POSTGRES_* from docker/.env);
# the script reads no .env itself. The dump is checked with pg_restore
# --list before it gets its final name, so a broken run leaves no .dump.
#
# Restore into the empty database of a fresh db-data volume:
#   docker compose cp <dump> db:/tmp/restore.dump
#   docker compose exec db sh -c 'pg_restore -U "$POSTGRES_USER" \
#       -d "$POSTGRES_DB" --no-owner --no-privileges --single-transaction \
#       --exit-on-error /tmp/restore.dump && rm /tmp/restore.dump'
#
# Usage:
#   ./docker/scripts/mac/dump-dev-db.sh
# --------------------------------------------------------------------------------

# Exit immediately if a command exits with a non-zero status
set -euo pipefail

# Set script directory and paths
SCRIPT_DIR="$(dirname "$(realpath "$0")")"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
COMPOSE_FILE="$PROJECT_ROOT/docker/compose.yml"
BACKUP_DIR="$PROJECT_ROOT/data/backups"
TARGET="$BACKUP_DIR/wsbetswatchdb-$(date +%Y%m%d-%H%M%S).dump"
PARTIAL="$TARGET.partial"

# Remove the partial file whatever ends the script
trap 'rm -f "$PARTIAL"' EXIT

# The backups hold the whole database: readable by the owner only
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

echo "Dumping the dev database..."
docker compose -f "$COMPOSE_FILE" exec -T db \
    sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$PARTIAL"

# A dump pg_restore cannot list is no dump
docker compose -f "$COMPOSE_FILE" exec -T db pg_restore --list < "$PARTIAL" > /dev/null

chmod 600 "$PARTIAL"
mv "$PARTIAL" "$TARGET"
echo "Dump written: $TARGET ($(du -h "$TARGET" | awk '{print $1}'))"
