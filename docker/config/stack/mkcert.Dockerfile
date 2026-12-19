# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Dockerfile for a mkcert development environment with Go.


# Use the golang image as a builder
FROM golang:1.25-alpine3.23 AS builder

# Install dependencies
RUN apk update && \
    apk add --no-cache \
        git \
        bash \
        gcc \
        musl-dev

# Set up working directory
WORKDIR /app

# Clone mkcert repository and build from latest tag
RUN git clone https://github.com/FiloSottile/mkcert.git . && \
    latest_tag=$(git describe --tags $(git rev-list --tags --max-count=1)) && \
    git checkout $latest_tag && \
    go env -w GOOS=linux && \
    go env -w GOARCH=amd64 && \
    go build -ldflags "-X main.Version=$latest_tag" -o mkcert

# Create minimal final image with mkcert binary
FROM alpine:3.23

# Install nss-tools to manage certificates
RUN apk add --no-cache nss-tools ca-certificates openssl bash

# Copy mkcert binary from builder stage
COPY --from=builder /app/mkcert /usr/local/bin/mkcert

# Copy entrypoint script
COPY ./scripts/stack/mkcert-entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

# Create the directory for certificates
RUN mkdir -p /certs

# Set working directory
WORKDIR /certs

# Set entrypoint
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
