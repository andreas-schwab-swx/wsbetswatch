#!/bin/bash

# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Entrypoint script for code-server container.


# Exit immediately if a command exits with a non-zero status
set -e

# Define USERNAME
USERNAME=swx

# Setup zsh config: only if links don't exist yet
if [ ! -L /home/$USERNAME/.zshrc ] || [ ! -L /home/$USERNAME/.zsh_history ]; then
    # Move files to host-mounts if they don't exist there yet
    [ ! -e /host-mounts/.${USERNAME}_zshrc ] && [ -f /home/$USERNAME/.zshrc ] && mv /home/$USERNAME/.zshrc /host-mounts/.${USERNAME}_zshrc 2>/dev/null || true
    [ ! -e /host-mounts/.${USERNAME}_zsh_history ] && [ -f /home/$USERNAME/.zsh_history ] && mv /home/$USERNAME/.zsh_history /host-mounts/.${USERNAME}_zsh_history 2>/dev/null || true
    # Create links
    ln -sf /host-mounts/.${USERNAME}_zshrc /home/$USERNAME/.zshrc
    ln -sf /host-mounts/.${USERNAME}_zsh_history /home/$USERNAME/.zsh_history
    # Fix ownership
    chown $USERNAME:$USERNAME /host-mounts/.${USERNAME}_* 2>/dev/null || true
fi

# Execute command
exec "$@"
