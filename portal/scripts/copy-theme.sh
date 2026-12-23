#!/usr/bin/env bash
# Usage: ./scripts/copy-theme.sh /path/to/target-app
set -euo pipefail
TARGET="${1:?target angular app path required}"
mkdir -p "$TARGET/src/themes"
cp -r src/themes/. "$TARGET/src/themes/"
echo "Copied theme to $TARGET/src/themes/"
echo "Next: add src/themes/*.css to $TARGET/angular.json styles array (see themes/README.md)."