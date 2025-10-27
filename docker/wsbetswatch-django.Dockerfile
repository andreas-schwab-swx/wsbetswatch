# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Dockerfile for a Django development environment with Python, Zsh, Oh My Zsh.


# Use an official Python image as the base image
FROM python:3.13-trixie

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    HOST_MOUNTS_DIR=/host-mounts \
    DEBIAN_FRONTEND=noninteractive \
    LC_ALL=C \
    LANG=C

# Your actual UID, GID on Linux if not the default 1000
ARG USERNAME=swx
ARG USER_UID=1000
ARG USER_GID=$USER_UID

# INSTALL updates and software
RUN apt update && apt upgrade -y && \
    apt install --no-install-recommends -y \
        cron \
        curl \
        git \
        gcc \
        nano \
        sudo \
        zsh \
        locales && \
    touch /var/log/cron.log && \
    sed -i 's/^# *\(de_DE.UTF-8\|en_US.UTF-8\)/\1/' /etc/locale.gen && \
    dpkg-reconfigure --frontend=noninteractive locales && \
    update-locale LANG=de_DE.UTF-8 && \
    apt clean && \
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

# Set final locale environment
ENV LANG=de_DE.UTF-8 \
    LC_ALL=de_DE.UTF-8 \
    LANGUAGE=de_DE:de

# Create user and groups
RUN groupadd --gid $USER_GID $USERNAME && \
    useradd -s /bin/zsh -m -u $USER_UID -g $USER_GID $USERNAME && \
    usermod -a -G $USERNAME root && \
    echo $USERNAME ALL=\(root\) NOPASSWD:ALL > /etc/sudoers.d/$USERNAME && \
    chmod 0440 /etc/sudoers.d/$USERNAME

# Create shared directories
RUN mkdir -p $HOST_MOUNTS_DIR /code /.venv /home/$USERNAME/certs && \
    chown $USERNAME:$USERNAME $HOST_MOUNTS_DIR /code /.venv && \
    chmod 775 $HOST_MOUNTS_DIR && \
    install -d -m 700 -o $USERNAME -g $USERNAME /home/$USERNAME/certs

# Install nodejs
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - && \
    apt install -y nodejs

# Install Claude code and Anthropic codex
RUN npm install -g --verbose @anthropic-ai/claude-code@latest @openai/codex@latest

# Configure root user
WORKDIR /root
RUN chsh -s /bin/zsh root && \
    touch /root/.zsh_history && \
    sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" && \
    cp .oh-my-zsh/themes/agnoster.zsh-theme .oh-my-zsh/custom/themes && \
    sed -i 's/^ZSH_THEME=".*"/ZSH_THEME="agnoster"/' .zshrc && \
    sed -i 's/^plugins=(.*)/plugins=(aliases git history jump web-search z)/' .zshrc && \
    sed -i 's/blue/cyan/g' .oh-my-zsh/custom/themes/agnoster.zsh-theme && \
    echo 'export LANG=de_DE.UTF-8' >> ~/.zshrc && \
    echo 'export LC_ALL=de_DE.UTF-8' >> ~/.zshrc && \
    echo 'export LC_CTYPE=de_DE.UTF-8' >> ~/.zshrc

# Configure non-root user
USER $USERNAME:$USERNAME
WORKDIR /home/$USERNAME

RUN touch /home/$USERNAME/.zsh_history && \
    sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" && \
    cp .oh-my-zsh/themes/agnoster.zsh-theme .oh-my-zsh/custom/themes && \
    sed -i 's/^ZSH_THEME=".*"/ZSH_THEME="agnoster"/' .zshrc && \
    sed -i 's/^plugins=(.*)/plugins=(aliases git history jump web-search z)/' .zshrc && \
    sed -i 's/blue/cyan/g' .oh-my-zsh/custom/themes/agnoster.zsh-theme && \
    echo 'export LANG=de_DE.UTF-8' >> ~/.zshrc && \
    echo 'export LC_ALL=de_DE.UTF-8' >> ~/.zshrc && \
    echo 'export LC_CTYPE=de_DE.UTF-8' >> ~/.zshrc

# Create project path, has to be done with USER $USERNAME:$USERNAME for correct permissions
WORKDIR /code

# Copy Python requirements file and install dependencies
COPY ./config/wsbetswatch-django-requirements.txt /tmp/requirements.txt

# Copy Node.js package.json for npm dependencies
COPY ./config/wsbetswatch-django-package.json /tmp/package.json

# Create Claude configuration directory
RUN mkdir -p /home/$USERNAME/.claude && \
    chown -R $USERNAME:$USERNAME /home/$USERNAME/.claude

# Final setup as root
USER root
COPY ./scripts/wsbetswatch-django-entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && \
    chown $USERNAME:$USERNAME /entrypoint.sh

# Final user and entrypoint
USER $USERNAME:$USERNAME
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "/code/manage.py", "runserver", "0.0.0.0:8000"]
#CMD ["tail", "-f", "/dev/null"]