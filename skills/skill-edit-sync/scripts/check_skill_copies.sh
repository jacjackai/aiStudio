#!/usr/bin/env bash
# skill-edit-sync: 定位一个技能的全部物理副本 + 判定真源 + 报漂移。
# 用法：check_skill_copies.sh <skill-name> [额外搜索根目录 ...]
# 退出码：0=真源唯一且各安装位对齐；1=有漂移；2=真源无法机器判定（需人工拍板）；3=一个副本都没找到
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
# 指针统一展开 ~、去尾斜杠；两种写法都不匹配则返回空，由调用方判为「未声明」并走人工裁定。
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
#   truth    <技能名> skills/<目录>              指定真源（相对 gpt-novel 仓库根）
#   personal <技能名> <相对技能根目录的路径>       安装位独有的个人配置：保留、不判定漂移
#   runtime  <技能名> <相对技能根目录的目录>       技能运行时写进安装位的产物目录：保留、不判定、不清理
# truth：多份副本的 install.sh 都「自述真源且与自身路径自洽」时，以表为准。
# LEAD 2026-11-28 裁定（#51 评论 7224944905）：dev-collab 等 3 个协作技能的唯一真源是 gpt-novel main/skills/，
# ~/myProject/collab/ 下的同名副本降级为历史副本——不再并列真源，也不参与漂移判定。
# 表指定的目录不存在 → rc=2，不退回按自述判定（fail closed）。
# personal：豁免只给登记过的那个文件，不按扩展名通配——未登记的独有件照旧是硬漂移（LEAD 2026-11-28 审 PR #65）。
# runtime：整目录豁免，只给登记过的那个目录；目录同时出现在真源里、或行格式不合法 → rc=2（见「漂移」一节开头）。
# 环境变量 SKILL_TRUTH_SOURCES_CONF / SKILL_TRUTH_REPO_ROOT 只供测试与「仓库不在约定位置」时覆盖。
CONF="${SKILL_TRUTH_SOURCES_CONF:-$SCRIPT_DIR/truth_sources.conf}"
truth_repo_root() {
  if [ -n "${SKILL_TRUTH_REPO_ROOT:-}" ]; then printf '%s' "$SKILL_TRUTH_REPO_ROOT"; return; fi
  # 「脚本在仓库内」＝上三级是 git 仓库根、且带着真源专属的 install.sh（安装位不带它）。
  # 只看 .git 不行：~/.agents 若本身是 git 仓库，安装位副本的相对层级一模一样，会把安装位当成真源。
  local root="$SCRIPT_DIR/../../.."
  if [ -e "$root/.git" ] && [ -f "$root/skills/skill-edit-sync/install.sh" ]; then
    (cd "$root" && pwd -P)
  else printf '%s' "$HOME/myProject/gpt-novel"; fi   # 安装位副本 → 仓库约定位置
}
designated_truth() {  # 打印指定真源的绝对路径；表里没有这个技能则输出空
  [ -r "$CONF" ] || return 0
  local rel
  rel="$(awk -v n="$NAME" '$1 == "truth" && $2 == n {print $3; exit}' "$CONF")"
  [ -n "$rel" ] || return 0
  printf '%s/%s' "$(truth_repo_root)" "${rel#/}"
}
is_personal() {  # $1＝相对技能根目录的路径；登记为该技能的个人配置则返回 0
  local p
  [ -r "$CONF" ] || return 1
  while IFS= read -r p; do [ -n "$p" ] && [ "$p" = "$1" ] && return 0; done < <(awk -v n="$NAME" '$1 == "personal" && $2 == n {print $3}' "$CONF")
  return 1
}
runtime_dirs() {  # 打印登记为该技能运行产物目录的相对路径，每行一个。
  # 行有毛病时打成占位符，交给格式校验报错：缺第三个字段 → <MISSING>；第三个字段后面还跟着非注释的内容
  # （目录名里带空格，按空白切分会悄悄丢掉后半截）→ 先打目录名，再打 <EXTRA>
  [ -r "$CONF" ] || return 0
  awk -v n="$NAME" '$1 == "runtime" && $2 == n {
    if (NF < 3) { print "<MISSING>"; next }
    print $3
    if (NF > 3 && $4 !~ /^#/) print "<EXTRA>" }' "$CONF"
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

echo "== 物理副本 (${#PHYS[@]} 个) =="
DESIG="$(designated_truth)"; DESIG_REAL=""
[ -n "$DESIG" ] && [ -f "$DESIG/SKILL.md" ] && DESIG_REAL="$(real_of "$DESIG")"
declare -a MATCH=() DOWNGRADED=()
for d in "${PHYS[@]}"; do
  v="$(ver "$d")"; [ -n "$v" ] || v="-"
  tag="无 install.sh"; self=""
  if [ -f "$d/install.sh" ]; then
    ptr="$(src_ptr "$d")"; pd="$(home_rel "$ptr")"
    tag="自述真源=${pd:-未声明}"
    [ -n "$ptr" ] && case "$d" in *"$ptr"*) self=1; tag="$tag ✔自洽" ;; esac
  fi
  if [ -n "$self" ] && [ "$d" != "$DESIG_REAL" ]; then
    if [ -n "$DESIG" ]; then DOWNGRADED+=("$d"); tag="${tag}（已降级为历史副本：以指定真源为准）"
    else MATCH+=("$d"); fi
  fi
  printf '  %-56s v=%-7s %s\n' "$(home_rel "$d")" "$v" "$tag"
done
for l in "${LINKS[@]:-}"; do [ -n "$l" ] && printf '  (软链入口，非独立副本) %s\n' "$(home_rel "$l")"; done

# ---- 3. 真源判定 ----
echo
echo "== 真源判定 =="
if [ -n "$DESIG" ]; then
  if [ -z "$DESIG_REAL" ]; then
    echo "  指定真源不存在：$(home_rel "$DESIG")（${CONF}）"
    echo "  → fail closed：不退回按自述判定。修正表或 SKILL_TRUTH_REPO_ROOT 后重跑。"
    exit 2
  fi
  SRC="$DESIG_REAL"
  hit=0; for p in "${PHYS[@]}"; do [ "$p" = "$SRC" ] && hit=1; done
  [ $hit -eq 0 ] && { PHYS+=("$SRC"); echo "  指定真源不在扫描结果内，已并入: $(home_rel "$SRC")"; }
  echo "  SOURCE = $(home_rel "$SRC")  （指定真源：truth_sources.conf；其余自洽自述降级为历史副本）"
elif [ ${#MATCH[@]} -eq 1 ]; then
  SRC="${MATCH[0]}"
  echo "  SOURCE = $(home_rel "$SRC")"
elif [ ${#MATCH[@]} -gt 1 ]; then
  echo "  AMBIGUOUS —— ${#MATCH[@]} 份副本的 install.sh 既自称真源又与自身路径自洽（真源被复制过）："
  for m in "${MATCH[@]}"; do echo "    - $(home_rel "$m")"; done
  echo "  比对各份 mtime 与内容，取最新者回填其余，再删掉多余的 install.sh 自述。"
  exit 2
elif [ ${#PHYS[@]} -eq 1 ] && [ ${#UNVERIFIED_PTRS[@]} -eq 0 ]; then
  # 只有在没有任何未落实的真源指针时，才允许下「唯一副本」结论
  SRC="${PHYS[0]}"
  echo "  SOURCE = $(home_rel "$SRC")  （全场唯一物理副本，且无真源指针指向他处）"
  echo "RESULT: 单一物理副本，无同步对象——改这里即可。"
  exit 0
else
  echo "  UNRESOLVED —— ${#PHYS[@]} 份物理副本，但没有一份 install.sh 的自述真源与自身路径自洽。"
  [ ${#UNVERIFIED_PTRS[@]} -gt 0 ] && {
    echo "  install.sh 指向的真源未定位到：${UNVERIFIED_PTRS[*]}"
    echo "  → 这只说明「扫过的根里没有」，不代表不存在。把真源所在根目录作为第 2 个参数重跑，"
    echo "    或在动手前先问一句归属，别按当前副本改。"
  }
  echo "  按序人工裁定，别猜："
  echo "    1) 读副本里的 source-inventory.md / README / PROVENANCE 取真源指针"
  echo "    2) 按业务归属定籍：通用件→dshDev 或 ~/.agents 本身；专有件→对应业务项目"
  echo "    3) 定案后补 install.sh + 真源声明，安装位改软链，别让下次再猜"
  exit 2
fi

# ---- 4. 漂移：真源 vs 其余物理副本 ----
echo
echo "== 漂移 =="
ex=(--exclude=__pycache__ --exclude=.pytest_cache --exclude='*.pyc' --exclude='*.bak*'
    --exclude=.build --exclude=install.sh --exclude=install.exclude --exclude=source-inventory.md --exclude=archive)
echo "  （已排除：缓存 __pycache__/.pytest_cache/.build/*.pyc/*.bak* 与两侧互斥件 install.sh/install.exclude/source-inventory.md/archive）"
for f in install.sh source-inventory.md archive; do
  line=""; n=0
  [ -e "$SRC/$f" ] && line="真源有"
  for d in "${PHYS[@]}"; do [ "$d" = "$SRC" ] && continue; [ -e "$d/$f" ] && n=$((n+1)); done
  [ $n -gt 0 ] && line="${line:+$line / }安装位有($n)"
  [ -n "$line" ] && printf '    %-20s %s\n' "$f:" "$line"
done
# 安装器声明不下发的开发件：真源技能根下的 install.exclude，每行一个相对路径。它们留在仓库与 CI、不进安装位，
# 所以不算「真源独有」（LEAD 2026-11-28 运行时终验）。只读清单文件，不执行安装器。
NOT_INSTALLED=()
if [ -f "$SRC/install.exclude" ]; then
  while IFS= read -r x; do case "$x" in ''|\#*) ;; *) NOT_INSTALLED+=("$x") ;; esac; done < "$SRC/install.exclude"
fi
is_not_installed() {  # $1＝相对技能根目录的路径
  local p
  for p in "${NOT_INSTALLED[@]:-}"; do if [ "$p" = "$1" ]; then return 0; fi; done
  return 1
}
# 登记的运行产物目录（runtime 行）：先验格式——须是技能根下的规范相对目录：不以 / 开头、不带尾斜杠、
# 不含 .. 与 . 路径段、无空格；再验它不在真源里——运行产物目录不能又是真源载荷。
# 两条不满足都 rc=2（fail closed：不带着无法解释的豁免往下判）。
RUNTIME_BAD=""
while IFS= read -r d; do
  [ -n "$d" ] || continue
  case "$d" in
    '<MISSING>'|'<EXTRA>'|/*|*/|..|../*|*/..|*/../*|.|./*|*/.|*/./*|*//*|*' '*|*"$'\t'"*) RUNTIME_BAD="${RUNTIME_BAD}    ${d}"$'\n' ;;
  esac
done < <(runtime_dirs)
if [ -n "$RUNTIME_BAD" ]; then
  echo "  runtime 行不合法（须是技能根下的规范相对目录：不以 / 开头、不带尾斜杠、不含 .. 与 . 路径段、无空格；行尾注释须以 # 开头；缺目录参数的行不生效）："
  printf '%s' "$RUNTIME_BAD"
  exit 2
fi
while IFS= read -r d; do
  [ -n "$d" ] || continue
  if [ -e "$SRC/$d" ]; then
    echo "  runtime 行不合法：${d} 同时出现在真源里——运行产物目录不能又是真源载荷"
    exit 2
  fi
done < <(runtime_dirs)

alarm=0; soft=0; personal_seen=0; not_installed_seen=0; runtime_seen=0; dev_seen=""
for d in "${PHYS[@]}"; do
  [ "$d" = "$SRC" ] && continue
  down=0; for x in "${DOWNGRADED[@]:-}"; do [ "$x" = "$d" ] && down=1; done
  [ $down -eq 1 ] && { printf '  历史副本（不判定）%s\n' "$(home_rel "$d")"; continue; }
  # 安装器声明不下发的开发件若仍留在安装位——哪怕内容与真源一模一样、diff 看不出差别——也是不符合载荷规则
  left=""
  for x in "${NOT_INSTALLED[@]:-}"; do if [ -n "$x" ] && [ -e "$d/$x" ]; then left="${left}${x}"$'\n'; fi; done
  out="$(diff -rq "${ex[@]}" "$SRC" "$d" 2>&1)"
  if [ -z "$left" ] && [ -z "$out" ]; then printf '  ok   %s\n' "$(home_rel "$d")"; continue; fi
  # 分三级：内容不同 > 安装位独有（有人直接改了安装位）> 真源独有（工作件未下发，通常可接受）
  cdiffs="$(printf '%s\n' "$out" | grep -c '^Files .* differ$')"
  inst_only="$(only_lines "$out" "$d")"
  src_only="$(only_lines "$out" "$SRC")"
  pos_alarm=0; pos_soft=0; notes=""
  if [ -n "$left" ]; then
    pos_alarm=1
    notes="    [安装位留有安装器声明不下发的开发件——不符合载荷规则，须经安装器清除]"$'\n'
    notes="${notes}$(printf '%s' "$left" | sed 's|^|      |')"$'\n'
  fi
  if [ "$cdiffs" -gt 0 ]; then
    pos_alarm=1
    notes="${notes}    [内容不同 ${cdiffs} 个文件——必须回写真源]"$'\n'
    notes="${notes}$(printf '%s\n' "$out" | grep '^Files .* differ$' | sed "s|^Files $SRC/||; s| and .*\$||" | sed 's|^|      改过: |' | head -8)"$'\n'
  fi
  if [ -n "$inst_only" ]; then
    # 只有登记过的个人配置与登记过的运行产物目录保留、不判定；其余独有件（包括任何未登记的 plist）照旧是硬漂移
    personal=""; runtime=""; rest=""
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      if is_personal "$f"; then personal="${personal}${f}"$'\n'
      elif is_runtime "$f"; then runtime="${runtime}${f}"$'\n'
      else rest="${rest}${f}"$'\n'; fi
    done <<< "$inst_only"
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
    dev_only=""; real_src=""
    while IFS= read -r f; do
      [ -n "$f" ] || continue
      if is_not_installed "$f"; then dev_only="${dev_only}${f}"$'\n'; else real_src="${real_src}${f}"$'\n'; fi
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
    if [ -n "$real_src" ]; then
      pos_soft=1
      n_src="$(printf '%s' "$real_src" | wc -l | tr -d ' ')"
      notes="${notes}    [真源独有 ${n_src} 项，多为工作草稿/取证件；若含载荷代码则安装位缺件]"$'\n'
      notes="${notes}$(printf '%s' "$real_src" | sed 's|^|      |' | head -6)"$'\n'
      if [ "$n_src" -gt 6 ]; then notes="${notes}      …（另 $((n_src-6)) 项）"$'\n'; fi
    fi
  fi
  if [ $pos_alarm -eq 0 ] && [ $pos_soft -eq 0 ]; then
  # 只差已登记的个人配置、已登记的运行产物目录或安装器声明不下发的开发件：安装位与真源对齐
  printf '  ok   %s\n' "$(home_rel "$d")"
  else
  printf '  DIFF %s\n' "$(home_rel "$d")"
  if [ $pos_alarm -eq 1 ]; then alarm=1; fi
  if [ $pos_soft -eq 1 ]; then soft=1; fi
  fi
  printf '%s' "$notes"
done

if [ $alarm -eq 0 ] && [ $soft -eq 0 ]; then
  echo
  # 只有「一点差异都没有」才叫逐字节对齐；差着个人配置、运行产物或安装器声明不下发的开发件时，
  # 按安装器载荷规则对齐，并如实列出差的是什么
  if [ $personal_seen -eq 0 ] && [ $not_installed_seen -eq 0 ] && [ $runtime_seen -eq 0 ]; then
    echo "RESULT: 真源唯一、安装位逐字节对齐 —— 只改 $(home_rel "$SRC")，改完重跑本脚本。"
  else
    printf 'RESULT: 真源唯一、安装位按安装器载荷规则对齐 —— '
    sep=""
    if [ $personal_seen -eq 1 ]; then printf '已登记的安装位个人配置未同步（不计漂移）'; sep="；"; fi
    if [ $runtime_seen -eq 1 ]; then printf '%s已登记的运行产物目录不判定' "${sep}"; sep="；"; fi
    if [ $not_installed_seen -eq 1 ]; then
      printf '%s安装器声明不下发的开发件未同步：%s' "${sep}" "$(printf '%s' "${dev_seen}" | tr '|' ' ' | sed 's/  */ /g; s/^ //; s/ $//')"
    fi
    printf '。只改 %s，改完重跑本脚本。\n' "$(home_rel "$SRC")"
  fi
  exit 0
fi
echo
if [ $alarm -eq 1 ]; then
  echo "RESULT: 硬漂移（内容不同 / 安装位独有件）。先把最新内容回填 $(home_rel "$SRC")，"
  echo "        再由真源同步下去——安装位随时会被 install.sh 覆盖，直接在安装位改等于白改。"
else
  echo "RESULT: 软差异（仅真源独有件未下发）。核一遍真源独有清单：属载荷代码的要补同步，"
  echo "        属工作草稿/取证件的不动它。"
fi
exit 1
