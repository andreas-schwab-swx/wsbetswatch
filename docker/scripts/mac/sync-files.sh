#!/bin/zsh
# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/
#
# sync-files.sh
#
# Writes the ship lists: the register of every repository file,
# docker/config/stack/dev/dev-files.txt, and the list of each environment,
# which its own script declares. Production deploys a sparse checkout of
# exactly its list, so a file missing there is missing on the server. The
# only entry point - it sources the environment scripts, so no list can be
# brought up to date alone. Run it before every commit that adds or
# removes files and commit the lists it writes in the same commit; the
# guard test code/wsbetswatch_django/tests/test_ship_lists.py fails until
# then.
#
# The collation is PINNED to C for the whole script. Without it the sort
# order follows the caller's locale: the same list re-sorted on macOS
# comes back case-insensitive and differs from the Linux ordering in the
# file, so a run that adds ONE entry produces a couple of hundred lines
# of reordering noise around it and the next run on the other platform
# flips them all back.
#
# Workflow (fully automatic - no prompts):
# 0. Remove stale entries from the register and from every environment
#    list (entries whose file no longer exists on disk AND is gone from
#    the last commit) - deletions need no manual list maintenance. A file
#    only deleted on disk keeps its entry: the committed code may still
#    import it, and a deploy of that commit without the file would fail.
#    An own deletion loses its entry at the first run after its commit; a
#    listed path without a file is harmless to a sparse checkout meanwhile.
# 1. Get all git-tracked + untracked (non-ignored) files
# 2. Compare against the register (known files)
# 3. Seed a missing environment list from the register, by the rule of
#    step 4
# 4. For each new file: add it to the register, and to the list of every
#    environment UNLESS it is dev-only (see DEV_ONLY below) or lies in
#    the paths another environment declares as its own
# 5. Sort the register whole: a plain sorted list, no comment lines
# 6. The migration drift check
#
# An environment script is SOURCED, never run. It declares:
#   ENV_NAME  the environment's name
#   ENV_LIST  its list, relative to the repository root - the
#             environment's sparse-checkout list
#   ENV_PATHS the paths only it receives - a directory as ``dir/*``, a
#             single file exact, the form DEV_ONLY uses
# Production builds its own assets (npm run build) from static_src, so
# static_src sources ship, while the dev-only paths below never do.

# Pinned before the first sort - see the collation note above.
export LC_ALL=C

set -e

REPO_ROOT="$(git rev-parse --show-toplevel)"
DEV_FILES="$REPO_ROOT/docker/config/stack/dev/dev-files.txt"

cd "$REPO_ROOT"

# The environment scripts, relative to the repository root.
ENV_SCRIPTS=(
    "docker/scripts/prod/sync-prod-files.sh"
)

# Paths that ship to NO environment. A directory entry ends in ``/*`` and
# excludes everything beneath it; every other entry is an exact file
# match. DEV_ONLY wins over an environment's paths, which is how the
# environment scripts live beside what they declare and still ship
# nowhere. Production runs without Docker: the stack's files stay on the
# Mac, and so do the dev settings.
DEV_ONLY=(
    ".claude/*"
    "CLAUDE.md"
    "todo.md"
    "code/wsbetswatch_django/settings/settings_dev.py"
    "docker/compose.yml"
    "docker/config/stack/*"
    "docker/scripts/mac/*"
    "docker/scripts/prod/sync-prod-files.sh"
    "docker/scripts/stack/*"
)

# Exceptions to DEV_ONLY: these ship although a broader dev-only pattern
# covers them. Currently none.
DEV_ONLY_EXCEPTIONS=()

# Return 0 if file $1 matches one of the patterns that follow: an exact
# path, or beneath a ``dir/*`` entry.
matches() {
    local file="$1" pattern
    shift
    for pattern in "$@"; do
        case "$pattern" in
            */\*)
                [[ "$file" == "${pattern%/\*}/"* ]] && return 0
                ;;
            *)
                [[ "$file" == "$pattern" ]] && return 0
                ;;
        esac
    done
    return 1
}

# Return 0 if file $1 is dev-only; DEV_ONLY_EXCEPTIONS win over DEV_ONLY.
is_dev_only() {
    if matches "$1" "${DEV_ONLY_EXCEPTIONS[@]}"; then
        return 1
    fi
    matches "$1" "${DEV_ONLY[@]}"
}

# --- The environments: each script declares its name, list and paths ---
ENV_NAMES=()
typeset -A ENV_LISTS
for script in "${ENV_SCRIPTS[@]}"; do
    unset ENV_NAME ENV_LIST ENV_PATHS
    source "$REPO_ROOT/$script"
    if [[ -z "$ENV_NAME" || -z "$ENV_LIST" || ${#ENV_PATHS[@]} -eq 0 ]]; then
        echo "ERROR: $script must declare ENV_NAME, ENV_LIST and ENV_PATHS"
        exit 1
    fi
    ENV_NAMES+=("$ENV_NAME")
    ENV_LISTS[$ENV_NAME]="$REPO_ROOT/$ENV_LIST"
    set -A "ENV_PATHS_$ENV_NAME" "${ENV_PATHS[@]}"
done

# Return 0 if file $1 lies in the paths of an environment other than $2.
in_other_environment() {
    local file="$1" own="$2" other paths
    for other in "${ENV_NAMES[@]}"; do
        [[ "$other" == "$own" ]] && continue
        paths="ENV_PATHS_$other"
        if matches "$file" "${(@P)paths}"; then
            return 0
        fi
    done
    return 1
}

# --- Cleanup: remove stale entries from the register and every list ---
for file_list in "$DEV_FILES" "${ENV_LISTS[@]}"; do
    [[ ! -f "$file_list" ]] && continue
    stale=()
    while IFS= read -r line; do
        [[ -z "$line" || "$line" == \#* ]] && continue
        [[ ! -e "$line" ]] && ! git cat-file -e "HEAD:$line" 2>/dev/null && stale+=("$line")
    done < "$file_list"
    if (( ${#stale[@]} > 0 )); then
        for entry in "${stale[@]}"; do
            sed -i '' "\|^${entry}$|d" "$file_list"
        done
        echo "Removed ${#stale[@]} stale entry(s) from $(basename "$file_list"):"
        printf "  - %s\n" "${stale[@]}"
        echo ""
    fi
done

[[ -f "$DEV_FILES" ]] || : > "$DEV_FILES"

# --- Seed a missing environment list from the register ---
# By the rule every new file follows below: neither dev-only nor in the
# paths of another environment. A new environment starts this way, and
# from then on its list grows like every other.
for env in "${ENV_NAMES[@]}"; do
    list="${ENV_LISTS[$env]}"
    [[ -f "$list" ]] && continue
    seeded=""
    while IFS= read -r file; do
        [[ -z "$file" || "$file" == \#* ]] && continue
        if is_dev_only "$file" || in_other_environment "$file" "$env"; then
            continue
        fi
        seeded="$seeded$file"$'\n'
    done < "$DEV_FILES"
    mkdir -p "$(dirname "$list")"
    {
        echo "# Seeded $(date +%Y-%m-%d)"
        echo -n "$seeded"
    } > "$list"
    echo "Seeded $(basename "$list") with $(echo -n "$seeded" | grep -c .) file(s) from the register"
    echo ""
done

# Get all git-tracked files AND untracked files (excluding .gitignore'd), sorted
all_files=$( (git ls-files; git ls-files --others --exclude-standard) | sort -u)

# Get known files from the register (skip comments and empty lines)
known_files=$(grep -v '^#' "$DEV_FILES" 2>/dev/null | grep -v '^$' | sort || true)

# Find new files
new_files=$(comm -23 <(echo "$all_files") <(echo "$known_files"))

if [[ -z "$new_files" ]]; then
    echo "No new files."
else
    new_count=$(echo "$new_files" | wc -l | tr -d ' ')
    echo "Found $new_count new file(s):"
    echo ""

    # Classify each new file: a dev-only file goes to the register only,
    # every other file also to the list of each environment whose
    # neighbours do not claim its directory. Fully automatic, no prompts.
    typeset -A additions
    dev_only_skipped=""
    while IFS= read -r file; do
        [[ -z "$file" ]] && continue

        if is_dev_only "$file"; then
            dev_only_skipped="$dev_only_skipped  - $file"$'\n'
            continue
        fi
        for env in "${ENV_NAMES[@]}"; do
            if ! in_other_environment "$file" "$env"; then
                additions[$env]="${additions[$env]}$file"$'\n'
                echo "  + $file ($env)"
            fi
        done
    done <<< "$new_files"

    if [[ -n "$dev_only_skipped" ]]; then
        echo ""
        echo "Dev-only (kept out of every environment list):"
        echo -n "$dev_only_skipped"
    fi
    echo ""

    # Append to each environment's list under a dated block
    for env in "${ENV_NAMES[@]}"; do
        [[ -z "${additions[$env]}" ]] && continue
        list="${ENV_LISTS[$env]}"
        echo "" >> "$list"
        echo "# Added $(date +%Y-%m-%d)" >> "$list"
        echo -n "${additions[$env]}" >> "$list"
        added_count=$(echo -n "${additions[$env]}" | grep -c .)
        echo "Added $added_count file(s) to $(basename "$list")"
    done

    # Add all new files to the register
    echo "$new_files" >> "$DEV_FILES"
    echo "Updated $(basename "$DEV_FILES")"
    echo ""
fi

# Sort the register whole, on every run: a plain sorted list without
# comment lines, so an unchanged tree leaves it byte for byte alone.
grep -v -e '^#' -e '^$' "$DEV_FILES" | sort -u > "$DEV_FILES.tmp"
mv "$DEV_FILES.tmp" "$DEV_FILES"

# --- Migration drift check ---
# makemigrations --check --dry-run exits non-zero when models carry
# changes that aren't yet captured in a migration file. Bail out so
# the developer generates the migration first and includes it in the
# same commit as the model change - otherwise the production deploy
# would warn ("models have changes that are not yet reflected in a
# migration") and the schema drift would silently accumulate.
# Runs unconditionally - also when there are no new files - so the
# check fires on every invocation regardless of file-list state.
echo "Checking for unmigrated model changes..."
if ! (cd "$REPO_ROOT/docker" && docker compose exec -T web \
        python manage.py makemigrations --check --dry-run); then
    echo ""
    echo "ERROR: Unmigrated model changes detected (see output above)."
    echo "Generate the migration with:"
    echo "  cd docker && docker compose exec web python manage.py makemigrations"
    echo "Commit the new migration file alongside the model change, then re-run this script."
    exit 1
fi
echo "  no drift"
