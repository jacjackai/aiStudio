#!/usr/bin/env bash
# novel-chapter-writer 技能安装：真源 ~/myProject/gpt-novel/skills/novel-chapter-writer/ → 安装位 ~/.agents/skills/novel-chapter-writer/ + ~/.qoder/skills/novel-chapter-writer/（同步拷贝）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="novel-chapter-writer"
for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills"; do
  DST="$DST_ROOT/$NAME"; mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  head -1 "$DST/SKILL.md" | grep -q '^---$' || { echo "  FAIL 缺 frontmatter → $DST"; exit 1; }
  diff -q "$SRC/SKILL.md" "$DST/SKILL.md" >/dev/null || { echo "  FAIL 漂移 → $DST"; exit 1; }
  echo "  ok  synced → $DST"
done
echo "novel-chapter-writer installed（/skills reload 或重启会话后生效）"
