#!/usr/bin/zsh

# Deployment script for wsbetswatch backend
# This script is part of the repository and moves itself to parent directory after pull

set -e  # Exit on any error

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="/home/wsbetswatch/wsbetswatch_app/src"
DEPLOY_DIR="/home/wsbetswatch/wsbetswatch_app"
LOG_FILE="/var/log/wsbetswatch_app/deploy.log"
REPO_URL="https://${GHUB_TOKEN}@github.com/andreas-schwab-swx/wsbetswatch-backend.git"

# Redirect all output to log file and console
exec 1> >(tee -a "$LOG_FILE")
exec 2>&1

echo ""
echo ""
echo "Starting deployment...TESTING"
echo "==================================="

# Change to application directory
cd "$APP_DIR"

# Pull latest changes
echo "Pulling latest changes from repository..."
git pull "$REPO_URL"

# Move script to parent directory if it exists in src/, then re-execute
if [ -f "$APP_DIR/deploy.sh" ]; then
    echo "Moving deploy.sh to parent directory..."
    mv "$APP_DIR/deploy.sh" "$DEPLOY_DIR/deploy.sh"
    chmod +x "$DEPLOY_DIR/deploy.sh"
    echo "Re-executing updated script..."
    exec "$DEPLOY_DIR/deploy.sh"
fi

# Activate virtual environment
echo "Activating virtual environment..."
source "$DEPLOY_DIR/.venv/bin/activate"

# Build static assets (compile SCSS/Bootstrap)
echo "Building static assets..."
cd "$APP_DIR"
npm run build

# Run database migrations
echo "Running database migrations..."
python manage.py makemigrations
python manage.py migrate

# Collect static files
echo "Collecting static files..."
python manage.py collectstatic --no-input

echo "Deployment completed successfully!"
echo "==================================="
