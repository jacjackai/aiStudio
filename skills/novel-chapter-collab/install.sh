#!/usr/bin/env bash
# novel-chapter-collab 技能安装：真源 ~/myProject/gpt-novel/skills/novel-chapter-collab/ → 安装位 ~/.agents/skills/novel-chapter-collab/ + ~/.qoder/skills/novel-chapter-collab/（同步拷贝）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="novel-chapter-collab"
for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills"; do
  DST="$DST_ROOT/$NAME"; mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  rm -rf "$DST/scripts"
  cp -R "$SRC/scripts" "$DST/"
  rm -rf "$DST/scripts/__pycache__"
  rm -rf "$DST/templates"
  cp -R "$SRC/templates" "$DST/"
  chmod +x "$DST"/scripts/*.sh "$DST"/scripts/*.py 2>/dev/null || true
  head -1 "$DST/SKILL.md" | grep -q '^---$' || { echo "  FAIL 缺 frontmatter → $DST"; exit 1; }
  diff -q "$SRC/SKILL.md" "$DST/SKILL.md" >/dev/null || { echo "  FAIL 漂移 → $DST"; exit 1; }
  diff -r "$SRC/templates" "$DST/templates" >/dev/null || { echo "  FAIL templates 漂移 → $DST"; exit 1; }
  echo "  ok  synced → $DST"
done
echo "novel-chapter-collab installed（/skills reload 或重启会话后生效）"
