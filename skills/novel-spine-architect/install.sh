#!/usr/bin/env bash
# novel-spine-architect 技能安装：真源 ~/myProject/gpt-novel/skills/novel-spine-architect/ → 安装位 ~/.agents/skills/novel-spine-architect/（同步拷贝；~/.qoder 安装位不存在，不新增）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="novel-spine-architect"
DST="$HOME/.agents/skills/$NAME"
mkdir -p "$DST"
rm -rf "$DST/SKILL.md" "$DST/references" "$DST/scripts" "$DST/templates"
cp "$SRC/SKILL.md" "$DST/"
cp -R "$SRC/references" "$SRC/scripts" "$SRC/templates" "$DST/"
rm -rf "$DST/scripts/__pycache__"
diff -r "$SRC" "$DST" -x install.sh >/dev/null || { echo "  FAIL 漂移 → $DST"; exit 1; }
echo "  ok  synced → $DST"
echo "novel-spine-architect installed（真源进库后首次安装，/skills reload 或重启会话后生效）"
