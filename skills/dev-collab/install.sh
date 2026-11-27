#!/usr/bin/env bash
# dev-collab 技能安装：真源 ~/myProject/gpt-novel/skills/dev-collab/ → 安装位 ~/.agents/skills/dev-collab/ + ~/.qoder/skills/dev-collab/（同步拷贝；未声明 Local Agent 运行时位，不新增）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="dev-collab"
# 载荷：SKILL.md、references/、scripts/ 与随技能一起下发的取证档 source-inventory.md
PAYLOAD=(SKILL.md references scripts source-inventory.md)
# 安装位里必须保留的个人配置：本机 launchd 配置，不入库（74a176c），清旧件时不得删除
# （LEAD 2026-11-28 审 PR #65；scripts/scheduler/install_wake_scheduler.sh 从安装位读它）
KEEP=(scripts/scheduler/com.jack.nue-wake-watchdog.plist)

# 先验真源，再动任何安装位：真源不合格就整体拒绝，安装位保持原样
head -1 "$SRC/SKILL.md" | grep -q '^---$' || { echo "  FAIL 真源缺 frontmatter → $SRC/SKILL.md（未触碰任何安装位）"; exit 1; }
for item in "${PAYLOAD[@]}"; do
  if [ ! -e "$SRC/$item" ]; then echo "  FAIL 真源缺 $item → ${SRC}（未触碰任何安装位）"; exit 1; fi
done

sync_to() {  # $1=安装位目录
  local DST="$1" item f rel keep k
  mkdir -p "$DST"
  for item in "${PAYLOAD[@]}"; do
    if [ -d "$SRC/$item" ]; then
      # 逐件覆盖真源有的文件；真源已没有的旧件清掉，但登记保留的个人配置不动
      while IFS= read -r f; do
        f="${f#./}"; mkdir -p "$DST/$item/$(dirname "$f")"; cp "$SRC/$item/$f" "$DST/$item/$f"
      done < <(cd "$SRC/$item" && find . -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -o -type f -not -name .DS_Store -print)
      while IFS= read -r f; do
        f="${f#./}"; rel="$item/$f"
        if [ -e "$SRC/$item/$f" ]; then continue; fi
        keep=0; for k in "${KEEP[@]:-}"; do if [ "$k" = "$rel" ]; then keep=1; fi; done
        if [ $keep -eq 1 ]; then continue; fi
        rm -f "$DST/$rel"; echo "    清旧件 → $rel"
      done < <(cd "$DST/$item" && find . -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -o -type f -not -name .DS_Store -print)
    else
      cp "$SRC/$item" "$DST/$item"
    fi
  done
  find "$DST" -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -exec rm -rf {} + 2>/dev/null || true
  chmod +x "$DST"/scripts/*.py "$DST"/scripts/*.sh 2>/dev/null || true
  # 逐件比对；运行期缓存与登记保留的个人配置不在比对内
  local ex=( -x __pycache__ -x .pytest_cache -x .DS_Store )
  for k in "${KEEP[@]:-}"; do if [ -n "$k" ]; then ex+=( -x "$(basename "$k")" ); fi; done
  if ! head -1 "$DST/SKILL.md" | grep -q '^---$'; then echo "  FAIL 缺 frontmatter → $DST"; exit 1; fi
  for item in "${PAYLOAD[@]}"; do
    diff -r "${ex[@]}" "$SRC/$item" "$DST/$item" >/dev/null || { echo "  FAIL 漂移 → $DST/$item"; exit 1; }
  done
  echo "  ok  synced → $DST"
}

for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills"; do
  sync_to "$DST_ROOT/$NAME"
done
echo "dev-collab installed（/skills reload 或重启会话后生效）"
