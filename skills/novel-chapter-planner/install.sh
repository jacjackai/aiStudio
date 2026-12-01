#!/usr/bin/env bash
# novel-chapter-planner 技能安装：真源 ~/myProject/gpt-novel/skills/novel-chapter-planner/ → 安装位 ~/.agents/skills/novel-chapter-planner/（同步拷贝；未声明 ~/.qoder 安装位，不新增）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
NAME="$(basename "$SRC")"
ROOT="$HOME/.agents/skills"
DST="$ROOT/$NAME"

# Fail closed before touching the installation location: resolve the skill's
# transitive dependency closure (--repo-root 由真源位置推导：技能在 skills/ 下，
# 仓库根即其上一级；在真源里跑安装器时始终成立)。预检在真源侧 import
# dep_closure 可能产生 __pycache__，故漂移比对与安装后清理均排除字节码缓存。
REPO_ROOT="$(cd "$SRC/../.." && pwd)"
python3 -B "$SRC/scripts/check_dependencies.py" --repo-root "$REPO_ROOT" || {
  echo "  FAIL 依赖闭包预检失败（未触碰任何安装位）"; exit 1;
}

mkdir -p "$ROOT" "$DST"
rm -rf "$DST/SKILL.md" "$DST/references" "$DST/templates" "$DST/scripts"
cp "$SRC/SKILL.md" "$DST/SKILL.md"
for DIR in references templates scripts; do
  if [[ -d "$SRC/$DIR" ]]; then
    cp -R "$SRC/$DIR" "$DST/$DIR"
  fi
done
diff -r "$SRC" "$DST" -x install.sh -x __pycache__ >/dev/null || {
  echo "FAIL: installed files drift from repository source: $DST" >&2
  exit 1
}
echo "ok synced -> $DST"
echo "$NAME installed. Reload skills or restart the session."
