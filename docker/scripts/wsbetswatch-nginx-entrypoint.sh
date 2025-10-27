#!/bin/bash

# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Entrypoint script for an NGINX development environment.


# Exit immediately if a command exits with a non-zero status
set -e

# Wait for certificates to be available
echo "Waiting for SSL certificates..."
max_attempts=30
attempt=0

while [ $attempt -lt $max_attempts ]; do
    if [ -f "/etc/nginx/certs/wsbetswatch-django.pem" ] && [ -f "/etc/nginx/certs/wsbetswatch-django-key.pem" ]; then
        echo "SSL certificates found!"
        break
    fi
    
    echo "Attempt $((attempt + 1))/$max_attempts: Certificates not ready, waiting 2 seconds..."
    sleep 2
    attempt=$((attempt + 1))
done

if [ $attempt -eq $max_attempts ]; then
    echo "Error: SSL certificates not found after $max_attempts attempts"
    exit 1
fi

# Check if the NGINX configuration file exists
if [ ! -s "/etc/nginx/conf.d/default.conf" ]; then
    echo "NGINX configuration file is empty. Copying default configuration..."
    # Copy default NGINX configuration file
    cp /tmp/default.conf /etc/nginx/conf.d/default.conf
    echo "Default NGINX configuration file copied."
else
    echo "NGINX configuration file already exists. Skipping copy."
fi

# Test nginx configuration
echo "Testing nginx configuration..."
nginx -t

# Start nginx in foreground mode
echo "Starting nginx..."
exec nginx -g "daemon off;"