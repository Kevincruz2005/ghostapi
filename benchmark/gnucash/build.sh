#!/usr/bin/env bash
# Build the GnuCash corpus: book -> GnuCash report HTML -> PDF through GnuCash's print engine.
# Usage: build.sh OUT_DIR COUNT SEED [LOCALE]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$1 count=$2 seed=$3 locale=${4:-en_IN.utf8}
mkdir -p "$out/html" "$out/profile"
cp "$here/config-user.scm" "$out/profile/"
export GNC_CONFIG_HOME=$out/profile GNC_DATA_HOME=$out/profile GHOSTAPI_HTML_DIR=$out/html LC_ALL=$locale
python3 "$here/make_book.py" "$out" "$count" "$seed"
gnucash-cli --logto "$out/profile/gnucash.log" --report run --name "Print every invoice" --output-file /dev/null "$out/clinic.gnucash"
# WebKit prints one page at a time, so split the work over a few processes.
ls "$out/html" | awk -v n=6 '{print > "'"$out"'/profile/part" NR % n}'
for part in "$out"/profile/part*; do
  mkdir -p "$part.d" && (cd "$out/html" && xargs -a "$part" cp -t "$part.d")
  python3 "$here/print_pdf.py" "$part.d" "$out/pdf" &
done
wait
