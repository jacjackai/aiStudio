#!/usr/bin/env bash
# 防再发：docs/ 目录 2026-12-02 退役（LEAD 裁定 A，见 PR #81 comment 7350979079）。
# 任何指向已删 docs/ 路径的新引用都会让本脚本 rc!=0。provenance 叙述行入白名单。
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"

SELF='scripts/check_docs_path_retired.sh'
ALLOW='skills/novel-chapter-collab/SKILL.md|system/creative-emergence-evaluation-protocol.md|席位运维手册.md'
LANDINGS=(
  "席位运维手册.md"
  "development/distribution/skill-migrations/used-skills-2026-11-29.md"
  "development/distribution/skill-migrations/used-skills-2026-11-29.manifest.json"
)

fail=0
[ -d docs ] && { echo "FAIL docs/ 目录复活"; fail=1; }

# --untracked：新引用常在 commit 前出现，只扫 tracked 会让本地预检漏掉。
# 排除自身：脚本里的 pattern 字面量不是引用。
# core.quotePath=false：非 ASCII 文件名要按原样输出，否则白名单匹配的是八进制转义串。
P1='docs/seat-ops-handbook'
P2='docs/skill-migrations'
wt_hits=$(git -c core.quotePath=false grep -n --untracked -e "$P1" -e "$P2" \
  -- . ":(exclude)${SELF}" | grep -Ev "^(${ALLOW}):" || true)
if [ -n "$wt_hits" ]; then
  echo "FAIL 工作区仍有指向已退役 docs/ 路径的引用："
  echo "$wt_hits"
  fail=1
fi

# tip commit 也要扫：CI 检出的是 commit，不是工作区。
# 漏网过一次（3026103）——作者裁定录.md 的引用已改但没 commit，本地工作区 PASS、CI FAIL。
head_hits=$(git -c core.quotePath=false grep -n -e "$P1" -e "$P2" \
  HEAD -- . ":(exclude)${SELF}" | sed 's/^HEAD://' | grep -Ev "^(${ALLOW}):" || true)
if [ -n "$head_hits" ]; then
  echo "FAIL tip commit（HEAD）仍有指向已退役 docs/ 路径的引用——改动未提交："
  echo "$head_hits"
  fail=1
fi

for p in "${LANDINGS[@]}"; do
  [ -f "$p" ] || { echo "FAIL 落点缺失：$p"; fail=1; }
done

[ "$fail" -eq 0 ] && echo "PASS docs/ 已退役、落点齐备、无残留引用"
exit "$fail"
