#!/usr/bin/env bash
# novel-chapter-collab 技能安装：真源 ~/myProject/gpt-novel/skills/novel-chapter-collab/ → 安装位 ~/.agents/skills/novel-chapter-collab/ + ~/.qoder/skills/novel-chapter-collab/ + Local Agent 运行时 ~/Library/Application Support/office-raccoon/agent/skills/novel-chapter-collab/（同步拷贝；运行时根不存在则跳过，不新建）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="novel-chapter-collab"
# Local Agent（商汤小浣熊）实际加载用户技能的目录——其 agent 日志写明 user skills 根在此
# （2026-11-28 取证；LEAD 裁定纳入安装器，#51 评论 7224944905）。经本安装器写入只是文件级部署，
# 不等于 Local Agent 内「Install from Local」的官方导入验收（席位运维手册 §7.4）。
RACCOON_SKILLS="$HOME/Library/Application Support/office-raccoon/agent/skills"
PAYLOAD="SKILL.md scripts templates"   # 本安装器实际复制的顶层项

# 安装器声明不下发的开发件：技能根下的 install.exclude，每行一个相对路径（# 开头为注释）。
# 仓库与 CI 保留，安装位不放——逐个写明，不按 test_*.py 一刀切（LEAD 2026-11-28 运行时终验，#51 评论 7226130289）。
EXCLUDE=()
if [ -f "$SRC/install.exclude" ]; then
  while IFS= read -r x || [ -n "$x" ]; do
    x="${x%$'\r'}"
    case "$x" in ''|'#'*) continue ;; esac
    EXCLUDE+=("$x")
  done < "$SRC/install.exclude"
fi
is_excluded() {  # $1＝相对技能根目录的完整路径；按完整路径精确匹配
  local e
  for e in "${EXCLUDE[@]:-}"; do if [ "$e" = "$1" ]; then return 0; fi; done
  return 1
}

# ---- 先验真源：下面任何一项不过都整体拒绝，安装位保持原样 ----
head -1 "$SRC/SKILL.md" | grep -q '^---$' || { echo "  FAIL 真源缺 frontmatter → $SRC/SKILL.md（未触碰任何安装位）"; exit 1; }
for item in $PAYLOAD; do
  if [ ! -e "$SRC/$item" ]; then echo "  FAIL 真源缺 ${item} → ${SRC}（未触碰任何安装位）"; exit 1; fi
done
# install.exclude 逐项校验：只接受「载荷目录内、存在的普通文件」的规范相对路径。全部通过之前不碰任何安装位。
#   不是绝对路径；不含 .. 路径段；不含 . 路径段或空路径段（非规范写法会让删除与比对用到两个不同的路径）；
#   在载荷目录内；文件存在且是普通文件；从载荷目录到它的每一级父目录都不是软链（否则删除会落到安装位之外）。
for x in "${EXCLUDE[@]:-}"; do
  why=""
  case "$x" in *[![:space:]]*) ;; *) why="空路径" ;; esac
  if [ -z "$why" ]; then case "$x" in /*) why="绝对路径" ;; esac; fi
  if [ -z "$why" ]; then case "/$x/" in */../*) why="含 .. 路径段" ;; esac; fi
  if [ -z "$why" ]; then case "/$x/" in */./*|*//*) why="非规范路径" ;; esac; fi
  if [ -z "$why" ]; then
    inside=0
    for item in $PAYLOAD; do case "$x" in "$item"|"$item"/*) inside=1 ;; esac; done
    if [ $inside -eq 0 ]; then why="不在载荷目录内"; fi
  fi
  if [ -z "$why" ]; then
    if [ ! -e "$SRC/$x" ]; then why="文件不存在"
    elif [ ! -f "$SRC/$x" ] || [ -L "$SRC/$x" ]; then why="不是普通文件"; fi
  fi
  if [ -z "$why" ]; then
    p="$(dirname "$x")"
    while [ "$p" != "." ]; do
      if [ -L "$SRC/$p" ]; then why="路径经过软链目录"; break; fi
      p="$(dirname "$p")"
    done
  fi
  if [ -n "$why" ]; then echo "  FAIL install.exclude 不合法（${why}）：${x}（未触碰任何安装位）"; exit 1; fi
done

list_files() {  # $1=目录 → 其中全部文件（不含运行期缓存），每行一个相对路径
  (cd "$1" && find . -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -o -type f -not -name .DS_Store -print | sed 's#^\./##') | sort
}

compare_dir() {  # $1=载荷目录（相对技能根）：按完整相对路径逐件比对。不用 diff -x——它只认文件名，会放过别处的同名文件
  local item="$1" f
  while IFS= read -r f; do
    if is_excluded "$item/$f"; then continue; fi
    if [ ! -f "$DST/$item/$f" ] || ! cmp -s "$SRC/$item/$f" "$DST/$item/$f"; then
      echo "  FAIL 漂移 → $DST/$item/$f"; exit 1
    fi
  done < <(list_files "$SRC/$item")
  while IFS= read -r f; do
    if [ ! -e "$SRC/$item/$f" ]; then echo "  FAIL 安装位多出文件 → $DST/$item/$f"; exit 1; fi
  done < <(list_files "$DST/$item")
}

sync_to() {  # $1=安装位目录
  local DST="$1"
  mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  rm -rf "$DST/scripts" "$DST/templates"
  cp -R "$SRC/scripts" "$SRC/templates" "$DST/" || { echo "  FAIL 拷贝失败 → ${DST}（安装位可能留有占着路径的旧件）"; exit 1; }
  find "$DST/scripts" "$DST/templates" -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -exec rm -rf {} + 2>/dev/null || true
  for x in "${EXCLUDE[@]:-}"; do
    rm -f "$DST/$x" 2>/dev/null || true
    # 删了不等于删掉了（权限不足、位置上是目录或软链都会留下）：逐项确认目标路径已不存在，普通文件、目录、悬空软链一并算
    if [ -e "$DST/$x" ] || [ -L "$DST/$x" ]; then echo "  FAIL 声明不下发的文件删不掉、仍在安装位 → $DST/$x"; exit 1; fi
  done
  chmod +x "$DST"/scripts/*.sh "$DST"/scripts/*.py 2>/dev/null || true
  if ! head -1 "$DST/SKILL.md" | grep -q '^---$'; then echo "  FAIL 缺 frontmatter → $DST"; exit 1; fi
  if ! cmp -s "$SRC/SKILL.md" "$DST/SKILL.md"; then echo "  FAIL 漂移 → $DST/SKILL.md"; exit 1; fi
  compare_dir scripts
  compare_dir templates
  echo "  ok  synced → $DST"
}

for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills" "$RACCOON_SKILLS"; do
  # 运行时根不存在＝本机没装 Local Agent：跳过，不替应用新建内部目录
  if [ "$DST_ROOT" = "$RACCOON_SKILLS" ] && [ ! -d "$DST_ROOT" ]; then
    echo "  skip (absent) → $DST_ROOT"; continue
  fi
  sync_to "$DST_ROOT/$NAME"
done
echo "novel-chapter-collab installed（/skills reload 或重启会话后生效）"
