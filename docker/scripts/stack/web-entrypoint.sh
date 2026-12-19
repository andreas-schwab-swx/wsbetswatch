#!/bin/zsh

# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Entrypoint script for a Django development environment.


# Exit immediately on errors:
# -e: Exit on command failure
# -u: Exit on undefined variable usage
# -o pipefail: Exit on pipe failure
set -euo pipefail

# Define USERNAME
USERNAME=swx

# Generic function to setup persistent files with symlinks
# Usage: host_mounts_ln USER HOME PREFIX USE_SUDO FILE1 [FILE2 ...]
host_mounts_ln() {
    local user=$1 home=$2 prefix=$3 use_sudo=$4
    shift 4
    local files=("$@")

    for file in "${files[@]}"; do
        local src="${home}/${file}"
        local dst="/host-mounts/.${prefix}_${file#.}"  # Remove leading dot from filename

        # Move file to host-mounts if it doesn't exist there yet; every test
        # runs with sudo too, as the user cannot look into /root
        ${use_sudo} [ ! -e "$dst" ] && ${use_sudo} [ -f "$src" ] && ${use_sudo} mv "$src" "$dst" 2>/dev/null || true
        # Create empty file if it still doesn't exist
        ${use_sudo} [ ! -e "$dst" ] && ${use_sudo} touch "$dst"
        # Create symlink
        ${use_sudo} ln -sf "$dst" "$src"
    done

    # Fix ownership
    ${use_sudo} chown ${user}:${user} /host-mounts/.${prefix}_* 2>/dev/null || true
}

# Setup zsh config: only if links don't exist yet
if [ ! -L /root/.zshrc ] || [ ! -L /root/.zsh_history ] || [ ! -L /home/$USERNAME/.zshrc ] || [ ! -L /home/$USERNAME/.zsh_history ]; then
    host_mounts_ln "root" "/root" "root" "sudo" ".zshrc" ".zsh_history"
    host_mounts_ln "$USERNAME" "/home/$USERNAME" "$USERNAME" "" ".zshrc" ".zsh_history"
fi

# Install Python dependencies from code/requirements.txt: the image's venv
# (/opt/venv, on PATH through the image) follows a changed list after a
# restart, without a rebuild
pip install -q -r /code/requirements.txt


# Execute the command of the container
exec "$@"
