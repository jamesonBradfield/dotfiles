#!/bin/sh
# Re-fetch the arXiv HTML corpus that check_report.py verifies 58-eos-recipes.md against.
# Run from anywhere: refetch.sh [target-dir]   (default: this script's directory)
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
TARGET=${1:-$HERE}
mkdir -p "$TARGET/fetch"
cd "$TARGET"
for u in $(cat "$HERE/ids.txt"); do
  if [ -s "fetch/html_$u.html" ]; then
    echo "have  $u"
  else
    code=$(curl -sL -m 60 -A "Mozilla/5.0 (X11; Linux x86_64) Chrome/120" \
      "https://arxiv.org/html/$u" -o "fetch/html_$u.html" -w '%{http_code}')
    echo "fetch $u HTTP=$code"
  fi
done
echo "corpus: $(ls fetch | wc -l) files in $TARGET/fetch"
echo "now run: python3 $HERE/check_report.py"
