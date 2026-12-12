#!/usr/bin/env bash
# 退役路径防再发闸门（通用版）。
#
# 沿革：
#   docs/        2026-12-02 退役（LEAD 裁定 A，PR #81 comment 7350979079）
#   teg4-work/   2026-12-02 退役（LEAD 裁定 Q4，issue #83 comment 7353027479）——
#                取证证据迁 development/engineering/evidence/2026-11-18_pipeline-contract/
#                （2026-12-03 issue #87 阶段 2 起，整棵 development/ 位于 system/ 下）
#   reviews/（根层）
#                2026-12-03 退役（作者裁定「评审＝模块，代码与产出分家」，issue #84）——
#                产出迁 projects/<书>/reviews/ 与 development/engineering/evidence/，
#                快照迁 archive/reviews/。只走 RETIRED_ROOTS 断言，不进 RETIRED 字符串扫描。
#
# 两道范围（沿用 docs 轮 LEAD R2 口径）：
#   1) 扫描目标＝退役路径泛称，不只盯已知子路径——任何新造的子路径都要被拦。
#   2) 放行＝行级登记表（文件 + 该行必须出现的字面片段）。整文件放行是 R2 明令禁止的形态：
#      那样同一文件以后新增活跃旧路径引用会被整文件吞掉。
#   3) 迁移件逐字节冻结：登记表放行的历史原文，其 SHA 必须仍等于 MANIFEST 里那行，
#      否则"放行历史 provenance"会变成"放行对该历史的任意改写"。
#   4) 应保留件缺失检测（LEAD 复核 7353489720 唯一阻断）：只校验"存在的件 SHA 对不对"
#      防得了改写、防不了删除——删掉一件迁移证据仍会 PASS。故以 RETAINED.txt 为必需路径
#      集合，逐件要求工作区与 tip commit 两侧都在、且 SHA 与 MANIFEST 一致，另硬断言件数
#      与「通过核验的件数」。
#   5) 必需集合本身不可替换（LEAD 复核 7354011904）：清单是数据文件，重复一行或换一条路径
#      都能保持 31 行、让一件裁定保留的证据消失而闸门仍 PASS。故锁定清单内容指纹
#      EXPECTED_RETAINED_SHA256，并检测重复路径；放宽集合必须改这个脚本常量，改动进 diff。
#   6) 字节基准自身也要钉住（LEAD 复核 7365269396）：MANIFEST 提供必需件的期望 SHA，
#      只查它在不在＝可成对篡改（改一行 SHA ＋ 把证据换成对应新内容），两侧仍互相命中。
#      故钉 EXPECTED_MANIFEST_SHA256，工作区与 tip 两侧都校验。
set -uo pipefail
# 仓库根＝git 解析 + 项目标记双重校验（#85 阶段 3a 裁定 8）。git 只证明「这里在某个 git 仓库里」：
# 换到别的仓库跑本闸门，退役目录天然不存在、应保留件天然找不到，逐条命中会得到一个假 PASS/假 FAIL，
# 而不是「这道闸没在本仓库跑」的事实。标记不齐就停手，别把落点问题伪装成路径判定结果。
REPO_MARKERS=("AGENTS.md" "system/distribution/clients.json")
GIT_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$GIT_ROOT" ]; then
  echo "FATAL: 仓库根解析失败——当前目录不在任何 git 仓库里，退役路径无从判定" >&2
  exit 1
fi
miss=""
for m in "${REPO_MARKERS[@]}"; do [ -e "$GIT_ROOT/$m" ] || miss="$miss $m"; done
if [ -n "$miss" ]; then
  echo "FATAL: 仓库根校验失败：$GIT_ROOT 缺项目标记${miss}——这里不是 gpt-novel，闸门拒绝在此判定" >&2
  exit 1
fi
echo "[root] $GIT_ROOT" >&2
cd "$GIT_ROOT"

SELF='system/scripts/check_retired_paths.sh'
RETIRED=('docs/' 'teg4-work/')
# 根层退役目录：只断言「仓库根那一层」不再长出该目录，不做全仓字符串扫描——
#   reviews/  2026-12-03 退役（作者裁定「评审＝模块，代码与产出分家」，issue #84）
#   development/  2026-12-03 迁入 system/（issue #87 阶段 2）
#   skills/  2026-12-03 迁入 system/skills/（issue #87 阶段 4）
#   scripts/  2026-12-03 迁入 system/（作者裁定「skill、代码、规范、准则、文档都收进 system/」，issue #87 阶段 1）
# 走 RETIRED_ROOTS 而不是 RETIRED：`scripts/` 与 `reviews/` 同样是合法现行路径的组成部分
# （system/skills/*/scripts/、projects/<书>/reviews/），字符串扫描会造出上百条假命中。
RETIRED_ROOTS=('reviews' 'scripts' 'development' 'skills')
LANDINGS=(
  "system/seat-operations-manual.md"
  "system/development/distribution/skill-migrations/used-skills-2026-11-29.md"
  "system/development/distribution/skill-migrations/used-skills-2026-11-29.manifest.json"
  "system/development/engineering/evidence/README.md"
  "system/development/engineering/evidence/2026-11-18_pipeline-contract/README.md"
  "system/development/engineering/evidence/2026-11-18_pipeline-contract/MANIFEST.sha256.txt"
  "system/development/engineering/evidence/2026-11-18_pipeline-contract/RETAINED.txt"
  "system/development/engineering/evidence/2026-11-13_mechanism-drill/README.md"
  "system/development/engineering/evidence/2026-11-12_mechanism-round/README.md"
)
EVIDENCE_DIR='system/development/engineering/evidence/2026-11-18_pipeline-contract'
MANIFEST="${EVIDENCE_DIR}/MANIFEST.sha256.txt"
# 应保留件＝必需路径集合（31 件，见 issue #83 comment 7353489720 Q2/保留组清单）
REQUIRED="${EVIDENCE_DIR}/RETAINED.txt"
EXPECTED_RETAINED=31
# 集合指纹：清单内容（含注释头）的 sha256。清单是可被就地替换的数据文件，只数行数＝
# 重复一行或换一条路径都能保持 31 行而让一件裁定保留的证据消失（LEAD 7354011904）。
# 改清单必须同步改这个常量——它落在脚本里，任何放宽都会出现在 diff 上。
EXPECTED_RETAINED_SHA256='9139dac8373a6eb6e0823017e4abb972613b47cd9b1b0bf12d41cfd0a37a54b5'
# 字节基准自身的指纹（LEAD 复审 r3，comment 7365269396）：MANIFEST 是必需件 SHA 的比对基准，
# 只查它"在不在"＝成对篡改可通过（改一行 MANIFEST 的 SHA ＋ 把证据件换成对应新内容并提交，
# 两侧仍互相命中）。基准必须比被它校验的数据更硬，故同样钉内容指纹。
EXPECTED_MANIFEST_SHA256='5f72a73b8fc19d1d247d67ff92154769101ef3b1cdee9b7de7e1e3ca5cf8626f'
# 远端可达性：删除工作树副本前推送的三个锚点
ANCHOR_TAGS=(
  "archive/docs-retire-pre-a2a76e7"
  "archive/teg4-work-pre-6cf53d0"
  "archive/teg4-work-fixture-g-pre-untrack"
  "archive/fix-T-EXEC-051-02-skill-runtime"
)

# 登记表：每条 = 退役路径|文件|该行必须出现的字面片段|放行理由
# 命中行必须同时匹配「退役路径＋文件＋片段」才放行。新增旧路径字样一律 rc!=0。
ALLOW=(
  "docs/|system/seat-operations-manual.md|本手册 2026-11-28 由仓库根目录|手册迁移来历"
  "docs/|system/creative-emergence-evaluation-protocol.md|本附录 2026-12-02 由|协议附录来源"
  "docs/|system/skills/novel-chapter-collab/SKILL.md|重复归档件|历史归档说明（git show 恢复指令）"
  "docs/|skills/novel-chapter-collab/SKILL.md|重复归档件|同上（迁移提交前的 HEAD 路径）"
  "skills/|system/skills/novel-chapter-collab/SKILL.md|git show 783a201:skills/|历史恢复指令（回溯冻结提交里的旧路径，不是现行落点）"
  # 迁移提交之前的 HEAD 上，这份文件还在旧路径；阶段 4 提交后该条目自然失效，可删
  "skills/|skills/novel-chapter-collab/SKILL.md|git show 783a201:skills/|同上（迁移提交前的 HEAD 路径）"
  # 以下四条是取证报告原文——LEAD 令「逐字节迁移」，故旧路径写法必须留在报告里，不得改写
  "teg4-work/|${EVIDENCE_DIR}/trace-r9-gchain/ring1-writer.md|path=teg4-work/projects/FIXTURE-G/manuscript|取证报告原文（当时的对象路径）"
  "teg4-work/|${EVIDENCE_DIR}/trace-r9-gchain/REPORT_G-CHAIN.md|所有 fixture 在|取证报告原文（fixture 落点说明）"
  "teg4-work/|${EVIDENCE_DIR}/trace-r9-gchain/REPORT_G-CHAIN.md|把 fixture 复制到工作区内|取证报告原文（处置记录）"
  "teg4-work/|${EVIDENCE_DIR}/trace-r9-gchain/REPORT_G-CHAIN.md|FIXTURE-G/manuscript/第01章.md|取证报告原文（fixture 正文路径表）"
  # 2026-12-05 取证包入库（T-20261205-03-evidence-ingest，作者批准）：分析稿引 git 历史坐标，原文不改写
  "docs/|system/development/engineering/evidence/2026-12-05_writer-instruction-forensics/对话校准样例库_融合方案_待批.md|docs/skill-migrations/novel-chapter-collab-pre-split-783a201.md|取证分析稿里的分拆前迁移副本坐标（该副本 2026-12-02 已删），不是现行落点"
)

is_allowed() {
  local retired="$1" hit="$2" f c e ar af rest aa
  f="${hit%%:*}"
  c="${hit#*:*:}"
  for e in "${ALLOW[@]}"; do
    ar="${e%%|*}"
    rest="${e#*|}"
    af="${rest%%|*}"
    rest="${rest#*|}"
    aa="${rest%%|*}"
    [ "$retired" = "$ar" ] || continue
    # 固定串匹配，不让片段里的 * ? [ 被当成通配——否则登记一条含通配的路径就会静默放宽范围
    if [ "$f" = "$af" ] && grep -Fq -- "$aa" <<< "$c"; then
      return 0
    fi
  done
  return 1
}

REJECTED=''
allowed_count=0
filter_hits() {
  local retired="$1" block="$2" line
  REJECTED=''
  allowed_count=0
  [ -z "$block" ] && return 0
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    if is_allowed "$retired" "$line"; then
      allowed_count=$((allowed_count + 1))
    else
      REJECTED="${REJECTED}${line}"$'\n'
    fi
  done <<< "$block"
}

fail=0
for r in "${RETIRED[@]}"; do
  [ -d "${r%/}" ] && { echo "FAIL 退役目录复活：${r%/}/"; fail=1; }
done

# 根层退役目录：目录存在、或索引里仍有该前缀的件，都算复活。
for r in "${RETIRED_ROOTS[@]}"; do
  [ -d "$r" ] && { echo "FAIL 根层退役目录复活：$r/"; fail=1; }
  n=$(git -c core.quotePath=false ls-files -- "${r}/" | grep -c .)
  [ "$n" -ne 0 ] && { echo "FAIL 根层退役目录仍有 ${n} 件在册：$r/"; fail=1; }
done

# 逐退役路径各扫一道，命中数分别报——两类 provenance 不能混成一个数字。
wt_total=0; wt_pass=0; head_total=0; head_pass=0
for r in "${RETIRED[@]}"; do
  # --untracked：新引用常在 commit 前出现，只扫 tracked 会让本地预检漏掉。
  # core.quotePath=false：非 ASCII 文件名要按原样输出，否则登记表匹配的是八进制转义串。
  wt_raw=$(git -c core.quotePath=false grep -F -n --untracked -e "${r}" \
    -- . ":(exclude)${SELF}" || true)
  filter_hits "$r" "$wt_raw"
  n=$(printf '%s\n' "$wt_raw" | grep -c . || true)
  wt_total=$((wt_total + n)); wt_pass=$((wt_pass + allowed_count))
  if [ -n "$REJECTED" ]; then
    echo "FAIL 工作区存在未登记的 ${r} 引用（新路径或新行——须改写落点，或在 ALLOW 里逐条登记理由）："
    printf '%s' "$REJECTED"
    fail=1
  fi
  echo "工作区 ${r}：命中 ${n} 行，放行 ${allowed_count} 行"

  # tip commit 也要扫：CI 检出的是 commit，不是工作区（docs 轮漏网过一次 3026103）。
  head_raw=$(git -c core.quotePath=false grep -F -n -e "${r}" \
    HEAD -- . ":(exclude)${SELF}" | sed 's/^HEAD://' || true)
  filter_hits "$r" "$head_raw"
  n=$(printf '%s\n' "$head_raw" | grep -c . || true)
  head_total=$((head_total + n)); head_pass=$((head_pass + allowed_count))
  if [ -n "$REJECTED" ]; then
    echo "FAIL tip commit（HEAD）存在未登记的 ${r} 引用——改动未提交或未改写："
    printf '%s' "$REJECTED"
    fail=1
  fi
  echo "tip commit ${r}：命中 ${n} 行，放行 ${allowed_count} 行"
done
echo "合计：工作区命中 ${wt_total}／放行 ${wt_pass}，tip 命中 ${head_total}／放行 ${head_pass}（登记表 ${#ALLOW[@]} 条）"

for p in "${LANDINGS[@]}"; do
  [ -f "$p" ] || { echo "FAIL 落点缺失：$p"; fail=1; }
done

# 应保留件：逐件要求「在工作区存在 + 在 tip commit 存在 + 两侧 SHA 都等于 MANIFEST 记录」。
# 旧写法遍历 MANIFEST、文件不存在就跳过——那只能防改写，删掉一件证据件照样 PASS（LEAD 阻断点）。
# EXPECTED_RETAINED 硬断言防「删清单行 + 删文件」一起过；反向扫未登记件防「改名/塞件」绕过清单。
manifest_sha() {  # $1=相对证据包根的路径 → 输出 MANIFEST 里该行的 sha256；无该行则返回 1
  local a b p
  while read -r a b p; do
    case "$a" in ''|'#'*) continue ;; esac
    [ "$p" = "$1" ] && { printf '%s' "$a"; return 0; }
  done < "$MANIFEST"
  return 1
}

if [ -f "$MANIFEST" ] && [ -f "$REQUIRED" ]; then
  frozen=0; drift=0; miss_wt=0; miss_head=0; required_n=0

  # 基准指纹：MANIFEST 在工作区与 tip 两侧都必须等于 EXPECTED_MANIFEST_SHA256
  man_wt=$(shasum -a 256 "$MANIFEST" | cut -d' ' -f1)
  [ "$man_wt" = "$EXPECTED_MANIFEST_SHA256" ] \
    || { echo "FAIL 字节基准 MANIFEST 被替换（工作区）：期望 ${EXPECTED_MANIFEST_SHA256:0:12}… 实得 ${man_wt:0:12}…"; drift=1; }
  if git cat-file -e "HEAD:${MANIFEST}" 2>/dev/null; then
    man_head=$(git show "HEAD:${MANIFEST}" | shasum -a 256 | cut -d' ' -f1)
    [ "$man_head" = "$EXPECTED_MANIFEST_SHA256" ] \
      || { echo "FAIL 字节基准 MANIFEST 被替换（tip commit）：期望 ${EXPECTED_MANIFEST_SHA256:0:12}… 实得 ${man_head:0:12}…"; drift=1; }
  else
    echo "FAIL 字节基准 MANIFEST 不在 tip commit：$MANIFEST"; miss_head=1
  fi

  # 集合指纹：清单在工作区与 tip 两侧都必须等于 EXPECTED_RETAINED_SHA256
  want_list=$(shasum -a 256 "$REQUIRED" | cut -d' ' -f1)
  [ "$want_list" = "$EXPECTED_RETAINED_SHA256" ] \
    || { echo "FAIL 应保留清单内容被替换（工作区）：期望 ${EXPECTED_RETAINED_SHA256:0:12}… 实得 ${want_list:0:12}…"; drift=1; }
  if git cat-file -e "HEAD:${REQUIRED}" 2>/dev/null; then
    head_list=$(git show "HEAD:${REQUIRED}" | shasum -a 256 | cut -d' ' -f1)
    [ "$head_list" = "$EXPECTED_RETAINED_SHA256" ] \
      || { echo "FAIL 应保留清单内容被替换（tip commit）：期望 ${EXPECTED_RETAINED_SHA256:0:12}… 实得 ${head_list:0:12}…"; drift=1; }
  else
    echo "FAIL 应保留清单不在 tip commit：$REQUIRED"; miss_head=1
  fi

  # 唯一性：重复行会让一件证据消失而计数照旧
  dup=$(grep -v '^#' "$REQUIRED" | grep -v '^[[:space:]]*$' | LC_ALL=C sort | uniq -d)
  [ -n "$dup" ] && { echo "FAIL 应保留清单存在重复路径（重复项即漏项）：$(printf '%s' "$dup" | tr '\n' ' ')"; drift=1; }

  while IFS= read -r rel; do
    case "$rel" in ''|'#'*) continue ;; esac
    required_n=$((required_n + 1))
    want=$(manifest_sha "$rel") || {
      echo "FAIL 应保留件在 MANIFEST 中无 SHA 记录，无法核对：$rel"; drift=1; continue; }
    if [ ! -f "${EVIDENCE_DIR}/${rel}" ]; then
      echo "FAIL 应保留件在工作区缺失（证据件不得删除）：$rel"; miss_wt=1; continue
    fi
    have=$(shasum -a 256 "${EVIDENCE_DIR}/${rel}" | cut -d' ' -f1)
    if [ "$have" != "$want" ]; then
      echo "FAIL 迁移件被改写（工作区，历史证据不得改）：$rel 期望 ${want:0:12}… 实得 ${have:0:12}…"; drift=1
    fi
    if ! git cat-file -e "HEAD:${EVIDENCE_DIR}/${rel}" 2>/dev/null; then
      echo "FAIL 应保留件不在 tip commit（未提交或已提交删除）：$rel"; miss_head=1; continue
    fi
    have_head=$(git show "HEAD:${EVIDENCE_DIR}/${rel}" | shasum -a 256 | cut -d' ' -f1)
    if [ "$have_head" != "$want" ]; then
      echo "FAIL 迁移件被改写（tip commit）：$rel 期望 ${want:0:12}… 实得 ${have_head:0:12}…"; drift=1
    fi
    [ "$have" = "$want" ] && [ "$have_head" = "$want" ] && frozen=$((frozen + 1))
  done < "$REQUIRED"

  [ "$required_n" -eq "$EXPECTED_RETAINED" ] \
    || { echo "FAIL 应保留清单条数 ${required_n} ≠ ${EXPECTED_RETAINED}（删清单行即放宽闸门）"; drift=1; }
  # 断言「31 条不同路径全部两侧通过」——只数行数或只看存在，都不等于核验通过
  [ "$frozen" -eq "$EXPECTED_RETAINED" ] \
    || { echo "FAIL 通过两侧 SHA 核验的应保留件 ${frozen} ≠ ${EXPECTED_RETAINED}"; drift=1; }
  if [ "$drift" -eq 1 ] || [ "$miss_wt" -eq 1 ] || [ "$miss_head" -eq 1 ]; then
    fail=1
  fi

  # 反向核对：包内除三份元数据外，任何未登记件（新增或改名）都算越界
  extra=0
  while IFS= read -r f; do
    rel="${f#"${EVIDENCE_DIR}/"}"
    case "$rel" in MANIFEST.sha256.txt|README.md|RETAINED.txt) continue ;; esac
    grep -Fxq -- "$rel" "$REQUIRED" || { echo "FAIL 证据包存在未登记的件（新增或改名）：$rel"; extra=1; }
  done < <(find "$EVIDENCE_DIR" -type f | LC_ALL=C sort)
  [ "$extra" -eq 1 ] && fail=1

  echo "逐字节冻结：应保留 ${EXPECTED_RETAINED} 件，清单 ${required_n} 条，工作区与 tip 两侧 SHA 一致 ${frozen} 件"
else
  echo "FAIL 缺 MANIFEST 或 RETAINED 清单，无法核对迁移件字节冻结与缺失"; fail=1
fi

# 删除的可复核性靠 tag，不靠分支记忆：锚点 tag 必须在远端可见。
# 「查不到」和「问不成」是两件事：上一版 `... 2>/dev/null | grep -q .` 把网络／鉴权失败
# 也报成「tag 不在远端」（2026-12-03 本机外网抖动时误报两条，逐条复测四个全部 rc=0），
# 且无论循环结果如何都无条件打印「N 个均在远端」——同一份输出自相矛盾。现按 rc 分档，
# 末行只报实测计数。
tag_ok=0; tag_missing=''; tag_unknown=''
for t in "${ANCHOR_TAGS[@]}"; do
  out=$(git ls-remote --tags origin "refs/tags/${t}" 2>/dev/null); rc=$?
  if [ "$rc" -ne 0 ]; then
    tag_unknown="${tag_unknown}${t}"$'\n'
  elif [ -z "$out" ]; then
    tag_missing="${tag_missing}${t}"$'\n'
  else
    tag_ok=$((tag_ok + 1))
  fi
done
n_missing=$(printf '%s' "$tag_missing" | grep -c . || true)
n_unknown=$(printf '%s' "$tag_unknown" | grep -c . || true)
[ "$n_missing" -ne 0 ] && { echo "FAIL 锚点 tag 确实不在远端（${n_missing} 个）："; printf '%s' "$tag_missing"; fail=1; }
[ "$n_unknown" -ne 0 ] && { echo "FAIL 远端问不成（网络／鉴权，${n_unknown} 个未判定，按失败处理）："; printf '%s' "$tag_unknown"; fail=1; }
echo "锚点 tag：应 ${#ANCHOR_TAGS[@]} 个，远端可见 ${tag_ok}，缺失 ${n_missing}，未判定 ${n_unknown}"

[ "$fail" -eq 0 ] && echo "PASS 退役目录未复活、落点齐备、无未登记的旧路径引用、应保留件齐备且逐字节未改、锚点 tag 可达"
exit "$fail"
