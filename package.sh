#!/usr/bin/env bash
# Package a clean app-only zip for GitHub Releases or hosting on your website.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

mkdir -p dist
OUT="dist/downloads-organizer.zip"
rm -f "$OUT"

REQUIRED=(organize.py gui.py organizer requirements.txt README.md)
for path in "${REQUIRED[@]}"; do
    if [[ ! -e "$path" ]]; then
        echo "Error: missing required path: $path" >&2
        exit 1
    fi
done

FILES=("${REQUIRED[@]}")
if [[ -f "Modelfile" ]]; then
    FILES+=(Modelfile)
fi

zip -r "$OUT" "${FILES[@]}" \
    -x "*/__pycache__/*" \
    -x "*.pyc" \
    -x "*.pyo" \
    -x "*.DS_Store" \
    -x ".venv/*" \
    -x "test_downloads/*" \
    -x "tests/*" \
    -x "dist/*" \
    -x ".git/*"

echo "Packaged app into $OUT"
