#!/bin/bash
# 建两份互不相干的工作区副本（issue #11 项目层·本地席接线取证）：
#   <目标>/new  跑当前工作区代码（被测）
#   <目标>/base 跑改动前的代码（对照组）
# 两份里的 001 是同一时刻的同一份快照（去掉本机备份目录与运行证据），项目之外的文件取自当前仓库。
# 001 快照取自 PL_PROJECT_SRC（默认本仓库的 001）：被测代码检出得很干净时，项目数据可以另指主工作区当前的那份。
# 只在 <目标> 下写文件，不碰真实项目。用法：bash workspace-copy.sh <目标根目录> <改动前代码目录>
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../../../.." && pwd)"
DEST="${1:?目标根目录}"
BASE="${2:?改动前代码目录}"
PROJECT_SRC="${PL_PROJECT_SRC:-$REPO/projects/001_空心纪元}"
[ -d "$BASE/src/lib" ] && [ -f "$BASE/server.ts" ] || { echo "改动前代码目录不完整：$BASE"; exit 2; }
[ -d "$PROJECT_SRC/manuscript" ] || { echo "001 源目录不完整：$PROJECT_SRC"; exit 2; }

fill() {
  local root="$1" code="$2"
  mkdir -p "$root/projects" "$root/.collab/tasks" "$root/system/development/design"
  for f in src server.ts index.html package.json tsconfig.json vite.config.ts public; do
    cp -R "$code/$f" "$root/"
  done
  cp -R "$PROJECT_SRC" "$root/projects/"
  [ -f "$REPO/projects/README.md" ] && cp "$REPO/projects/README.md" "$root/projects/README.md"
  rm -rf "$root/projects/001_空心纪元/.history" "$root/projects/001_空心纪元/ledger/runs"
  cp -R "$REPO/system/review" "$root/system/review"
  cp -R "$REPO/system/skills" "$root/system/skills"
  cp -R "$REPO/system/contracts" "$root/system/contracts"
  cp "$REPO"/system/*.md "$root/system/"
  [ -d "$REPO/system/templates" ] && cp -R "$REPO/system/templates" "$root/system/templates"
  # 依赖目录链到真实路径：被测仓库的 node_modules 自己也是软链接时（比如另开的临时检出），链到那个链接上，
  # 临时检出一删，副本就找不到依赖了
  ln -s "$(cd "$REPO/node_modules" && pwd -P)" "$root/node_modules"
}

rm -rf "$DEST"
mkdir -p "$DEST/new" "$DEST/base"
fill "$DEST/new" "$REPO"
fill "$DEST/base" "$BASE"
echo "副本已建好：$DEST/new（被测）  $DEST/base（对照）"
