#!/usr/bin/env bash
# skill-edit-sync: 定位一个技能的全部物理副本 + 判定真源 + 报漂移。
# 用法：check_skill_copies.sh <skill-name> [额外搜索根目录 ...]
# 退出码：0=真源唯一且各安装位对齐；1=有漂移；2=拒绝判定（无 truth 行、truth 行不合法、
#         仓库根/载荷规格读不出来——须由人在登记表或规格里定案，脚本不猜）；3=一个副本都没找到
set -uo pipefail

NAME="${1:-}"
[ -n "$NAME" ] || { echo "用法: $0 <skill-name> [额外搜索根 ...]"; exit 2; }
[ $# -gt 1 ] && shift && EXTRA_ROOTS=("$@") || EXTRA_ROOTS=()

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"

# 把 $HOME 开头的路径显示成 ~。不能写 ${x/#$HOME/~}：bash 5 会把替换串里的字面 ~ 做成 tilde 展开，
# Linux（CI）上打出来就是完整路径，而 macOS 的 bash 3.2 不会——两套 bash 输出必须一致。
# 必须定义在第一次调用（下面的剪枝提示）之前。
home_rel() {
  case "$1" in
    "$HOME")   printf '~' ;;
    "$HOME"/*) printf '~%s' "${1#"$HOME"}" ;;
    *)         printf '%s' "$1" ;;
  esac
}

# _skill-backups 是历史备份区，不是活动安装位：剪掉不扫、目录原样保留（LEAD 2026-11-28 裁定，#51 评论 7224944905）
PRUNES=(.git .worktrees .backups _skill-backups node_modules __pycache__ .pytest_cache .venv venv)
prune_args=()
for p in "${PRUNES[@]}"; do prune_args+=( -name "$p" -o ); done
unset 'prune_args[${#prune_args[@]}-1]'

SEARCH_ROOTS=("$HOME/myProject")
for r in "${EXTRA_ROOTS[@]:-}"; do [ -n "$r" ] && SEARCH_ROOTS+=("$r"); done
# 根路径先解析软链：macOS /tmp → /private/tmp，不解析会把同一物理目录当两份
_real_root() { (cd "$1" 2>/dev/null && pwd -P); }
_resolved=()
for r in "${SEARCH_ROOTS[@]}"; do rr="$(_real_root "$r")"; [ -n "$rr" ] && _resolved+=("$rr"); done
# 一个根都解析不出来时（如 ~/myProject 不存在）bash 3.2 的 set -u 会把空数组当未定义——逐个追加
SEARCH_ROOTS=()
for r in "${_resolved[@]:-}"; do [ -n "$r" ] && SEARCH_ROOTS+=("$r"); done
for r in "${SEARCH_ROOTS[@]:-}"; do
  [ -d "$r/_skill-backups" ] && echo "已剪枝（历史备份区，不参与判定，目录不动）: $(home_rel "$r")/_skill-backups"
done

# find 只在有界根上做，maxdepth 4 + 剪枝；绝不 find ~
by_dirname() {  # $1=要找的目录名 $2=搜索根
  find "$2" -maxdepth 4 \( -type d \( ${prune_args[*]} \) -prune \) -o \
    \( -type d -name "$1" -print \) 2>/dev/null
}

# Local Agent（商汤小浣熊）运行时目录：其 agent 日志写明 user skills 根在此（2026-11-28 取证，#51）。
# 它是实际活动的安装目标，必须进判定——否则「安装位对齐」会漏掉运行时真正加载的那一份。
RACCOON_SKILLS="$HOME/Library/Application Support/office-raccoon/agent/skills"

declare -a ENTRY_PATHS=()
[ -d "$HOME/.agents/skills/$NAME" ] && ENTRY_PATHS+=("$HOME/.agents/skills/$NAME")
[ -e "$HOME/.qoder/skills/$NAME" ] && ENTRY_PATHS+=("$HOME/.qoder/skills/$NAME")
[ -d "$RACCOON_SKILLS/$NAME" ] && ENTRY_PATHS+=("$RACCOON_SKILLS/$NAME")
for r in "${SEARCH_ROOTS[@]:-}"; do
  [ -d "$r" ] || continue
  while IFS= read -r d; do [ -n "$d" ] && ENTRY_PATHS+=("$d"); done < <(by_dirname "$NAME" "$r")
done

if [ ${#ENTRY_PATHS[@]} -eq 0 ]; then
  echo "FIND: $NAME —— 已知根与 ${SEARCH_ROOTS[*]##*/} 下均无物理副本。"
  echo "      这只覆盖扫过的集合；断言「不存在」前先扩域（额外根作参数传入），别据此重装。"
  exit 3
fi

real_of() { (cd "$1" 2>/dev/null && pwd -P); }
ver() { grep -m1 '^version:' "$1/SKILL.md" 2>/dev/null | sed 's/^version:[[:space:]]*//' | tr -d '"'; }
# diff -rq 的「Only in」有形态两种：基目录下的 `Only in B: name`，与下钻后的 `Only in B/sub: name`。
# 统一渲染成相对路径 name / sub/name
only_lines() { printf '%s\n' "$1" | awk -v b="$2" '
  index($0, "Only in " b) == 1 {
    p = substr($0, length("Only in " b) + 1); sub(/^: /, "", p); sub(/^\//, "", p); sub(/: /, "/", p); print p }'; }
is_skill_dir() { [ -f "$1/SKILL.md" ]; }
# install.sh 头部注释自述真源。两种实测写法：
#   A「真源 X/ → 安装位 Y/」                            （dev-collab / pit-boss / novel-seat-pipeline 等）
#   B「把**主干**（本目录 ~/path）同步到技能安装位」      （wechat-chat）
# 指针统一展开 ~、去尾斜杠；两种写法都不匹配则返回空。
# G5 之后这份自述只剩两个用途：把自称真源的副本与指定真源比对，对不上就降级为历史副本；
# 以及在物理副本清单里如实显示它自述指向哪里。它不再决定真源是谁——真源只由 truth 行给出。
src_ptr() {
  local l ptr
  l="$(head -8 "$1/install.sh" 2>/dev/null | grep -m1 -E '真源|主干|母本' || true)"
  [ -n "$l" ] || return 0
  if printf '%s' "$l" | grep -q '真源'; then
    ptr="$(printf '%s' "$l" | sed -e 's/.*真源[[:space:]]*//' -e 's/[[:space:]]*→.*//' \
             -e 's/[[:space:]]*->.*//' -e 's/[[:space:]]*$//' -e 's|/*$||' -e 's|^\./||')"
  else
    ptr="$(printf '%s' "$l" | sed -e 's/.*（//' -e 's/）.*//' -e 's/^本目录[[:space:]]*//' -e 's|/*$||')"
  fi
  case "$ptr" in \~/*) ptr="$HOME/${ptr#\~/}" ;; esac
  printf '%s' "$ptr"
}

# ---- 登记表 truth_sources.conf ----
# 三种行，# 开头为注释：
#   truth    <技能名> system/skills/<目录>              指定真源（相对 gpt-novel 仓库根）
#   personal <技能名> <相对技能根目录的路径>       安装位独有的个人配置：保留、不判定漂移
#   runtime  <技能名> <相对技能根目录的目录>       技能运行时写进安装位的产物目录：保留、不判定、不清理
# truth：真源的唯一出处（G5，issue #85 评论 7372357527）。没有该技能的 truth 行 → rc=2 拒绝判定，
# 不再回退「install.sh 自述真源且与自身路径自洽」或「全场唯一物理副本」这类推定——
# LEAD 2026-11-28 裁定（#51 评论 7224944905）把 dev-collab 等 3 个协作技能的历史副本降级，靠的就是这张表；
# 表缺行时猜出来的真源会把历史副本当母本往下同步。
# personal：豁免只给登记过的那个文件，不按扩展名通配——未登记的独有件照旧是硬漂移（LEAD 2026-11-28 审 PR #65）。
# runtime：整目录豁免，只给登记过的那个目录；目录同时出现在真源里、或行格式不合法 → rc=2（见「漂移」一节开头）。
# 三种行的格式校验与统一安装引擎（system/distribution/skillctl.py 读同一张表）走同一道口径。
# 环境变量 SKILL_TRUTH_SOURCES_CONF / SKILL_TRUTH_REPO_ROOT 只供测试与「仓库不在约定位置」时覆盖。
CONF="${SKILL_TRUTH_SOURCES_CONF:-$SCRIPT_DIR/truth_sources.conf}"
# 项目标记：缺任何一项就不是 gpt-novel 仓库根（#85 阶段 3a 裁定 8；packages.json 是 3b-2 加的）。
# .git 与 install.sh 只说明「这里像个仓库/这里带真源专属文件」，都不等于「这是本项目的仓库根」——安装位副本上三级
# 层级一模一样，光看结构会把安装位或另一个仓库当成真源。这一组与 skillctl.REPO_MARKERS 必须一致：
# 载荷集合现在由引擎按同一道门读，两处的根口径不同就会出现「根认得下但规格读不出」。
REPO_MARKERS=("AGENTS.md" "system/distribution/clients.json" "system/distribution/packages.json")
repo_marker_miss() {  # $1＝候选根；把缺失的标记名打到 stdout，目录不存在/进不去打 <NOT-A-DIR>
  local c="$1" m miss=""
  [ -n "$c" ] && [ -d "$c" ] || { printf '<NOT-A-DIR>'; return; }
  c="$(cd "$c" 2>/dev/null && pwd -P)" || { printf '<NOT-A-DIR>'; return; }
  for m in "${REPO_MARKERS[@]}"; do [ -e "$c/$m" ] || miss="$miss ${m}"; done
  printf '%s' "${miss# }"
}
root_check() {  # $1＝来源标签 $2＝候选根：合格则打印解析后的绝对路径（stdout）返回 0，不合格则报原因（stderr）返回 1
  local from="$1" c="$2" miss resolved
  if [ ! -d "$c" ]; then
    printf '  [根校验] %s = %s —— 不是目录\n' "$from" "$c" >&2; return 1
  fi
  resolved="$(cd "$c" && pwd -P)"
  miss="$(repo_marker_miss "$c")"
  if [ -n "$miss" ]; then
    printf '  [根校验] %s = %s —— 缺项目标记 %s\n' "$from" "$resolved" "$miss" >&2; return 1
  fi
  printf '%s' "$resolved"
}
truth_repo_root() {
  # 打印校验过的仓库根；stdout 留空＝没有可用根（原因已逐条写到 stderr，由调用方收尾报错）。
  # 显式覆盖值与自动发现值走同一道标记校验：显式值不合格时**不回退**到约定位置，
  # 因为「设错了」正是最该报错的情况，静默回退等于把它当成没设过。
  local c miss
  if [ -n "${SKILL_TRUTH_REPO_ROOT:-}" ]; then
    root_check "SKILL_TRUTH_REPO_ROOT" "$SKILL_TRUTH_REPO_ROOT"; return
  fi
  # 「脚本在仓库内」＝上四级（scripts→技能→skills→system）是 git 仓库根、且带着真源专属的 install.sh（安装位不带它）；
  # 这两条只说明结构像真源，仍须过标记校验——~/.agents 自己也是 git 仓库时长得一模一样。
  c="$SCRIPT_DIR/../../../.."
  if [ -e "$c/.git" ] && [ -f "$c/system/skills/skill-edit-sync/install.sh" ]; then
    miss="$(repo_marker_miss "$c")"
    [ -n "$miss" ] || { (cd "$c" && pwd -P); return; }
  fi
  root_check "仓库约定位置" "$HOME/myProject/gpt-novel"   # 安装位副本 → 仓库约定位置
}
truth_lines() {  # 该技能在表里登记的全部 truth 行原文（去首尾空白），每行一条
  [ -r "$CONF" ] || return 0
  awk -v n="$NAME" '$1 == "truth" && $2 == n {
    sub(/^[[:space:]]+/, ""); sub(/[[:space:]]+$/, ""); print }' "$CONF"
}
is_personal() {  # $1＝相对技能根目录的路径；登记为该技能的个人配置则返回 0
  local p
  [ -r "$CONF" ] || return 1
  while IFS= read -r p; do [ -n "$p" ] && [ "$p" = "$1" ] && return 0; done < <(awk -v n="$NAME" '$1 == "personal" && $2 == n {print $3}' "$CONF")
  return 1
}
runtime_dirs() {  # 打印登记为该技能运行产物目录的相对路径，每行一个。
  # 行的写法（缺第三个字段、路径后还跟着别的内容、绝对路径、.. 段）不在这里判——
  # 读载荷那一步由统一引擎按同一张表校验，不合法就已经 rc=2 停住了，脚本不另立一套行解析。
  [ -r "$CONF" ] || return 0
  awk -v n="$NAME" '$1 == "runtime" && $2 == n && NF >= 3 {print $3}' "$CONF"
}
is_runtime() {  # $1＝相对技能根目录的路径或目录条目名；落在登记的运行产物目录内则返回 0
  local d
  while IFS= read -r d; do
    [ -n "$d" ] || continue
    case "$1" in "$d"|"$d"/*) return 0 ;; esac
  done < <(runtime_dirs)
  return 1
}

# ---- 1. 按 realpath 去重：软链入口不算独立副本 ----
declare -a PHYS=() LINKS=()
for e in "${ENTRY_PATHS[@]}"; do
  real="$(real_of "$e")" || continue
  hit=0
  for p in "${PHYS[@]:-}"; do [ "$p" = "$real" ] && hit=1 && break; done
  [ $hit -eq 0 ] && PHYS+=("$real") || LINKS+=("$e → $real")
done

# ---- 2. 解析 install.sh 里的真源指针：目录名可能与技能名不同（web-recruit → dshDev/webRecruit）----
declare -a PTRS=() UNVERIFIED_PTRS=()
for d in "${PHYS[@]}"; do
  ptr="$(src_ptr "$d")"
  [ -n "$ptr" ] || continue
  for q in "${PTRS[@]:-}"; do [ "$q" = "$ptr" ] && ptr=""; done
  [ -n "$ptr" ] && PTRS+=("$ptr")
done
for ptr in "${PTRS[@]:-}"; do
  [ -n "$ptr" ] || continue
  base="${ptr##*/}"
  found=""
  for r in "${SEARCH_ROOTS[@]:-}"; do
    while IFS= read -r cand; do
      [ -n "$cand" ] || continue
      case "$cand" in *"$ptr"*) found="$cand" ;; esac
    done < <(by_dirname "$base" "$r")
  done
  [ -z "$found" ] && [ -d "$HOME/$ptr" ] && found="$HOME/$ptr"
  # 指针可能指向技能目录的父目录（novelStudio/writing-system/skills），下钻一层取真身
  if [ -n "$found" ] && ! is_skill_dir "$found" && is_skill_dir "$found/$NAME"; then found="$found/$NAME"; fi
  if [ -n "$found" ]; then
    found="$(real_of "$found")"
    dup=0
    for p in "${PHYS[@]}"; do [ "$p" = "$found" ] && dup=1 && break; done
    if [ $dup -eq 0 ]; then
      PHYS+=("$found")
      echo "指针解析: $ptr → $(home_rel "$found")（技能名与真源目录名不同，按名搜不到，靠 install.sh 指回）"
    fi
  else
    UNVERIFIED_PTRS+=("$ptr")
  fi
done

# ---- 3. 真源判定（G5：truth 行是唯一出处，缺行即拒绝）----
echo "== 真源判定 =="
TRUTH_REL=""
TRUTH_ERR=""
while IFS= read -r line; do
  [ -n "$line" ] || continue
  IFS=' ' read -ra FIELDS <<< "$line"
  if [ ${#FIELDS[@]} -ne 3 ]; then
    TRUTH_ERR="${TRUTH_ERR}    字段数不是 3（须为「truth ${NAME} <相对仓库根的目录>」，路径不含空格、行内不带注释）：${line}"$'\n'
    continue
  fi
  rel="${FIELDS[2]}"
  case "$rel" in
    /*|*//*|.|./*|*/.|*/./*|..|../*|*/..|*/../*)
      TRUTH_ERR="${TRUTH_ERR}    路径不规范（绝对路径，或多余的 / 与 . / .. 段）：${rel}"$'\n'; continue ;;
  esac
  if [ -z "$TRUTH_REL" ]; then TRUTH_REL="$rel"
  elif [ "$TRUTH_REL" != "$rel" ]; then TRUTH_ERR="${TRUTH_ERR}    与本表另一行指向不同目录：${line}"$'\n'
  else TRUTH_ERR="${TRUTH_ERR}    同一真源重复登记：${line}"$'\n'; fi
done < <(truth_lines)
if [ -n "$TRUTH_ERR" ]; then
  echo "  truth 行不合法——${NAME} 的真源须由唯一一行、规范路径给出："
  printf '%s' "$TRUTH_ERR"
  echo "  → fail closed：不带着说不清的登记往下判。修正 ${CONF} 后重跑。"
  exit 2
fi
if [ -z "$TRUTH_REL" ]; then
  echo "  UNREGISTERED —— ${CONF} 里没有 ${NAME} 的 truth 行。"
  echo "  → 拒绝判定（G5，issue #85 评论 7372357527）：真源不从 install.sh 自述推断，"
  echo "    也不从「全场只剩一份物理副本」推断——猜出来的真源会把历史副本当母本往下同步。"
  [ ${#UNVERIFIED_PTRS[@]} -gt 0 ] && echo "    副本自述指向但他处未定位到的真源指针：${UNVERIFIED_PTRS[*]}（只说明扫过的根里没有，不构成判定依据）"
  echo "  定案：按 LEAD 裁定把「truth ${NAME} system/skills/<目录>」补进登记表再重跑；"
  echo "        真源在本仓库之外（外部 git 真源）的技能，其 truth 行不入库，须另按 #85 口径单列归属。"
  exit 2
fi
if ! REPO_ROOT="$(truth_repo_root)"; then
  echo "  仓库根校验失败：${CONF} 已为 ${NAME} 登记 truth 行（${TRUTH_REL}），但解析到的目录未通过项目标记校验"
  echo "  标记要求：${REPO_MARKERS[*]}（逐条拒绝原因见上面 [根校验]）"
  echo "  → fail closed：既不按 install.sh 自述猜真源，也不把没标记的目录当真源。"
  echo "  修正 SKILL_TRUTH_REPO_ROOT（或回到 gpt-novel 仓库内运行）后重跑。"
  exit 2
fi
DESIG="$REPO_ROOT/$TRUTH_REL"
if [ ! -f "$DESIG/SKILL.md" ]; then
  echo "  指定真源不存在：$(home_rel "$DESIG")（${CONF}）"
  echo "  → fail closed：不退回按自述判定。修正表或 SKILL_TRUTH_REPO_ROOT 后重跑。"
  exit 2
fi
SRC="$(real_of "$DESIG")"
hit=0; for p in "${PHYS[@]}"; do [ "$p" = "$SRC" ] && hit=1; done
[ $hit -eq 0 ] && { PHYS+=("$SRC"); echo "  指定真源不在扫描结果内，已并入: $(home_rel "$SRC")"; }
echo "  SOURCE = $(home_rel "$SRC")  （指定真源：truth_sources.conf 的 truth 行 → ${TRUTH_REL}）"
[ ${#UNVERIFIED_PTRS[@]} -gt 0 ] && echo "  另有 ${#UNVERIFIED_PTRS[@]} 条自述指针未定位到：${UNVERIFIED_PTRS[*]}（不影响上面的判定）"

echo
echo "== 物理副本 (${#PHYS[@]} 个) =="
declare -a DOWNGRADED=()
for d in "${PHYS[@]}"; do
  v="$(ver "$d")"; [ -n "$v" ] || v="-"
  tag="无 install.sh"; self=""
  if [ -f "$d/install.sh" ]; then
    ptr="$(src_ptr "$d")"; pd="$(home_rel "$ptr")"
    tag="自述真源=${pd:-未声明}"
    [ -n "$ptr" ] && case "$d" in *"$ptr"*) self=1; tag="$tag ✔自洽" ;; esac
  fi
  if [ -n "$self" ] && [ "$d" != "$SRC" ]; then
    DOWNGRADED+=("$d"); tag="${tag}（已降级为历史副本：以指定真源为准）"
  fi
  printf '  %-56s v=%-7s %s\n' "$(home_rel "$d")" "$v" "$tag"
done
for l in "${LINKS[@]:-}"; do [ -n "$l" ] && printf '  (软链入口，非独立副本) %s\n' "$(home_rel "$l")"; done

# ---- 3a. 登记表豁免行自身的合格性（须在读载荷之前，否则说不清的豁免会先被规格挡下）----
# runtime 行的写法（字段数、绝对路径、.. 段、空格）由统一引擎按同一张表校验——不合法时
# 下面读载荷那一步会 rc=2 停住，脚本不再另写一套行解析（G1：不得有第二套语义）。
# 这里只查引擎不管、只有校验器需要的那条：登记的运行产物目录不得同时出现在真源载荷里。
while IFS= read -r d; do
  [ -n "$d" ] || continue
  if [ -e "$SRC/$d" ]; then
    echo "  runtime 行不合法：${d} 同时出现在真源里——运行产物目录不能又是真源载荷"
    exit 2
  fi
done < <(runtime_dirs)

# ---- 4. 漂移：真源 vs 其余物理副本 ----
echo
echo "== 漂移 =="
ex=(--exclude=__pycache__ --exclude=.pytest_cache --exclude='*.pyc' --exclude='*.bak*'
    --exclude=.build --exclude=install.sh --exclude=source-inventory.md --exclude=archive)
echo "  （已排除：缓存 __pycache__/.pytest_cache/.build/*.pyc/*.bak* 与两侧互斥件 install.sh/source-inventory.md/archive）"
for f in install.sh source-inventory.md archive; do
  line=""; n=0
  [ -e "$SRC/$f" ] && line="真源有"
  for d in "${PHYS[@]}"; do [ "$d" = "$SRC" ] && continue; [ -e "$d/$f" ] && n=$((n+1)); done
  [ $n -gt 0 ] && line="${line:+$line / }安装位有($n)"
  [ -n "$line" ] && printf '    %-20s %s\n' "$f:" "$line"
done
# ---- 载荷集合：唯一出处是 system/distribution/packages.json，由统一引擎解析（G1）----
# 真源根下那份 install.exclude 已随 3b-2 退役——仓库里不许并存第二套排除语义。
# 引擎或规格读不出来 → rc=2：没有载荷集合就没有判定口径，退回「真源有什么就下发什么」
# 会把仓库自测件判成安装位缺件，静默放宽则会把真源里的开发件当成对齐。
ENGINE="$REPO_ROOT/system/distribution/skillctl.py"
if [ ! -f "$ENGINE" ]; then
  echo "  统一安装引擎不可用 → $(home_rel "$ENGINE")"
  echo "  → fail closed：载荷集合只由引擎读出，不按目录内容推断。"
  exit 2
fi
PAYLOAD_ERR="$(mktemp)"
# --buckets：一次读出三堆（payload 下发 / held 声明不下发 / noise 不判定），
# 分堆的判据在 system/distribution/package_spec.py 里只写一份，脚本这边不再抄规则表。
if ! BUCKETS="$(python3 "$ENGINE" --repo-root "$REPO_ROOT" payload --skill "$NAME" --buckets 2>"$PAYLOAD_ERR")"; then
  echo "  读取声明载荷失败（${ENGINE} → payload --skill ${NAME}）："
  sed 's|^|    |' "$PAYLOAD_ERR"
  rm -f "$PAYLOAD_ERR"
  echo "  → fail closed：本轮不判定，先把 packages.json 与 truth_sources.conf 按 LEAD 裁定对齐。"
  exit 2
fi
rm -f "$PAYLOAD_ERR"
PAYLOAD="$(printf '%s\n' "$BUCKETS" | sed -n 's/^payload\t//p')"
if [ -z "$PAYLOAD" ]; then
  echo "  引擎报出的载荷集合为空 → fail closed：空载荷无从判定对齐"
  exit 2
fi
PAYLOAD_BAR="|$(printf '%s\n' "$PAYLOAD" | tr '\n' '|')"
in_payload() {       # $1＝相对技能根目录的载荷文件路径
  case "$PAYLOAD_BAR" in *"|$1|"*) return 0 ;; esac
  return 1
}
payload_under() {    # $1＝相对技能根目录的目录名：载荷集合里有落在它下面的文件则返回 0
  case "$PAYLOAD_BAR" in *"|$1/"*) return 0 ;; esac
  return 1
}
# 规格声明不下发的开发件（真源里有、载荷里没有；装机脚本与缓存那批不判定件由引擎分在另一堆，
# 且已被上面 diff 的 --exclude 挡在比对之外）。
HELD="$(printf '%s\n' "$BUCKETS" | sed -n 's/^held\t//p')"
# keep＝保留件：允许留在安装位、不判定、不清理（与 skillctl.is_retained 同一口径）。
# 引擎把它们同时列在 held 与 keep 两堆，这里必须先扣除，否则保留件会被误判成残留。
KEEP="$(printf '%s\n' "$BUCKETS" | sed -n 's/^keep\t//p')"
KEEP_BAR="|$(printf '%s\n' "$KEEP" | tr '\n' '|')"
in_keep() {
  [ -n "$1" ] || return 1
  case "$KEEP_BAR" in *"|$1|"*) return 0 ;; esac
  return 1
}
NOT_INSTALLED=()
while IFS= read -r f; do
  [ -n "$f" ] && ! in_keep "$f" && NOT_INSTALLED+=("$f")
done <<< "$HELD"

alarm=0; personal_seen=0; not_installed_seen=0; runtime_seen=0; keep_seen=0; dev_seen=""
for d in "${PHYS[@]}"; do
  [ "$d" = "$SRC" ] && continue
  down=0; for x in "${DOWNGRADED[@]:-}"; do [ "$x" = "$d" ] && down=1; done
  [ $down -eq 1 ] && { printf '  历史副本（不判定）%s\n' "$(home_rel "$d")"; continue; }
  # 安装器声明不下发的开发件若仍留在安装位——哪怕内容与真源一模一样、diff 看不出差别——也是不符合载荷规则
  left=""
  for x in "${NOT_INSTALLED[@]:-}"; do if [ -n "$x" ] && [ -e "$d/$x" ]; then left="${left}${x}"$'\n'; fi; done
  out="$(diff -rq "${ex[@]}" "$SRC" "$d" 2>&1)"
  if [ -z "$left" ] && [ -z "$out" ]; then printf '  ok   %s\n' "$(home_rel "$d")"; continue; fi
  # 一律按载荷集合判：内容不同 / 安装位独有 / 载荷件缺失 / 安装位留有不下发件＝硬漂移；
  # 只有已登记的 personal 逐件、runtime 整目录与规格声明不下发的开发件不算漂移（G4/G6）
  cdiffs_lines=""
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    rel="${line#Files $SRC/}"; rel="${rel%% and *}"
    in_keep "$rel" && continue
    cdiffs_lines="${cdiffs_lines}${line}"$'\n'
  done <<< "$(printf '%s\n' "$out" | grep '^Files .* differ$')"
  cdiffs="$(printf '%s' "$cdiffs_lines" | grep -c '^Files .* differ$')"
  inst_only="$(only_lines "$out" "$d")"
  src_only="$(only_lines "$out" "$SRC")"
  pos_alarm=0; notes=""
  if [ -n "$left" ]; then
    pos_alarm=1
    notes="    [安装位留有安装器声明不下发的开发件——不符合载荷规则，须经安装器清除]"$'\n'
    notes="${notes}$(printf '%s' "$left" | sed 's|^|      |')"$'\n'
  fi
  if [ "$cdiffs" -gt 0 ]; then
    pos_alarm=1
    notes="${notes}    [内容不同 ${cdiffs} 个文件——必须回写真源]"$'\n'
    notes="${notes}$(printf '%s' "$cdiffs_lines" | grep '^Files .* differ$' | sed "s|^Files $SRC/||; s| and .*\$||" | sed 's|^|      改过: |' | head -8)"$'\n'
  fi
  if [ -n "$inst_only" ]; then
    # 只有登记过的个人配置、登记过的运行产物目录与 packages.json keep 路径保留、不判定；
    # 其余独有件（包括任何未登记的 plist）照旧是硬漂移。keep 与引擎 is_retained 同口径：精确路径。
    # diff -rq 对「整目录独有」只报目录名，先展开到文件，精确 keep 路径才可能命中。
    personal=""; runtime=""; kept=""; rest=""
    classify_inst_only() {
      local f="$1"
      [ -n "$f" ] || return 0
      if in_keep "$f"; then kept="${kept}${f}"$'\n'
      elif is_personal "$f"; then personal="${personal}${f}"$'\n'
      elif is_runtime "$f"; then runtime="${runtime}${f}"$'\n'
      else rest="${rest}${f}"$'\n'; fi
    }
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      if [ -d "$d/$f" ] && ! is_runtime "$f" && ! is_personal "$f" && ! in_keep "$f"; then
        nsub=0
        while IFS= read -r abs; do
          [ -n "$abs" ] || continue
          nsub=1
          classify_inst_only "${abs#$d/}"
        done < <(find "$d/$f" -type f 2>/dev/null | sort)
        [ "$nsub" -eq 0 ] && rest="${rest}${f}"$'\n'
      else
        classify_inst_only "$f"
      fi
    done <<< "$inst_only"
    if [ -n "$kept" ]; then
      keep_seen=1
      notes="${notes}    [安装位保留件（packages.json keep 已登记）——允许只存在于安装位，不判定、不清理]"$'\n'
      notes="${notes}$(printf '%s' "$kept" | sed 's|^|      |')"$'\n'
    fi
    if [ -n "$personal" ]; then
      personal_seen=1
      notes="${notes}    [安装位个人配置（已登记）——本机配置，不入库、不判定、不删]"$'\n'
      notes="${notes}$(printf '%s' "$personal" | sed 's|^|      |')"$'\n'
    fi
    if [ -n "$runtime" ]; then
      runtime_seen=1
      notes="${notes}    [运行产物目录（已登记）——技能运行时写进安装位，不入库、不判定、不清理]"$'\n'
      while IFS= read -r f; do
        [ -n "$f" ] || continue
        if [ -d "$d/$f" ]; then
          notes="${notes}      ${f}/（$(find "$d/$f" -type f 2>/dev/null | wc -l | tr -d ' ') 个文件）"$'\n'
        else
          notes="${notes}      ${f}"$'\n'
        fi
      done <<< "$runtime"
    fi
    if [ -n "$rest" ]; then
      pos_alarm=1
      notes="${notes}    [安装位独有件——有人绕过真源直接改了安装位]"$'\n'
      notes="${notes}$(printf '%s' "$rest" | sed 's|^|      |' | head -8)"$'\n'
    fi
  fi
  if [ -n "$src_only" ]; then
    # 真源独有件按载荷集合分两桶：在载荷里＝安装位缺件（硬漂移，G4）；不在＝规格声明不下发的开发件（不判定）
    dev_only=""; missing=""
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      if [ -d "$SRC/$f" ]; then
        if payload_under "$f"; then
          while IFS= read -r p; do case "$p" in "$f"/*) missing="${missing}${p}"$'\n' ;; esac; done <<< "$PAYLOAD"
        else
          dev_only="${dev_only}${f}"$'\n'
        fi
      elif in_payload "$f"; then missing="${missing}${f}"$'\n'
      else dev_only="${dev_only}${f}"$'\n'; fi
    done <<< "$src_only"
    if [ -n "$dev_only" ]; then
      not_installed_seen=1
      while IFS= read -r f; do
        [ -n "$f" ] || continue
        case "${dev_seen}" in *"|$f|"*) ;; *) dev_seen="${dev_seen}|$f|" ;; esac
      done <<< "$dev_only"
      n_dev="$(printf '%s' "$dev_only" | wc -l | tr -d ' ')"
      notes="${notes}    [安装器声明不下发 ${n_dev} 项——开发件，仓库与 CI 保留，安装位不放]"$'\n'
      notes="${notes}$(printf '%s' "$dev_only" | sed 's|^|      |')"$'\n'
    fi
    if [ -n "$missing" ]; then
      pos_alarm=1
      n_miss="$(printf '%s' "$missing" | wc -l | tr -d ' ')"
      notes="${notes}    [载荷件缺失 ${n_miss} 项——packages.json 声明要下发到这一位，安装位却没有]"$'\n'
      notes="${notes}$(printf '%s' "$missing" | sed 's|^|      |' | head -8)"$'\n'
      if [ "$n_miss" -gt 8 ]; then notes="${notes}      …（另 $((n_miss-8)) 项）"$'\n'; fi
    fi
  fi
  if [ $pos_alarm -eq 0 ]; then
  # 只差已登记的个人配置、已登记的运行产物目录或安装器声明不下发的开发件：安装位与真源对齐
  printf '  ok   %s\n' "$(home_rel "$d")"
  else
  printf '  DIFF %s\n' "$(home_rel "$d")"
  alarm=1
  fi
  printf '%s' "$notes"
done

if [ $alarm -eq 0 ]; then
  echo
  # 只有「一点差异都没有」才叫逐字节对齐；差着个人配置、运行产物或安装器声明不下发的开发件时，
  # 按安装器载荷规则对齐，并如实列出差的是什么
  if [ $personal_seen -eq 0 ] && [ $not_installed_seen -eq 0 ] && [ $runtime_seen -eq 0 ] && [ $keep_seen -eq 0 ]; then
    echo "RESULT: 真源唯一、安装位逐字节对齐 —— 只改 $(home_rel "$SRC")，改完重跑本脚本。"
  else
    printf 'RESULT: 真源唯一、安装位按安装器载荷规则对齐 —— '
    sep=""
    if [ $personal_seen -eq 1 ]; then printf '已登记的安装位个人配置未同步（不计漂移）'; sep="；"; fi
    if [ $runtime_seen -eq 1 ]; then printf '%s已登记的运行产物目录不判定' "${sep}"; sep="；"; fi
    if [ $keep_seen -eq 1 ]; then printf '%s已登记的保留件（keep）不判定' "${sep}"; sep="；"; fi
    if [ $not_installed_seen -eq 1 ]; then
      printf '%s安装器声明不下发的开发件未同步：%s' "${sep}" "$(printf '%s' "${dev_seen}" | tr '|' ' ' | sed 's/  */ /g; s/^ //; s/ $//')"
    fi
    printf '。只改 %s，改完重跑本脚本。\n' "$(home_rel "$SRC")"
  fi
  exit 0
fi
echo
echo "RESULT: 硬漂移（内容不同 / 安装位独有件 / 载荷件缺失 / 安装位留有声明不下发的开发件）。"
echo "        先把最新内容回填 $(home_rel "$SRC")，再由真源同步下去——"
echo "        安装位随时会被 install.sh 覆盖，直接在安装位改等于白改。"
exit 1
