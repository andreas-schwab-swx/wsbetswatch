# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Dockerfile for a mkcert development environment with Go.


# Use the golang image as a builder
FROM golang:1.25-alpine3.22 AS builder

# Install dependencies
RUN apk update
RUN apk add --no-cache \
    git \
    bash \
    gcc \
    musl-dev

# Set up working directory
WORKDIR /app

# Clone mkcert repository and checkout the latest tag
RUN git clone https://github.com/FiloSottile/mkcert.git .
RUN latest_tag=$(git describe --tags $(git rev-list --tags --max-count=1))
RUN git checkout $latest_tag

# Build mkcert binary based on target architecture
RUN go env -w GOOS=linux
RUN go env -w GOARCH=amd64
RUN go build -ldflags "-X main.Version=$latest_tag" -o mkcert

# Create minimal final image with mkcert binary
FROM alpine:3.22

# Install nss-tools to manage certificates
RUN apk add --no-cache nss-tools ca-certificates bash nano

# Copy mkcert binary from builder stage
COPY --from=builder /app/mkcert /usr/local/bin/mkcert

# Copy, chmod and set rights for generate-certs.sh
COPY ./scripts/wsbetswatch-mkcert-entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

# Create the directory for certificates
RUN mkdir -p /certs

# Set working directory
WORKDIR /certs

# Set entrypoint to entrypoint.sh
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]