#!/usr/bin/env bash
# novel-dialogue 技能安装：真源 ~/myProject/gpt-novel/skills/novel-dialogue/ → ~/.agents/skills/ + ~/.qoder/skills/
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="novel-dialogue"
for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills"; do
  DST="$DST_ROOT/$NAME"; mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  rm -rf "$DST/templates" "$DST/scripts"
  cp -R "$SRC/templates" "$DST/"
  cp -R "$SRC/scripts" "$DST/"
  rm -rf "$DST/scripts/__pycache__"
  chmod +x "$DST"/scripts/*.sh "$DST"/scripts/*.py 2>/dev/null || true
  head -1 "$DST/SKILL.md" | grep -q '^---$' || { echo "  FAIL 缺 frontmatter → $DST"; exit 1; }
  diff -q "$SRC/SKILL.md" "$DST/SKILL.md" >/dev/null && echo "  ok  synced → $DST" || { echo "  FAIL 漂移 → $DST"; exit 1; }
done
echo "novel-dialogue installed（/skills reload 或重启会话后生效）"
