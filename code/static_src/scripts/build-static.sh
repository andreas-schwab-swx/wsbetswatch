#!/bin/sh
# Copyright (C) 2025 softworx by andreas schwab
# Licensed under GPL v3 - see LICENSE file or https://www.gnu.org/licenses/

# Build script for static assets
#
# static/ is pure build output and not tracked: every file in it comes from
# static_src/ or node_modules/. POSIX sh, so the same script runs in the
# Alpine npm container, in the web container and on production.

set -e

# Change to the project directory (code/), two levels above this script
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR/../.."

mkdir -p static/css static/js static/webfonts static/img

# Compile SCSS
sass --no-source-map --style compressed \
    --silence-deprecation=import \
    --silence-deprecation=global-builtin \
    --silence-deprecation=color-functions \
    --silence-deprecation=if-function \
    static_src/scss:static/css

# Copy Bootstrap JS
cp node_modules/bootstrap/dist/js/bootstrap.bundle.min.js static/js/
cp node_modules/@popperjs/core/dist/umd/popper.min.js static/js/

# Strip sourcemap references: the .map files are not shipped
# Using grep -v for portability across macOS (BSD sed) and Linux (GNU sed)
for f in static/js/bootstrap.bundle.min.js static/js/popper.min.js; do
    grep -v '^//# sourceMappingURL=' "$f" > "$f.tmp" && mv "$f.tmp" "$f"
done

# Copy FontAwesome webfonts (only needed ones)
cp node_modules/@fortawesome/fontawesome-free/webfonts/fa-brands-400.woff2 static/webfonts/
cp node_modules/@fortawesome/fontawesome-free/webfonts/fa-solid-900.woff2 static/webfonts/
cp node_modules/@fortawesome/fontawesome-free/webfonts/fa-regular-400.woff2 static/webfonts/

# Copy Fira Sans webfonts (.woff2 + .woff, fontsource CSS references both)
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-400-normal.woff2 static/webfonts/
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-400-normal.woff static/webfonts/
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-400-italic.woff2 static/webfonts/
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-400-italic.woff static/webfonts/
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-700-normal.woff2 static/webfonts/
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-700-normal.woff static/webfonts/
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-700-italic.woff2 static/webfonts/
cp node_modules/@fontsource/fira-sans/files/fira-sans-latin-700-italic.woff static/webfonts/

# Copy images (favicon, logo, social preview)
cp static_src/img/* static/img/

echo "Static assets built successfully"
