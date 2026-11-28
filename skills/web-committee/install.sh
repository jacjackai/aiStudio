#!/usr/bin/env bash
# web-committee 技能安装：真源 ~/myProject/gpt-novel/skills/web-committee/ → 安装位 ~/.agents/skills/web-committee/ + ~/.qoder/skills/web-committee/
# 2026-11-29 从安装位收进仓库：作者裁定「只要仓库有用就都进来」，LEAD 预审见 issue #51 评论 7242316413；
# 来源与入库依据见 docs/skill-migrations/used-skills-2026-11-29.md。
# 只写 .agents 与 .qoder 两处；不探测、不声明 Local Agent 运行时位。
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="web-committee"
PAYLOAD=(SKILL.md scripts)   # 技能根下全部要下发的顶层条目
KEEP=(scripts/cdp_compat.py.bak_pre_sync scripts/web_committee.py.bak_prose_20261001 scripts/web_committee.py.bak-grokpaywall-20260912-071230)   # 登记保留的安装位文件（路径相对技能根）：清旧件时不动、比对时不计
# 技能根下不在 PAYLOAD 里的条目（运行产物目录、指向本机配置的符号链接等）不是载荷：安装器不写、不删、不比对。

# 先验真源，再动任何安装位：真源不合格就整体拒绝，安装位保持原样
head -1 "$SRC/SKILL.md" | grep -q '^---$' || { echo "  FAIL 真源缺 frontmatter → $SRC/SKILL.md（未触碰任何安装位）"; exit 1; }
for item in "${PAYLOAD[@]}"; do
  if [ ! -e "$SRC/$item" ]; then echo "  FAIL 真源缺 $item → ${SRC}（未触碰任何安装位）"; exit 1; fi
done
for k in "${KEEP[@]:-}"; do
  [ -n "$k" ] || continue   # KEEP 为空时展开成一个空串，不是条目
  case "$k" in /*|..|../*|*/..|*/../*) echo "  FAIL KEEP 条目不合法 → ${k}（未触碰任何安装位）"; exit 1 ;; esac
done

sync_to() {  # 安装位目录由参数给出
  local DST="$1" item f rel keep k
  mkdir -p "$DST"
  for item in "${PAYLOAD[@]}"; do
    if [ -d "$SRC/$item" ]; then
      # 逐件覆盖真源有的文件；真源已没有的旧件清掉，但登记保留的文件不动。
      # 用 cp -p 保留 mode：可执行位与真源一致，不给别的文件加执行位（来源里只有本来就可执行的文件带 x）
      while IFS= read -r f; do
        f="${f#./}"; mkdir -p "$DST/$item/$(dirname "$f")"; cp -p "$SRC/$item/$f" "$DST/$item/$f"
      done < <(cd "$SRC/$item" && find . -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -o -type f -not -name .DS_Store -print)
      while IFS= read -r f; do
        f="${f#./}"; rel="$item/$f"
        if [ -e "$SRC/$item/$f" ]; then continue; fi
        keep=0; for k in "${KEEP[@]:-}"; do if [ "$k" = "$rel" ]; then keep=1; fi; done
        if [ $keep -eq 1 ]; then continue; fi
        rm -f "$DST/$rel"; echo "    清旧件 → $rel"
      done < <(cd "$DST/$item" && find . -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -o -type f -not -name .DS_Store -print)
    else
      cp -p "$SRC/$item" "$DST/$item"
    fi
  done
  find "$DST" -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -exec rm -rf {} + 2>/dev/null || true
  if ! head -1 "$DST/SKILL.md" | grep -q '^---$'; then echo "  FAIL 缺 frontmatter → $DST"; exit 1; fi
  # 逐件比对：按整相对路径逐文件 cmp（不按文件名排除，别处的同名文件照常比对）；
  # 运行期缓存与登记保留的文件不在比对内；可执行位也必须与真源一致
  for item in "${PAYLOAD[@]}"; do
    if [ -d "$SRC/$item" ]; then
      while IFS= read -r f; do
        f="${f#./}"; rel="$item/$f"
        for k in "${KEEP[@]:-}"; do if [ "$k" = "$rel" ]; then continue 2; fi; done
        cmp -s "$SRC/$item/$f" "$DST/$item/$f" || { echo "  FAIL 漂移 → $DST/$item/$f"; exit 1; }
        if [ -x "$SRC/$item/$f" ] && [ ! -x "$DST/$item/$f" ]; then echo "  FAIL 可执行位丢失 → $DST/$item/$f"; exit 1; fi
        if [ ! -x "$SRC/$item/$f" ] && [ -x "$DST/$item/$f" ]; then echo "  FAIL 多出可执行位 → $DST/$item/$f"; exit 1; fi
      done < <(cd "$SRC/$item" && find . -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -o -type f -not -name .DS_Store -print)
    else
      cmp -s "$SRC/$item" "$DST/$item" || { echo "  FAIL 漂移 → $DST/$item"; exit 1; }
      if [ -x "$SRC/$item" ] && [ ! -x "$DST/$item" ]; then echo "  FAIL 可执行位丢失 → $DST/$item"; exit 1; fi
      if [ ! -x "$SRC/$item" ] && [ -x "$DST/$item" ]; then echo "  FAIL 多出可执行位 → $DST/$item"; exit 1; fi
    fi
  done
  echo "  ok  synced → $DST"
}

for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills"; do
  sync_to "$DST_ROOT/$NAME"
done
echo "web-committee installed（/skills reload 或重启会话后生效）"
