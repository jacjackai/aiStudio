#!/usr/bin/env bash
# 防再发：docs/ 目录 2026-12-02 退役（LEAD 裁定 A，见 PR #81 comment 7350979079）。
#
# 两道范围（LEAD R2，comment 7351780283）：
#   1) 扫描目标＝泛化 `docs/`，不只盯两类已知子路径——任何新造的 docs/ 下路径都要被拦。
#   2) 放行＝行级登记表（文件 + 该行必须出现的字面片段）。按文件整体放行是 R2 明令禁止的形态：
#      那样同一文件以后新增活跃旧路径引用会被整文件吞掉。
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"

SELF='scripts/check_docs_path_retired.sh'
PATTERN='docs/'
LANDINGS=(
  "席位运维手册.md"
  "development/distribution/skill-migrations/used-skills-2026-11-29.md"
  "development/distribution/skill-migrations/used-skills-2026-11-29.manifest.json"
)

# 登记表：每条 = 文件|该行必须出现的字面片段|放行理由
# 命中行必须同时匹配「文件」与「片段」才放行。新增 docs/ 字样必须在此逐条登记理由，否则 rc!=0。
ALLOW=(
  # —— LEAD R2 确认的三条 provenance 记录 ——
  "席位运维手册.md|本手册 2026-11-28 由仓库根目录|手册迁移来历"
  "system/creative-emergence-evaluation-protocol.md|本附录 2026-12-02 由|协议附录来源"
  "skills/novel-chapter-collab/SKILL.md|重复归档件|历史归档说明（git show 恢复指令）"
  # —— 泛化扫描后一并登记的既有 docs/ 字样：均非对本仓已退役目录的引用 ——
  ".github/workflows/novel-skill-contracts.yml|Check docs/ retirement guard|本闸门的步骤名"
  "archive/releases/封版说明_SYS-1.0.md|不会产生失效路径引用|封版说明里的历史结论"
  "development/README.md|为 11-24 首版|design/ 沿革的历史表述"
  "development/README.md|系统设计层，源自|design/ 的来处（历史）"
  "development/README.md|origin/docs/system-foundation|Git 分支名，不是仓库内路径"
  "skills/dev-collab/scripts/collab_check.py|Verdict vocabulary|dev-collab 上游技能自己的协议文档路径，从未位于本仓 docs/"
  "skills/dev-collab/scripts/collab_check.py|Quoted/restated markers|同上"
  "skills/dev-collab/scripts/event_parser.py|Validates according to|同上"
  "skills/dev-collab/scripts/github_inbox_watch.py|UNIFIED_TASK_EVENT_CONTRACT.md v1|同上"
  "skills/dev-collab/scripts/github_inbox_watch.py|The block format|同上"
  "skills/dev-collab/scripts/github_inbox_watch.py|The expected schema|同上"
  "skills/dev-collab/scripts/mcode_inbox_watch.py|参见 docs/COORDINATION_PROTOCOL.md|同上"
  "skills/dev-collab/scripts/mcode_inbox_watch.py|machine-readable event block|同上"
  "skills/skill-edit-sync/SKILL.md|反而看不出哪个是源|描述他人 worktree 的目录形态，非本仓路径引用"
)

# 命中行形如 file:lineno:content（HEAD 扫描已剥掉 HEAD: 前缀）。
# 剥 content 用两次最短匹配：本仓路径内不含冒号。
is_allowed() {
  local hit="$1" f c e af rest aa
  f="${hit%%:*}"
  c="${hit#*:*:}"
  for e in "${ALLOW[@]}"; do
    af="${e%%|*}"
    rest="${e#*|}"
    aa="${rest%%|*}"
    # 固定串匹配，不让片段里的 * ? [ 被当成通配——否则登记一条含通配的路径就会静默放宽范围
    if [ "$f" = "$af" ] && grep -Fq -- "$aa" <<< "$c"; then
      return 0
    fi
  done
  return 1
}

# 从命中块里剔掉已登记行，结果写进全局 REJECTED
REJECTED=''
allowed_count=0
filter_hits() {
  local block="$1" line
  REJECTED=''
  allowed_count=0
  [ -z "$block" ] && return 0
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    if is_allowed "$line"; then
      allowed_count=$((allowed_count + 1))
    else
      REJECTED="${REJECTED}${line}"$'\n'
    fi
  done <<< "$block"
}

fail=0
[ -d docs ] && { echo "FAIL docs/ 目录复活"; fail=1; }

# --untracked：新引用常在 commit 前出现，只扫 tracked 会让本地预检漏掉。
# 排除自身：脚本里的 pattern 字面量与登记表不是引用。
# core.quotePath=false：非 ASCII 文件名要按原样输出，否则登记表匹配的是八进制转义串。
wt_raw=$(git -c core.quotePath=false grep -F -n --untracked -e "${PATTERN}" \
  -- . ":(exclude)${SELF}" || true)
filter_hits "$wt_raw"
if [ -n "$REJECTED" ]; then
  echo "FAIL 工作区存在未登记的 docs/ 引用（新路径或新行——须改写落点，或在 ALLOW 里逐条登记理由）："
  printf '%s' "$REJECTED"
  fail=1
fi
echo "工作区：命中 $(printf '%s\n' "$wt_raw" | grep -c . || true) 行，放行 ${allowed_count} 行（登记表 ${#ALLOW[@]} 条）"

# tip commit 也要扫：CI 检出的是 commit，不是工作区。
# 漏网过一次（3026103）——作者裁定录.md 的引用已改但没 commit，本地工作区 PASS、CI FAIL。
head_raw=$(git -c core.quotePath=false grep -F -n -e "${PATTERN}" \
  HEAD -- . ":(exclude)${SELF}" | sed 's/^HEAD://' || true)
filter_hits "$head_raw"
if [ -n "$REJECTED" ]; then
  echo "FAIL tip commit（HEAD）存在未登记的 docs/ 引用——改动未提交或未改写："
  printf '%s' "$REJECTED"
  fail=1
fi
echo "tip commit：命中 $(printf '%s\n' "$head_raw" | grep -c . || true) 行，放行 ${allowed_count} 行"

for p in "${LANDINGS[@]}"; do
  [ -f "$p" ] || { echo "FAIL 落点缺失：$p"; fail=1; }
done

[ "$fail" -eq 0 ] && echo "PASS docs/ 已退役、落点齐备、无未登记的 docs/ 引用"
exit "$fail"
