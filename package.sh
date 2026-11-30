#!/usr/bin/env bash
# Package a clean app-only zip for GitHub Releases or hosting on your website.
set -euo pipefail

mkdir -p dist
OUT="dist/downloads-organizer.zip"
rm -f "$OUT"

# TODO: verify files and create clean archive excluding .venv, __pycache__, test_downloads, dist, .git
echo "Scaffold only — will package into $OUT"
