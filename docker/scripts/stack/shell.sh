#!/usr/bin/env zsh
# shell.sh: Interactive shell for a Docker container from docker-compose.yml
# Usage: ./docker/scripts/stack/shell.sh

# The compose directory is docker/, two levels above this script.
COMPOSE_FILE="$(dirname "$0")/../../compose.yml"
echo ""
echo "Using compose file: $COMPOSE_FILE"

# Extract service names (top-level keys under 'services:')
containers=($(awk '
/^services:/{in_services=1; next}
/^[a-zA-Z]/{in_services=0}
in_services && /^[ \t]+[a-zA-Z][a-zA-Z0-9_-]*:/ {
    match($0, /^[ \t]+/)
    if(!first_indent) first_indent = RLENGTH
    if(RLENGTH == first_indent) {
        gsub(/^[ \t]+/, "")
        gsub(/:.*/, "")
        if(length($0) > 0) print $0
    }
}' "$COMPOSE_FILE"))

echo "Found containers: ${containers[@]}"
if [[ ${#containers[@]} -eq 0 ]]; then
    echo "No containers found in $COMPOSE_FILE."
    exit 1
fi

echo "Available containers:"
for i in {1..${#containers[@]}}; do
    echo "  [$i] ${containers[$i]}"
done

printf "Enter the number of the container to open a shell: "
read idx

if [[ ! "$idx" =~ ^[0-9]+$ ]] || [[ $idx -lt 1 ]] || [[ $idx -gt ${#containers[@]} ]]; then
    echo "Invalid selection."
    exit 2
fi

service="${containers[$idx]}"

if [[ -z "$service" ]]; then
    echo "Invalid selection."
    exit 2
fi

# Determine default shell (prefer zsh, then bash, then sh)
shell="zsh"
if docker compose -f "$COMPOSE_FILE" ps "$service" | grep -q "Up"; then
    if ! docker compose -f "$COMPOSE_FILE" exec "$service" which zsh >/dev/null 2>&1; then
        if docker compose -f "$COMPOSE_FILE" exec "$service" which bash >/dev/null 2>&1; then
            shell="bash"
        else
            shell="sh"
        fi
    fi
else
    if ! docker compose -f "$COMPOSE_FILE" run --rm "$service" which zsh >/dev/null 2>&1; then
        if docker compose -f "$COMPOSE_FILE" run --rm "$service" which bash >/dev/null 2>&1; then
            shell="bash"
        else
            shell="sh"
        fi
    fi
fi

# Check if the service is running
if docker compose -f "$COMPOSE_FILE" ps "$service" | grep -q "Up"; then
    echo "Opening $shell in $service ..."
    docker compose -f "$COMPOSE_FILE" exec "$service" sh -c "LANG=C LC_ALL=C exec $shell"
else
    echo "Service $service is not running. Starting for shell session only..."
    docker compose -f "$COMPOSE_FILE" run --rm "$service" "$shell"
fi
