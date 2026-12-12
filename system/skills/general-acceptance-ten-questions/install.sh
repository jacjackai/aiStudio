#!/usr/bin/env bash
# general-acceptance-ten-questions 技能安装：真源 system/skills/general-acceptance-ten-questions/ → packages.json 声明的各落点（同步拷贝，写完逐件复验）。
#
# 本文件只是兼容薄壳，一件安装语义都不带：载荷集合（正向 PAYLOAD 白名单）、权限、
# 清旧件范围、保留件、落点与「根不存在怎么办」全部登记在
# system/distribution/packages.json，由 system/distribution/skillctl.py 解析并执行。
# 依据＝issue #85 评论 7372357527 的 G1／G4／G5 裁定；改下发内容改规格，别改这里。
#
# 用法：bash install.sh [skillctl sync 的额外参数]
#   --home DIR      换一座 HOME 预演（假 HOME 验收用）
#   --landing ID    只同步某个落点（id 见 packages.json 的 landings）
#   --dry-run       只打印本轮计划，一个字节都不写
set -euo pipefail
NAME="general-acceptance-ten-questions"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# 目录名必须等于包名：规格按包名登记，从别处调用这份薄壳就会装错包。
[ "$(basename "$SRC")" = "$NAME" ] || {
  echo "FAIL 薄壳所在目录名与包名不一致 → ${SRC}（应为 ${NAME}）" >&2; exit 1; }
# 显式解析并校验仓库根（issue #87 阶段 4）：真源现在是 system/skills/<name>，上三级＝仓库根。
# 只看相对层级不够——安装位副本的层级也很像；三件项目标记缺一即拒绝（与 skillctl.REPO_MARKERS 同一组）。
REPO_ROOT="$(cd "$SRC/../../.." 2>/dev/null && pwd -P)" || {
  echo "FAIL 仓库根不可解析 → ${SRC}/../../.." >&2; exit 1; }
missing=""
for m in AGENTS.md system/distribution/clients.json system/distribution/packages.json; do
  [ -e "$REPO_ROOT/$m" ] || missing="$missing $m"
done
[ -z "$missing" ] || {
  echo "FAIL 仓库根校验失败 → ${REPO_ROOT}（缺项目标记${missing}）" >&2
  echo "     薄壳只在 gpt-novel 仓库内的真源目录里运行；未触碰任何安装位" >&2; exit 1; }
echo "[root] ${REPO_ROOT}（来源 \$SRC/../../..，项目标记齐全）"
CTL="$REPO_ROOT/system/distribution/skillctl.py"
[ -f "$CTL" ] || {
  echo "FAIL 统一安装引擎不可用 → ${CTL}（薄壳只在 gpt-novel 仓库内的真源目录里运行）" >&2
  echo "     未触碰任何安装位" >&2; exit 1; }
exec python3.13 "$CTL" sync --skill "$NAME" "$@"
