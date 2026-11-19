#!/usr/bin/env bash
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
NAME="$(basename "$SRC")"
ROOT="$HOME/.agents/skills"
DST="$ROOT/$NAME"

mkdir -p "$ROOT" "$DST"
rm -rf "$DST/SKILL.md" "$DST/references" "$DST/templates"
cp "$SRC/SKILL.md" "$DST/SKILL.md"
for DIR in references templates; do
  if [[ -d "$SRC/$DIR" ]]; then
    cp -R "$SRC/$DIR" "$DST/$DIR"
  fi
done
diff -r "$SRC" "$DST" -x install.sh >/dev/null || {
  echo "FAIL: installed files drift from repository source: $DST" >&2
  exit 1
}
echo "ok synced -> $DST"
echo "$NAME installed. Reload skills or restart the session."
