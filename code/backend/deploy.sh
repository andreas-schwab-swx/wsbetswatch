#!/bin/bash

# Deployment script for wsbetswatch backend
# This script is part of the repository and moves itself to parent directory after pull

set -e  # Exit on any error

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="/home/wsbetswatch/wsbetswatch_app/src"
DEPLOY_DIR="/home/wsbetswatch/wsbetswatch_app"
REPO_URL="https://${GHUB_TOKEN}@github.com/andreas-schwab-swx/wsbetswatch-backend.git"

echo "Starting deployment..."
echo "==================================="

# Change to application directory
cd "$APP_DIR"

# Pull latest changes
echo "Pulling latest changes from repository..."
git pull "$REPO_URL"

# Move script to parent directory if we're in src/
if [ -f "$APP_DIR/deploy.sh" ]; then
    echo "Moving deploy.sh to parent directory..."
    mv "$APP_DIR/deploy.sh" "$DEPLOY_DIR/deploy.sh"
    chmod +x "$DEPLOY_DIR/deploy.sh"
    echo "Script moved to $DEPLOY_DIR/deploy.sh"
fi

echo "Deployment completed successfully!"
echo "==================================="
