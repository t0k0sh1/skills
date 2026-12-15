#!/usr/bin/env bash
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

found=0
while IFS= read -r -d '' file; do
  if perl -CSD -ne 'if (/[\p{Hiragana}\p{Katakana}\p{Han}]/) { print "$ARGV:$.: $_"; $f = 1 } END { exit($f ? 1 : 0) }' "$file"; then
    :
  else
    found=1
  fi
done < <(git ls-files -z)

if [ "$found" -ne 0 ]; then
  echo "Non-English (Japanese) text found. Every file in this repository must be written in English." >&2
  exit 1
fi
