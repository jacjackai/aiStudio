#!/usr/bin/env bash
# skill-edit-sync 技能安装：真源 ~/myProject/gpt-novel/skills/skill-edit-sync/ → 安装位 ~/.agents/skills/skill-edit-sync/ + ~/.qoder/skills/skill-edit-sync/ + Local Agent 运行时 ~/Library/Application Support/office-raccoon/agent/skills/skill-edit-sync/（同步拷贝；运行时根不存在则跳过，不新建）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"; NAME="skill-edit-sync"
# Local Agent（商汤小浣熊）实际加载用户技能的目录（其 agent 日志：user skills 根在此）。
# LEAD 2026-11-28 审 PR #65 裁定纳入：运行时位里那份校验器若停在旧版，安装位治理本身就会版本不一致。
# 经本安装器写入只是文件级部署，不等于 Local Agent 内「Install from Local」的官方导入验收（席位运维手册 §7.4）。
RACCOON_SKILLS="$HOME/Library/Application Support/office-raccoon/agent/skills"

# 安装器声明不下发的开发件：技能根下的 install.exclude，每行一个相对路径（# 开头为注释）。
# 仓库与 CI 保留，安装位不放——逐个写明，不按 test_*.py 一刀切（LEAD 2026-11-28 运行时终验，#51 评论 7226130289）。
EXCLUDE=()
if [ -f "$SRC/install.exclude" ]; then
  while IFS= read -r x; do case "$x" in ''|\#*) ;; *) EXCLUDE+=("$x") ;; esac; done < "$SRC/install.exclude"
fi

# 先验真源，再动任何安装位：真源不合格就整体拒绝，安装位保持原样
head -1 "$SRC/SKILL.md" | grep -q '^---$' || { echo "  FAIL 真源缺 frontmatter → $SRC/SKILL.md（未触碰任何安装位）"; exit 1; }
if [ ! -f "$SRC/scripts/check_skill_copies.sh" ] || [ ! -f "$SRC/scripts/truth_sources.conf" ]; then
  echo "  FAIL 真源缺校验器或登记表 → $SRC/scripts（未触碰任何安装位）"; exit 1; fi
for x in "${EXCLUDE[@]:-}"; do
  if [ -n "$x" ] && [ ! -e "$SRC/$x" ]; then echo "  FAIL install.exclude 指向不存在的文件 $x → $SRC（未触碰任何安装位）"; exit 1; fi
done

sync_to() {  # $1=安装位目录（可以是软链入口：只换里面的载荷，不动软链本身）
  local DST="$1"
  mkdir -p "$DST"
  cp "$SRC/SKILL.md" "$DST/SKILL.md"
  rm -rf "$DST/scripts"
  cp -R "$SRC/scripts" "$DST/"
  find "$DST/scripts" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
  for x in "${EXCLUDE[@]:-}"; do if [ -n "$x" ]; then rm -f "$DST/$x"; fi; done
  chmod +x "$DST"/scripts/*.sh "$DST"/scripts/*.py 2>/dev/null || true
  if ! head -1 "$DST/SKILL.md" | grep -q '^---$'; then echo "  FAIL 缺 frontmatter → $DST"; exit 1; fi
  # 逐件比对：SKILL.md 与 scripts/（此前只比 SKILL.md）；声明不下发的开发件不在比对内
  local ex=( -x __pycache__ )
  for x in "${EXCLUDE[@]:-}"; do if [ -n "$x" ]; then ex+=( -x "$(basename "$x")" ); fi; done
  diff -q "$SRC/SKILL.md" "$DST/SKILL.md" >/dev/null || { echo "  FAIL 漂移 → $DST/SKILL.md"; exit 1; }
  diff -r "${ex[@]}" "$SRC/scripts" "$DST/scripts" >/dev/null || { echo "  FAIL 漂移 → $DST/scripts"; exit 1; }
  echo "  ok  synced → $DST"
}

for DST_ROOT in "$HOME/.agents/skills" "$HOME/.qoder/skills" "$RACCOON_SKILLS"; do
  # 运行时根不存在＝本机没装 Local Agent：跳过，不替应用新建内部目录
  if [ "$DST_ROOT" = "$RACCOON_SKILLS" ] && [ ! -d "$DST_ROOT" ]; then
    echo "  skip (absent) → $DST_ROOT"; continue
  fi
  sync_to "$DST_ROOT/$NAME"
done
echo "skill-edit-sync installed（/skills reload 或重启会话后生效）"
