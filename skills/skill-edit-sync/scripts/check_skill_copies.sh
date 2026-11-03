#!/usr/bin/env bash
# skill-edit-sync: 定位一个技能的全部物理副本 + 判定真源 + 报漂移。
# 用法：check_skill_copies.sh <skill-name> [额外搜索根目录 ...]
# 退出码：0=真源唯一且各安装位对齐；1=有漂移；2=真源无法机器判定（需人工拍板）；3=一个副本都没找到
set -uo pipefail

NAME="${1:-}"
[ -n "$NAME" ] || { echo "用法: $0 <skill-name> [额外搜索根 ...]"; exit 2; }
[ $# -gt 1 ] && shift && EXTRA_ROOTS=("$@") || EXTRA_ROOTS=()

PRUNES=(.git .worktrees .backups node_modules __pycache__ .pytest_cache .venv venv)
prune_args=()
for p in "${PRUNES[@]}"; do prune_args+=( -name "$p" -o ); done
unset 'prune_args[${#prune_args[@]}-1]'

SEARCH_ROOTS=("$HOME/myProject")
for r in "${EXTRA_ROOTS[@]:-}"; do [ -n "$r" ] && SEARCH_ROOTS+=("$r"); done
# 根路径先解析软链：macOS /tmp → /private/tmp，不解析会把同一物理目录当两份
_real_root() { (cd "$1" 2>/dev/null && pwd -P); }
_resolved=()
for r in "${SEARCH_ROOTS[@]}"; do rr="$(_real_root "$r")"; [ -n "$rr" ] && _resolved+=("$rr"); done
SEARCH_ROOTS=("${_resolved[@]}")

# find 只在有界根上做，maxdepth 4 + 剪枝；绝不 find ~
by_dirname() {  # $1=要找的目录名 $2=搜索根
  find "$2" -maxdepth 4 \( -type d \( ${prune_args[*]} \) -prune \) -o \
    \( -type d -name "$1" -print \) 2>/dev/null
}

declare -a ENTRY_PATHS=()
[ -d "$HOME/.agents/skills/$NAME" ] && ENTRY_PATHS+=("$HOME/.agents/skills/$NAME")
[ -e "$HOME/.qoder/skills/$NAME" ] && ENTRY_PATHS+=("$HOME/.qoder/skills/$NAME")
for r in "${SEARCH_ROOTS[@]}"; do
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
  for r in "${SEARCH_ROOTS[@]}"; do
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
      echo "指针解析: $ptr → ${found/#$HOME/~}（技能名与真源目录名不同，按名搜不到，靠 install.sh 指回）"
    fi
  else
    UNVERIFIED_PTRS+=("$ptr")
  fi
done

echo "== 物理副本 (${#PHYS[@]} 个) =="
declare -a MATCH=()
for d in "${PHYS[@]}"; do
  v="$(ver "$d")"; [ -n "$v" ] || v="-"
  tag="无 install.sh"
  if [ -f "$d/install.sh" ]; then
    ptr="$(src_ptr "$d")"; pd="${ptr/#$HOME/~}"
    tag="自述真源=${pd:-未声明}"
    [ -n "$ptr" ] && case "$d" in *"$ptr"*) MATCH+=("$d"); tag="$tag ✔自洽" ;; esac
  fi
  printf '  %-56s v=%-7s %s\n' "${d/#$HOME/~}" "$v" "$tag"
done
for l in "${LINKS[@]:-}"; do [ -n "$l" ] && printf '  (软链入口，非独立副本) %s\n' "${l/#$HOME/~}"; done

# ---- 3. 真源判定 ----
echo
echo "== 真源判定 =="
if [ ${#MATCH[@]} -eq 1 ]; then
  SRC="${MATCH[0]}"
  echo "  SOURCE = ${SRC/#$HOME/~}"
elif [ ${#MATCH[@]} -gt 1 ]; then
  echo "  AMBIGUOUS —— ${#MATCH[@]} 份副本的 install.sh 既自称真源又与自身路径自洽（真源被复制过）："
  for m in "${MATCH[@]}"; do echo "    - ${m/#$HOME/~}"; done
  echo "  比对各份 mtime 与内容，取最新者回填其余，再删掉多余的 install.sh 自述。"
  exit 2
elif [ ${#PHYS[@]} -eq 1 ] && [ ${#UNVERIFIED_PTRS[@]} -eq 0 ]; then
  # 只有在没有任何未落实的真源指针时，才允许下「唯一副本」结论
  SRC="${PHYS[0]}"
  echo "  SOURCE = ${SRC/#$HOME/~}  （全场唯一物理副本，且无真源指针指向他处）"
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
    --exclude=.build --exclude=install.sh --exclude=source-inventory.md --exclude=archive)
echo "  （已排除：缓存 __pycache__/.pytest_cache/.build/*.pyc/*.bak* 与两侧互斥件 install.sh/source-inventory.md/archive）"
for f in install.sh source-inventory.md archive; do
  line=""; n=0
  [ -e "$SRC/$f" ] && line="真源有"
  for d in "${PHYS[@]}"; do [ "$d" = "$SRC" ] && continue; [ -e "$d/$f" ] && n=$((n+1)); done
  [ $n -gt 0 ] && line="${line:+$line / }安装位有($n)"
  [ -n "$line" ] && printf '    %-20s %s\n' "$f:" "$line"
done
clean=1; alarm=0
for d in "${PHYS[@]}"; do
  [ "$d" = "$SRC" ] && continue
  out="$(diff -rq "${ex[@]}" "$SRC" "$d" 2>&1)" && { printf '  ok   %s\n' "${d/#$HOME/~}"; continue; }
  # 分三级：内容不同 > 安装位独有（有人直接改了安装位）> 真源独有（工作件未下发，通常可接受）
  cdiffs="$(printf '%s\n' "$out" | grep -c '^Files .* differ$')"
  inst_only="$(only_lines "$out" "$d")"
  src_only="$(only_lines "$out" "$SRC")"
  printf '  DIFF %s\n' "${d/#$HOME/~}"
  clean=0
  if [ "$cdiffs" -gt 0 ]; then
    alarm=1
    echo "    [内容不同 ${cdiffs} 个文件——必须回写真源]"
    printf '%s\n' "$out" | grep '^Files .* differ$' | sed "s|^Files $SRC/||; s| and .*\$||" | sed 's|^|      改过: |' | head -8
  fi
  if [ -n "$inst_only" ]; then
    alarm=1
    echo "    [安装位独有件——有人绕过真源直接改了安装位]"
    printf '%s\n' "$inst_only" | sed 's|^|      |' | head -8
  fi
  if [ -n "$src_only" ]; then
    n_src="$(printf '%s\n' "$src_only" | wc -l | tr -d ' ')"
    echo "    [真源独有 $n_src 项，多为工作草稿/取证件；若含载荷代码则安装位缺件]"
    printf '%s\n' "$src_only" | sed 's|^|      |' | head -6
    [ "$n_src" -gt 6 ] && echo "      …（另 $((n_src-6)) 项）"
  fi
done

if [ $clean -eq 1 ]; then
  echo
  echo "RESULT: 真源唯一、安装位逐字节对齐 —— 只改 ${SRC/#$HOME/~}，改完重跑本脚本。"
  exit 0
fi
echo
if [ $alarm -eq 1 ]; then
  echo "RESULT: 硬漂移（内容不同 / 安装位独有件）。先把最新内容回填 ${SRC/#$HOME/~}，"
  echo "        再由真源同步下去——安装位随时会被 install.sh 覆盖，直接在安装位改等于白改。"
else
  echo "RESULT: 软差异（仅真源独有件未下发）。核一遍真源独有清单：属载荷代码的要补同步，"
  echo "        属工作草稿/取证件的不动它。"
fi
exit 1
