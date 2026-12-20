#!/bin/zsh
# --------------------------------------------------------------------------------
# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/
#
# Script to install or remove the root CA certificate from the system keychain.
# If the certificate is already installed, the user is prompted to remove it.
#
# Every machine's stack has its own root, "mkcert root@wsbetswatch-<MACHINE_NAME>",
# named after the mkcert container's hostname (docker/compose.yml), so the
# roots of wsbetswatch and swxtrader stand side by side and replacing one
# never touches the other. A root under another name is removed in Keychain Access.
#
# Usage:
#   ./docker/scripts/mac/trust-root-cert.sh
# --------------------------------------------------------------------------------

# Exit immediately if a command exits with a non-zero status
set -e

# Set script directory and certificate path
SCRIPT_DIR="$(dirname "$(realpath "$0")")"
CERT="$SCRIPT_DIR/../../../data/containers/nginx/certs/rootCA.pem"

# Extract the Common Name from the certificate
CN=$(openssl x509 -noout -subject -in "$CERT" | sed 's/.*CN *= *//')

# Determine what needs to be done before asking for the password
REMOVE=false
if security find-certificate -c "$CN" /Library/Keychains/System.keychain &>/dev/null; then
    echo -n "Certificate '$CN' is already installed. Do you want to remove it first? [Y/n] "
    read ANSWER
    if [[ -z "$ANSWER" || "$ANSWER" =~ ^[Yy]$ ]]; then
        REMOVE=true
    fi
fi

# Ask for the password once, then execute all privileged operations together
sudo -v

if $REMOVE; then
    # Get the fingerprint from the keychain (not from the local file, which may
    # differ if the certificate was regenerated).
    FINGERPRINT=$(security find-certificate -c "$CN" -Z /Library/Keychains/System.keychain \
        | awk '/SHA-1 hash:/{sub(/.*: */,""); gsub(/ /,""); print}')

    if [[ -z "$FINGERPRINT" ]]; then
        echo "Could not determine fingerprint from keychain, skipping removal."
    else
        # Remove trust settings first (may fail if none exist, that's ok)
        if sudo security remove-trusted-cert -d "$CERT" 2>/dev/null; then
            echo "Trust settings removed."
        else
            echo "No trust settings found, skipping trust removal."
        fi

        # Delete the certificate from the system keychain
        sudo security delete-certificate -Z "$FINGERPRINT" /Library/Keychains/System.keychain
        echo "Certificate removed."
    fi
fi

sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain "$CERT"
echo "New Certificate '$CN' installed successfully."
