#!/bin/bash

# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Entrypoint script for mkcert certificate generation.
# Generates the certificate for the names in MKCERT_NAMES (comma-separated,
# from docker/.env — each machine its own). The root CA is named after the
# container's hostname, wsbetswatch-<MACHINE_NAME> (compose.yml), so every
# machine's root reads "mkcert root@wsbetswatch-<MACHINE_NAME>".


# Exit on error
set -e

: "${MKCERT_NAMES:?MKCERT_NAMES missing - set it in docker/.env}"
IFS=',' read -ra NAMES <<< "${MKCERT_NAMES}"

# Define certificate directory and files
CERT_DIR="/certs"
CERT_FILE="${CERT_DIR}/wsbetswatch.pem"
KEY_FILE="${CERT_DIR}/wsbetswatch-key.pem"

# Create certificate directory if it doesn't exist
mkdir -p ${CERT_DIR}

# The root CA with its key lives in the mounted caroot directory
export CAROOT=/root/.local/share/mkcert

# Install the local CA in the system trust store (only once)
mkcert -install

# Check if certificates already exist
if [ -f "${CERT_FILE}" ] && [ -f "${KEY_FILE}" ]; then
    echo "Certificates already exist. Skipping generation."
else
    echo "Generating wsbetswatch development certificate..."
    mkcert -key-file ${KEY_FILE} -cert-file ${CERT_FILE} "${NAMES[@]}"
    chmod 644 ${CERT_FILE} ${KEY_FILE}
    echo "wsbetswatch development certificate generated."

    # Copy the root CA certificate to the certs directory (only when
    # generating certificates), as PEM and as DER for other systems
    ROOT_CA_FILE="${CAROOT}/rootCA.pem"
    if [ -f "${ROOT_CA_FILE}" ]; then
        cp "${ROOT_CA_FILE}" "${CERT_DIR}/rootCA.pem"
        openssl x509 -in "${ROOT_CA_FILE}" -outform der -out "${CERT_DIR}/rootCA.cer"
        chmod 644 ${CERT_DIR}/rootCA.pem ${CERT_DIR}/rootCA.cer
        echo "Root CA certificate copied to ${CERT_DIR}/rootCA.pem and ${CERT_DIR}/rootCA.cer"
    else
        echo "Warning: Root CA certificate not found at ${ROOT_CA_FILE}"
    fi
fi

echo "Certificate setup complete."
