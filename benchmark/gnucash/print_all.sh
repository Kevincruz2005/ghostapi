#!/usr/bin/env bash
# Print every page in DIR/html to DIR/pdf. WebKit prints one page at a time, so a few processes share the work.
# Usage: print_all.sh DIR
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
i=0
for page in "$1"/html/*.html; do
  mkdir -p "$work/$((i % 6))"
  cp "$page" "$work/$((i++ % 6))/"
done
for part in "$work"/*; do
  python3 "$here/print_pdf.py" "$part" "$1/pdf" &
done
wait
