#!/bin/zsh
# --------------------------------------------------------------------------------
# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/
#
# Script to copy the root CA certificate to the system keychain.
# --------------------------------------------------------------------------------

# Exit immediately if a command exits with a non-zero status
set -e

# Set script directory
SCRIPT_DIR="$(dirname "$(realpath "$0")")"
echo "Script directory: $SCRIPT_DIR"

# Copy the root CA certificate to the system keychain
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain "$SCRIPT_DIR/../../data/containers/wsbetswatch-nginx/certs/rootCA.pem"