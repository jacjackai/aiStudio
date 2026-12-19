#!/bin/bash
# 建两份互不相干的工作区副本（issue #11 项目层·本地席接线取证）：
#   <目标>/new  跑当前工作区代码（被测）
#   <目标>/base 跑改动前的代码（对照组）
# 两份里的 001 是同一时刻的同一份快照（去掉本机备份目录与运行证据），项目之外的文件取自当前仓库。
# 只在 <目标> 下写文件，不碰真实项目。用法：bash workspace-copy.sh <目标根目录> <改动前代码目录>
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../../../.." && pwd)"
DEST="${1:?目标根目录}"
BASE="${2:?改动前代码目录}"
[ -d "$BASE/src/lib" ] && [ -f "$BASE/server.ts" ] || { echo "改动前代码目录不完整：$BASE"; exit 2; }

fill() {
  local root="$1" code="$2"
  mkdir -p "$root/projects" "$root/.collab/tasks" "$root/system/development/design"
  for f in src server.ts index.html package.json tsconfig.json vite.config.ts public; do
    cp -R "$code/$f" "$root/"
  done
  cp -R "$REPO/projects/001_空心纪元" "$root/projects/"
  [ -f "$REPO/projects/README.md" ] && cp "$REPO/projects/README.md" "$root/projects/README.md"
  rm -rf "$root/projects/001_空心纪元/.history" "$root/projects/001_空心纪元/ledger/runs"
  cp -R "$REPO/system/review" "$root/system/review"
  cp -R "$REPO/system/skills" "$root/system/skills"
  cp -R "$REPO/system/contracts" "$root/system/contracts"
  cp "$REPO"/system/*.md "$root/system/"
  [ -d "$REPO/system/templates" ] && cp -R "$REPO/system/templates" "$root/system/templates"
  ln -s "$REPO/node_modules" "$root/node_modules"
}

rm -rf "$DEST"
mkdir -p "$DEST/new" "$DEST/base"
fill "$DEST/new" "$REPO"
fill "$DEST/base" "$BASE"
echo "副本已建好：$DEST/new（被测）  $DEST/base（对照）"
