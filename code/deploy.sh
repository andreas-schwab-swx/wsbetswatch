#!/usr/bin/zsh

# Deployment script for wsbetswatch backend
# This script is part of the repository and moves itself to parent directory after pull

set -e  # Exit on any error

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="/home/wsbetswatch/wsbetswatch_app/src"
DEPLOY_DIR="/home/wsbetswatch/wsbetswatch_app"
# Deploy log lives next to the application log (LOG_DIR), which is owned by the app user.
# The former location /var/log/wsbetswatch_app is owned by a stale UID and is not writable.
LOG_FILE="$DEPLOY_DIR/logs/deploy.log"
GUNICORN_SERVICE="wsbetswatch-gunicorn.service"
REPO_URL="https://${GHUB_TOKEN}@github.com/andreas-schwab-swx/wsbetswatch-backend.git"

# Redirect all output to log file and console
mkdir -p "$(dirname "$LOG_FILE")"
exec 1> >(tee -a "$LOG_FILE")
exec 2>&1

echo ""
echo ""
echo "Starting deployment at $(date '+%Y-%m-%d %H:%M:%S %Z')"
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
# Migrations are created in development and committed to the repository.
# Never run makemigrations here: it creates untracked migration files on the server
# that diverge from the repository.
echo "Running database migrations..."
python manage.py migrate --no-input

# Collect static files
echo "Collecting static files..."
python manage.py collectstatic --no-input

# Reload Gunicorn gracefully so the new code is served.
# HUP to the master process starts new workers with freshly imported code and
# shuts down the old ones gracefully. No sudo needed, the master runs as the app user.
echo "Reloading Gunicorn..."
GUNICORN_PID="$(systemctl show --property MainPID --value "$GUNICORN_SERVICE" || true)"
if [ -n "$GUNICORN_PID" ] && [ "$GUNICORN_PID" != "0" ]; then
    kill -HUP "$GUNICORN_PID"
    echo "Sent HUP to Gunicorn master (PID $GUNICORN_PID)"
else
    echo "WARNING: $GUNICORN_SERVICE is not running, new code is not served yet"
fi

echo "Deployment completed successfully at $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo "==================================="
