#!/usr/bin/env bash
# Build the GnuCash corpus: book -> GnuCash report HTML -> PDF through GnuCash's print engine.
# Usage: build.sh OUT_DIR COUNT SEED [LOCALE] [make_book.py | garage.py]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$1 count=$2 seed=$3 locale=${4:-en_IN.utf8} book=${5:-make_book.py}
mkdir -p "$out/html" "$out/profile"
cp "$here/config-user.scm" "$out/profile/"
export GNC_CONFIG_HOME=$out/profile GNC_DATA_HOME=$out/profile GHOSTAPI_HTML_DIR=$out/html LC_ALL=$locale
python3 "$here/$book" "$out" "$count" "$seed"
gnucash-cli --logto "$out/profile/gnucash.log" --report run --name "Print every invoice" --output-file /dev/null "$out/clinic.gnucash"
"$here/print_all.sh" "$out"
