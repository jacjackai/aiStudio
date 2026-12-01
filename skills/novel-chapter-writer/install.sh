#!/usr/bin/env bash
# novel-chapter-writer 技能安装：真源 ~/myProject/gpt-novel/skills/novel-chapter-writer/ → 安装位 ~/.agents/skills/novel-chapter-writer/ + ~/.qoder/skills/novel-chapter-writer/（同步拷贝）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="novel-chapter-writer"

# Fail closed before touching any installation location: resolve the
# transitive dependency closure of this skill (--repo-root 由真源位置推导：
# 技能在 skills/ 下，仓库根即其上一级；在真源里跑安装器时始终成立)。
REPO_ROOT="$(cd "$SRC/../.." && pwd)"
python3 -B "$SRC/scripts/check_dependencies.py" --repo-root "$REPO_ROOT" || {
  echo "  FAIL 依赖闭包预检失败（未触碰任何安装位）"; exit 1;
}

for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills"; do
  DST="$DST_ROOT/$NAME"; mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  rm -rf "$DST/scripts"
  if [[ -d "$SRC/scripts" ]]; then
    cp -R "$SRC/scripts" "$DST/scripts"
  fi
  head -1 "$DST/SKILL.md" | grep -q '^---$' || { echo "  FAIL 缺 frontmatter → $DST"; exit 1; }
  diff -q "$SRC/SKILL.md" "$DST/SKILL.md" >/dev/null || { echo "  FAIL 漂移 → $DST"; exit 1; }
  if [[ -d "$SRC/scripts" && -d "$DST/scripts" ]]; then
    diff -r "$SRC/scripts" "$DST/scripts" -x __pycache__ >/dev/null || { echo "  FAIL 漂移 → $DST/scripts"; exit 1; }
  fi
  echo "  ok  synced → $DST"
done
echo "novel-chapter-writer installed（/skills reload 或重启会话后生效）"
