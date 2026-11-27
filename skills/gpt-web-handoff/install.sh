#!/usr/bin/env bash
# gpt-web-handoff 技能安装：真源 skills/gpt-web-handoff/ → 各客户端安装位（同步拷贝）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="gpt-web-handoff"
TARGETS=(
  "$HOME/.agents/skills"
  "$HOME/.qoder/skills"
  "$HOME/Library/Application Support/office-raccoon/agent/skills"
)
for DST_ROOT in "${TARGETS[@]}"; do
  [ -d "$DST_ROOT" ] || { echo "  skip (absent) → $DST_ROOT"; continue; }
  DST="$DST_ROOT/$NAME"; mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  rm -rf "$DST/scripts"
  cp -R "$SRC/scripts" "$DST/"
  rm -rf "$DST/scripts/__pycache__"
  chmod +x "$DST"/scripts/*.sh 2>/dev/null || true
  head -1 "$DST/SKILL.md" | grep -q '^---$' || { echo "  FAIL 缺 frontmatter → $DST"; exit 1; }
  diff -q "$SRC/SKILL.md" "$DST/SKILL.md" >/dev/null \
    && echo "  ok  synced → $DST" \
    || { echo "  FAIL 漂移 → $DST"; exit 1; }
done
echo "gpt-web-handoff installed（重启会话或 /skills reload 后生效）"
