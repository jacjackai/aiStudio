#!/bin/bash
# browser-skill 微信快捷登录补丁核验（LEAD/作者裁定口径见 system/seat-operations-manual.md §1）：
# 补丁＝~/.agents/skills/browser-skill/ 的 SKILL.md＋references/help-and-recovery.md 两文件手工改动
# （哈希偏离官方 .bsk-source）。bsk update 会把补丁刷掉——升级后跑本脚本：
#   输出 PATCH MISSING → 两文件被刷回官方版，须重打补丁（改动内容见 handbook §1 行）；
#   输出 PATCH PRESENT → 补丁在位。
# 同时核查 SKILL.md 头部的 bsk 跨席公约警示块（2026-11-15 挂）是否还在。
# 退出码：0＝补丁在位；1＝补丁缺失（须重打）；2＝无法核验（.bsk-source 或文件缺失）。
# 注意：本脚本必须放在 bsk update 会刷掉的范围之外（仓库 system/scripts/），否则与补丁同生共死。
set -uo pipefail
DIR="$HOME/.agents/skills/browser-skill"
SRC="$DIR/.bsk-source"

if [ ! -f "$SRC" ]; then echo "VERIFY FAILED：$SRC 不存在——无法取官方哈希"; exit 2; fi
if [ ! -f "$DIR/SKILL.md" ] || [ ! -f "$DIR/references/help-and-recovery.md" ]; then
  echo "PATCH MISSING：被核验的两个文件本身缺失"; exit 1
fi

missing=0
for f in "SKILL.md" "references/help-and-recovery.md"; do
  official=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["files"][sys.argv[2]])' "$SRC" "$f")
  current=$(shasum -a 256 "$DIR/$f" | cut -d' ' -f1)
  if [ "$current" = "$official" ]; then
    echo "  与官方一致（补丁已被刷掉）：$f"
    missing=1
  else
    echo "  与官方不同（补丁在位）：$f"
  fi
done

if ! head -5 "$DIR/SKILL.md" | grep -q '守护公约'; then
  echo "  警示：SKILL.md 头部的 bsk 跨席公约警示块不见了（2026-11-15 挂的那块）"
  missing=1
fi

if [ "$missing" -ne 0 ]; then
  echo "PATCH MISSING——按 system/seat-operations-manual.md §1 重打补丁与警示块"
  exit 1
fi
echo "PATCH PRESENT——补丁与警示块均在位"
exit 0
