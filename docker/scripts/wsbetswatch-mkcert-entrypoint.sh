#!/bin/bash

# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Entrypoint script for a mkcert development environment.


# Exit on error
set -e

# Define certificate directory and files
CERT_DIR="/certs"
CERT_FILE="${CERT_DIR}/wsbetswatch-django.pem"
KEY_FILE="${CERT_DIR}/wsbetswatch-django-key.pem"

# Create certificate directory if it doesn't exist
mkdir -p ${CERT_DIR}

# Check if certificates already exist
if [ -f "${CERT_FILE}" ] && [ -f "${KEY_FILE}" ]; then
    echo "Certificates already exist. Skipping generation."
else
    echo "Generating certificates..."

    # Install the local CA in the system trust store
    mkcert -install

    # Generate certificates for localhost and other domains
    mkcert -key-file ${KEY_FILE} -cert-file ${CERT_FILE} \
        # Local ip addresses
        localhost 127.0.0.1 192.168.0.1 192.168.0.101 \
        # AdHoc alias ip addresses
        192.168.1.88 192.168.2.1 \
        # Tailscale ip address
        100.91.223.62 \
        # ipv6
         ::1 \
         # Hostnames in /etc/hosts
         wsbetswatch-django.local \
         pgadmin.wsbetswatch-django.local \
         code-server.wsbetswatch-django.local

    echo "Certificates generated successfully."

    # Copy the root CA certificate to the certs directory
    ROOT_CA_FILE="/root/.local/share/mkcert/rootCA.pem"
    if [ -f "${ROOT_CA_FILE}" ]; then
        cp "${ROOT_CA_FILE}" "${CERT_DIR}/rootCA.pem"
        echo "Root CA certificate copied to ${CERT_DIR}/rootCA.pem"
    else
        echo "Warning: Root CA certificate not found at ${ROOT_CA_FILE}"
    fi

    # Set appropriate permissions
    chmod 644 ${CERT_FILE} ${KEY_FILE}
    if [ -f "${CERT_DIR}/rootCA.pem" ]; then
        chmod 644 ${CERT_DIR}/rootCA.pem
    fi

    echo "Certificate setup complete."
fi
