# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Dockerfile for code-server container


# Base image
FROM debian:bookworm-slim

# Set environment variables
ENV HOST_MOUNTS_DIR=/host-mounts \
    DEBIAN_FRONTEND=noninteractive \
    TZ=Europe/Vienna

# Username, UID and GID(s), get your IDs in Linux with command: id
ARG USERNAME=swx
ARG USER_UID=1000
ARG USER_GID=10

# Software dependencies
RUN set -eux \
    && apt-get update && apt-get install -y --no-install-recommends \
        bash ca-certificates curl git gnupg lsb-release locales nano \
        openssh-client passwd python3 python3-pip sudo wget zsh \
    # Set node repository and install
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y nodejs \
    # activate/generate locales
    && sed -i 's/^# *\(de_DE.UTF-8\|en_US.UTF-8\)/\1/' /etc/locale.gen \
    && locale-gen \
    && update-locale LANG=de_DE.UTF-8 \
    # Cleanup
    && rm -rf /var/lib/apt/lists/*

# Set language environment variables after setting of locales
ENV LC_ALL=de_DE.UTF-8 \
    LANG=de_DE.UTF-8

# Force-create 'swx' with exact UID/GID; overwrite anything that conflicts
RUN set -eux \
    # ensure group IDs exist (names don't matter)
    && groupadd -g "${USER_GID}" admin             || true \
    \
    # remove existing ${USERNAME} (if any)
    && if id -u "${USERNAME}" >/dev/null 2>&1; then userdel -r "${USERNAME}" || true; fi \
    # remove any user that already uses USER_UID
    && if getent passwd "${USER_UID}" >/dev/null; then \
         userdel -r "$(getent passwd "${USER_UID}" | cut -d: -f1)" || true; \
       fi \
    \
    # create fresh ${USERNAME} with requested IDs and zsh
    && useradd -m -u "${USER_UID}" -g "${USER_GID}" \
         -s /bin/zsh "${USERNAME}" \
    \
    # ensure home structure & ownership
    && mkdir -p "/home/${USERNAME}/project" "/home/${USERNAME}/.local/share/code-server" \
    && chown -R "${USER_UID}:${USER_GID}" "/home/${USERNAME}" \
    \
    # sudo NOPASSWD for ${USERNAME}
    && install -d -m 0755 /etc/sudoers.d \
    && printf '%s\n' "${USERNAME} ALL=(ALL) NOPASSWD:ALL" \
       | install -m 440 -o root -g root /dev/stdin "/etc/sudoers.d/99-${USERNAME}"

# Create shared directories
RUN mkdir -p ${HOST_MOUNTS_DIR} && \
    chown ${USERNAME}:${USER_GID} ${HOST_MOUNTS_DIR} && \
    chmod 775 ${HOST_MOUNTS_DIR}

# Create config directories for code-server and VS Code
RUN mkdir -p "/home/${USERNAME}/.config/code-server" \
             "/home/${USERNAME}/.config/Code" \
             "/home/${USERNAME}/.local/share/code-server" \
             "/home/${USERNAME}/.vscode-server" \
             "/home/${USERNAME}/.continue" && \
    chown -R ${USERNAME}:${USER_GID} "/home/${USERNAME}/.config" \
                                     "/home/${USERNAME}/.local" \
                                     "/home/${USERNAME}/.vscode-server" \
                                     "/home/${USERNAME}/.continue"

# Fix ZDOTDIR overrides when opening DevContainer in VSCode
# --- Force home zsh config for all shells (Debian/Bookworm: /etc/zsh/zshenv) ---
RUN printf '%s\n' \
  '# Always use /home/'"${USERNAME}"' for zsh config (override VS Code tmp ZDOTDIR)' \
  'export ZDOTDIR="/home/'"${USERNAME}"'"' \
  '' \
  '# Load user ~/.zshrc for interactive shells (avoid double-sourcing)' \
  'if [[ -o interactive ]] && [[ -r "/home/'"${USERNAME}"'/.zshrc" ]] && [[ -z "${__HOME_ZSHRC_SOURCED}" ]]; then' \
  '  export __HOME_ZSHRC_SOURCED=1' \
  '  source "/home/'"${USERNAME}"'/.zshrc"' \
  'fi' \
  >> /etc/zsh/zshenv
RUN usermod -s /bin/zsh ${USERNAME}

# Copy entrypoint script
COPY ./scripts/wsbetswatch-code-server-entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && \
    chown $USERNAME:$USER_GID /entrypoint.sh

# Configure non-root user
USER ${USERNAME}
WORKDIR /home/${USERNAME}

# Install oh-my-zsh
RUN set -eux; \
    touch ~/.zsh_history; \
    export RUNZSH=no CHSH=no KEEP_ZSHRC=yes && \
    sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" && \
    cp .oh-my-zsh/themes/agnoster.zsh-theme .oh-my-zsh/custom/themes && \
    sed -i 's/^ZSH_THEME=".*"/ZSH_THEME="agnoster"/' .zshrc && \
    sed -i 's/^plugins=(.*)/plugins=(aliases git history jump web-search z)/' .zshrc && \
    sed -i 's/blue/cyan/g' .oh-my-zsh/custom/themes/agnoster.zsh-theme && \
    printf '%s\n' 'export LANG=de_DE.UTF-8' 'export LC_ALL=de_DE.UTF-8' 'export LC_CTYPE=de_DE.UTF-8' >> ~/.zshrc

# Prefix directory for global npm packages in user home
RUN mkdir -p /home/${USERNAME}/.npm-global && chown -R ${USERNAME}:${USER_GID} /home/${USERNAME}/.npm-global
ENV NPM_CONFIG_PREFIX=/home/${USERNAME}/.npm-global
ENV PATH=/home/${USERNAME}/.npm-global/bin:${PATH}

# Set PATH for build context
ENV PATH=/home/${USERNAME}/.npm-global/bin:/home/${USERNAME}/.local/bin:$PATH

# Download and run code-server installation script
RUN curl -fsSL https://code-server.dev/install.sh | sh -s -- \
    --prefix=/home/${USERNAME}/.local \
    --method=standalone

# Disable telemetry by default
ENV CODE_SERVER_ARGS="--disable-telemetry --log info"

# Switch to project directory
WORKDIR /home/${USERNAME}/project

# Default port
EXPOSE 8080

# Healthcheck for container managers
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/healthz || exit 1

# Entrypoint script and CMD
ENTRYPOINT ["/entrypoint.sh"]
CMD ["/home/swx/.local/bin/code-server", "--bind-addr", "0.0.0.0:8080", "--auth", "password", "/home/swx/project"]
# CMD ["tail", "-f", "/dev/null"]
