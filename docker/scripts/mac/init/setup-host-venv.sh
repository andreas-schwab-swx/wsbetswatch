#!/bin/bash

# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Creates a local .venv with Python dependencies for VS Code IntelliSense on the host.
# Run from the project root: ./docker/scripts/mac/init/setup-host-venv.sh
# Re-run to update after changing requirements.

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
VENV_DIR="$PROJECT_ROOT/.venv"
REQUIREMENTS="$PROJECT_ROOT/code/requirements.txt"

# The interpreter line of the containers (docker/config/stack/web.Dockerfile)
# and of production, raised only together with them. Homebrew's python3
# follows the newest line; the versioned formula python@3.14 stays on 3.14.
PYTHON=python3.14

if [ ! -f "$REQUIREMENTS" ]; then
    echo "Error: $REQUIREMENTS not found"
    exit 1
fi

if ! command -v "$PYTHON" >/dev/null; then
    echo "Error: $PYTHON not found - brew install python@3.14"
    exit 1
fi

# A .venv on another line is made anew: it holds nothing but what
# requirements.txt installs.
if [ -d "$VENV_DIR" ] && [ "$("$VENV_DIR/bin/python" -c 'import sys; print("python%d.%d" % sys.version_info[:2])' 2>/dev/null)" != "$PYTHON" ]; then
    echo "Removing .venv: it does not run $PYTHON"
    rm -rf "$VENV_DIR"
fi

if [ ! -d "$VENV_DIR" ]; then
    echo "Creating .venv..."
    "$PYTHON" -m venv "$VENV_DIR"
    "$VENV_DIR/bin/pip" install -q -U pip wheel
fi

echo "Installing dependencies..."
"$VENV_DIR/bin/pip" install -q -r "$REQUIREMENTS"

echo "Done. VS Code interpreter: ${VENV_DIR}/bin/python"
