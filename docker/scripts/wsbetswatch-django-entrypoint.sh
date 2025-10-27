#!/bin/zsh

# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Entrypoint script for a Django development environment.


# Exit immediately if a command exits with a non-zero status
set -e

# Define USERNAME
USERNAME=swx

# Setup zsh config: only if links don't exist yet
if [ ! -L /root/.zshrc ] || [ ! -L /root/.zsh_history ] || [ ! -L /home/$USERNAME/.zshrc ] || [ ! -L /home/$USERNAME/.zsh_history ]; then
    # Move files to host-mounts if they don't exist there yet
    sudo [ ! -e /host-mounts/.root_zshrc ] && sudo mv /root/.zshrc /host-mounts/.root_zshrc 2>/dev/null || true
    sudo [ ! -e /host-mounts/.root_zsh_history ] && sudo mv /root/.zsh_history /host-mounts/.root_zsh_history 2>/dev/null || true
    [ ! -e /host-mounts/.${USERNAME}_zshrc ] && mv /home/$USERNAME/.zshrc /host-mounts/.${USERNAME}_zshrc 2>/dev/null || true
    [ ! -e /host-mounts/.${USERNAME}_zsh_history ] && mv /home/$USERNAME/.zsh_history /host-mounts/.${USERNAME}_zsh_history 2>/dev/null || true
    # Create links
    sudo ln -sf /host-mounts/.root_zshrc /root/.zshrc
    sudo ln -sf /host-mounts/.root_zsh_history /root/.zsh_history
    ln -sf /host-mounts/.${USERNAME}_zshrc /home/$USERNAME/.zshrc
    ln -sf /host-mounts/.${USERNAME}_zsh_history /home/$USERNAME/.zsh_history
    # Fix ownership
    sudo chown root:root /host-mounts/.root_* 2>/dev/null || true
    chown $USERNAME:$USERNAME /host-mounts/.${USERNAME}_* 2>/dev/null || true
fi

# Setup Claude config: only if links don't exist yet
if [ ! -L /home/$USERNAME/.claude.json ] || [ ! -L /home/$USERNAME/.claude.json.backup ]; then
    # Move files to host-mounts if they don't exist there yet
    [ ! -e /host-mounts/.${USERNAME}_claude.json ] && [ -f /home/$USERNAME/.claude.json ] && mv /home/$USERNAME/.claude.json /host-mounts/.${USERNAME}_claude.json 2>/dev/null || true
    [ ! -e /host-mounts/.${USERNAME}_claude.json.backup ] && [ -f /home/$USERNAME/.claude.json.backup ] && mv /home/$USERNAME/.claude.json.backup /host-mounts/.${USERNAME}_claude.json.backup 2>/dev/null || true
    # Create empty files if they don't exist
    [ ! -e /host-mounts/.${USERNAME}_claude.json ] && touch /host-mounts/.${USERNAME}_claude.json
    [ ! -e /host-mounts/.${USERNAME}_claude.json.backup ] && touch /host-mounts/.${USERNAME}_claude.json.backup
    # Create links
    ln -sf /host-mounts/.${USERNAME}_claude.json /home/$USERNAME/.claude.json
    ln -sf /host-mounts/.${USERNAME}_claude.json.backup /home/$USERNAME/.claude.json.backup
    # Fix ownership
    chown $USERNAME:$USERNAME /host-mounts/.${USERNAME}_claude.* 2>/dev/null || true
fi

# Create symlink from /code/.venv to /.venv if it doesn't exist
# This allows VS Code in the dev container to access the venv through /code/.venv
# while the actual venv files are stored in the /.venv volume (not on the host).
# The symlink will exist on the host but won't work there since /.venv only exists in the container.
# Inside the dev container, the symlink works perfectly and VS Code can access the venv for IntelliSense.
if [ ! -L "/code/.venv" ]; then
    echo "Creating symlink /code/.venv -> /.venv..."
    ln -s /.venv /code/.venv
fi

# Create virtual environment if it doesn't exist
if [ ! -f "/.venv/bin/activate" ]; then
    echo "Creating virtual environment in /.venv..."
    python -m venv /.venv
    /.venv/bin/pip install -U pip wheel
    /.venv/bin/pip install -r /tmp/requirements.txt
    echo "Virtual environment created and dependencies installed."

    # Add venv to PATH in .zshrc (only once during venv creation)
    if [ -f /home/$USERNAME/.zshrc ]; then
        cat >> /home/$USERNAME/.zshrc << 'EOF'

# Python virtual environment
export VIRTUAL_ENV=/.venv
export PATH="/.venv/bin:$PATH"
EOF
    fi
fi

# Activate virtual environment for this script and all child processes
source /.venv/bin/activate

# Create static file directories if they don't exist
if [ ! -d "/code/static_src" ]; then
    echo "Creating static file structure..."
    mkdir -p /code/static_src/scss /code/static_src/js
    mkdir -p /code/static/css /code/static/js
    touch /code/static_src/scss/_custom.scss
    touch /code/static_src/scss/main.scss
    touch /code/static_src/js/main.js
    echo "Static directories and files created."
fi

# Setup npm dependencies if node_modules doesn't exist
if [ ! -d "/code/node_modules" ]; then
    echo "Installing npm dependencies..."
    cp /tmp/package.json /code/package.json
    cd /code
    npm install
    echo "npm dependencies installed."
fi

# Build static assets if they don't exist
if [ ! -f "/code/static/css/styles.css" ] || [ ! -f "/code/static/js/bootstrap.bundle.min.js" ]; then
    echo "Building static assets..."
    cd /code
    npm run build 2>/dev/null || echo "Build failed or no files to compile yet (will be created later)."
fi

# Check if file manage.py exists
if [ ! -f "/code/manage.py" ]; then
    # manage.py does not exist, create the project wsbetswatch_django
    echo "Creating Django project wsbetswatch_django..."
    cd /code
    /code/.venv/bin/django-admin startproject wsbetswatch_django .

    # Add django-extensions to INSTALLED_APPS for runserver_plus, only if it is not already there
    SETTINGS_FILE="/code/wsbetswatch_django/settings.py"

    # Only patch if django_extensions is not already in INSTALLED_APPS
    if ! grep -q "'django_extensions'" "$SETTINGS_FILE"; then
        # Insert django_extensions at the end of INSTALLED_APPS
        sed -i "/^INSTALLED_APPS\s*=/,/^]/ {
            /]/ i\    'django_extensions',
            t
        }" "$SETTINGS_FILE"
        echo "Inserted 'django_extensions' into INSTALLED_APPS in $SETTINGS_FILE"
    fi
fi


# Execute the command of the container
exec "$@"
