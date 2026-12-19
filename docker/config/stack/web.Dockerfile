# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Dockerfile for a Django development environment with Python, Zsh, Oh My Zsh.


# Use an official Python image as the base image.
#
# Pinned to the 3.14 line, as swxtrader: the new production host runs
# Ubuntu 26.04, whose apt ships 3.14.x. Raise this only together with the
# production interpreter.
FROM python:3.14-trixie

# Set environment variables. VIRTUAL_ENV + PATH bake the venv activation
# into the image so EVERY process form gets it — entrypoint, interactive
# shells, and non-interactive docker compose exec (which reads neither
# .zshrc nor the entrypoint). /opt/venv/bin not existing until the venv
# is created below is harmless: missing PATH entries are skipped, so the
# venv-creating RUN still resolves the system python.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST_MOUNTS_DIR=/host-mounts \
    DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH

# Your actual UID, GID on Linux if not the default 1000
ARG USERNAME=swx
ARG USER_UID=1000
ARG USER_GID=$USER_UID

# INSTALL updates and software
RUN apt-get update && apt-get upgrade -y && \
    apt-get install --no-install-recommends -y \
        curl \
        git \
        nano \
        sudo \
        zsh && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Fix ZDOTDIR overrides when opening DevContainer in VSCode
# --- Force home zsh config for all shells (Debian/Bookworm: /etc/zsh/zshenv) ---
RUN printf '%s\n' \
  '# Always use $HOME for zsh config (override VS Code tmp ZDOTDIR)' \
  'export ZDOTDIR="$HOME"' \
  '' \
  '# Load user ~/.zshrc for interactive shells (avoid double-sourcing)' \
  'if [[ -o interactive ]] && [[ -r "$HOME/.zshrc" ]] && [[ -z "$__HOME_ZSHRC_SOURCED" ]]; then' \
  '  export __HOME_ZSHRC_SOURCED=1' \
  '  source "$HOME/.zshrc"' \
  'fi' \
  >> /etc/zsh/zshenv

# Create user and groups
RUN groupadd --gid $USER_GID $USERNAME && \
    useradd -s /bin/zsh -m -u $USER_UID -g $USER_GID $USERNAME && \
    usermod -a -G $USERNAME root && \
    echo $USERNAME ALL=\(root\) NOPASSWD:ALL > /etc/sudoers.d/$USERNAME && \
    chmod 0440 /etc/sudoers.d/$USERNAME

# Create shared directories
RUN mkdir -p $HOST_MOUNTS_DIR /code /opt/venv /home/$USERNAME/certs && \
    chown $USERNAME:$USERNAME $HOST_MOUNTS_DIR /code /opt/venv && \
    chmod 775 $HOST_MOUNTS_DIR && \
    install -d -m 700 -o $USERNAME -g $USERNAME /home/$USERNAME/certs

# Install nodejs: the line 26, as the npm container and the production host
RUN curl -fsSL https://deb.nodesource.com/setup_26.x | bash - && \
    apt-get install -y nodejs && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Configure root user
WORKDIR /root
RUN chsh -s /bin/zsh root && \
    touch /root/.zsh_history && \
    sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" && \
    cp .oh-my-zsh/themes/agnoster.zsh-theme .oh-my-zsh/custom/themes && \
    sed -i 's/^ZSH_THEME=".*"/ZSH_THEME="agnoster"/' .zshrc && \
    sed -i 's/^plugins=(.*)/plugins=(aliases git history jump web-search z)/' .zshrc && \
    sed -i 's/blue/cyan/g' .oh-my-zsh/custom/themes/agnoster.zsh-theme && \
    echo 'export LANG=C.UTF-8' >> ~/.zshrc && \
    echo 'export LC_ALL=C.UTF-8' >> ~/.zshrc

# Configure non-root user
USER $USERNAME:$USERNAME
WORKDIR /home/$USERNAME

RUN touch /home/$USERNAME/.zsh_history && \
    sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" && \
    cp .oh-my-zsh/themes/agnoster.zsh-theme .oh-my-zsh/custom/themes && \
    sed -i 's/^ZSH_THEME=".*"/ZSH_THEME="agnoster"/' .zshrc && \
    sed -i 's/^plugins=(.*)/plugins=(aliases git history jump web-search z)/' .zshrc && \
    sed -i 's/blue/cyan/g' .oh-my-zsh/custom/themes/agnoster.zsh-theme && \
    echo 'export LANG=C.UTF-8' >> ~/.zshrc && \
    echo 'export LC_ALL=C.UTF-8' >> ~/.zshrc

# Create project path, has to be done with USER $USERNAME:$USERNAME for correct permissions
WORKDIR /code

# The project's own requirements and node manifest: compose hands code/
# to this build as the additional context `code` — the files production
# installs, never a copy kept beside them
COPY --from=code --chown=$USERNAME:$USERNAME requirements.txt /tmp/requirements.txt
COPY --from=code --chown=$USERNAME:$USERNAME package*.json /tmp/

# Create virtual environment and install Python dependencies
RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --no-cache-dir -U pip wheel && \
    /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

# Install Node.js dependencies exactly as the lockfile pins them. They
# seed the web-node-modules volume on its first creation.
RUN cd /tmp && \
    npm ci && \
    mv /tmp/node_modules /code/node_modules && \
    npm cache clean --force

# Final setup as root
USER root
COPY ./scripts/stack/web-entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && \
    chown $USERNAME:$USERNAME /entrypoint.sh

# Final user and entrypoint
USER $USERNAME:$USERNAME
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "/code/manage.py", "runserver", "0.0.0.0:8000"]
#CMD ["tail", "-f", "/dev/null"]
