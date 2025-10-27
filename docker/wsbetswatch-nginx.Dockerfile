# --------------------------------------------------------------------------------
# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/
#
# Dockerfile for a NGINX development environment with Alpine, Bash, Nano, Git, Curl, Zsh.
# --------------------------------------------------------------------------------

# Use an official NGINX image as the base image
FROM nginx:1.29-alpine

WORKDIR /root

# Install bash, nano, git, curl, zsh
# Use apk update to ensure the package index is up-to-date
# Use apk add --no-cache to install packages without caching the index
RUN apk update
RUN apk add --no-cache bash nano git curl

RUN rm /etc/nginx/conf.d/default.conf
RUN touch /etc/nginx/conf.d/default.conf

# Copy NGINX configuration file to tmp directory
COPY ./config/wsbetswatch-nginx-default.conf /tmp/default.conf

# Copy and set entrypoint script
COPY ./scripts/wsbetswatch-nginx-entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]