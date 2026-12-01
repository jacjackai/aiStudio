#!/usr/bin/env bash
# novel-spine-architect 技能安装：真源 ~/myProject/gpt-novel/skills/novel-spine-architect/ → 安装位 ~/.agents/skills/novel-spine-architect/（同步拷贝；~/.qoder 安装位不存在，不新增）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="novel-spine-architect"
DST="$HOME/.agents/skills/$NAME"
REPO_ROOT="$(cd "$SRC/../.." && pwd)"

# Fail closed before touching the existing installation if sibling contracts are absent.
# --closure: also resolve the transitive dependency closure (cycle / out-of-bounds /
# duplicate checks) when the distribution resolver is present under the repo root;
# at an installed location it degrades to the per-file preflight (still fail-closed).
python3 "$SRC/scripts/check_dependencies.py" --repo-root "$REPO_ROOT" --closure

mkdir -p "$DST"
rm -rf "$DST/SKILL.md" "$DST/references" "$DST/scripts" "$DST/templates"
cp "$SRC/SKILL.md" "$DST/"
cp "$SRC/dependencies.json" "$DST/"
cp -R "$SRC/references" "$SRC/scripts" "$SRC/templates" "$DST/"
rm -rf "$DST/scripts/__pycache__"
for item in SKILL.md dependencies.json references scripts templates; do
  # Source-side Python bytecode caches are transient runtime artifacts, not installable source.
  diff -r -x __pycache__ "$SRC/$item" "$DST/$item" >/dev/null || { echo "  FAIL 漂移：$item → $DST"; exit 1; }
done
echo "  ok  synced → $DST"
echo "novel-spine-architect installed（真源进库后首次安装，/skills reload 或重启会话后生效）"
