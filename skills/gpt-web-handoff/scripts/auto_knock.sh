#!/usr/bin/env bash
# auto_knock.sh — 回票后自动敲门（T6 标配，2026-11-27 作者令）
# 恢复梯子：指定会话直投 → frame 恢复重试 → 同会话首页新对话 → 另开专用会话
# 每级显式核验 DELIVERY CONFIRMED；全败 rc=1，并提示改走 ZCode 内置浏览器（SKILL §3.5）
#
# 用法: auto_knock.sh <单行消息文件> <本席专用会话码> [线程URL]
#
# 会话码必须显式给（2026-11-28 修正）：旧版不传时借用 `bsk session list` 的第一个会话——那可能是
#   别的执行席的会话，会被本脚本导航进错线程、最后一级还会把它停掉。跨席铁律：各开专用会话，绝不共享。
# 梯子最后一级同理只「另开」新会话、只清理自己新开的那个，绝不停传入的会话。
# 末级新会话里 LEAD 没有上下文：给了线程URL 就回到该线程，否则落首页新对话——此时消息必须自包含。
#
# rc: 0=已送达（stdout 一行 DELIVERED(...)）   1=全败＝BSK 通道不可用   4=用法错误
set -u
export PATH="$HOME/.local/bin:$PATH"
MSG_FILE="${1:-}"; SESS="${2:-}"; THREAD_URL="${3:-https://chatgpt.com/}"
if [ -z "$MSG_FILE" ] || [ ! -f "$MSG_FILE" ] || [ -z "$SESS" ]; then
  echo "用法: $0 <单行消息文件> <本席专用会话码> [线程URL]（不借用他人会话）" >&2; exit 4
fi
SELF_DIR=$(cd "$(dirname "$0")" && pwd)
NUDGE=""
for c in "$SELF_DIR/../../novel-chapter-collab/scripts/nudge.sh" \
         "$HOME/.agents/skills/novel-chapter-collab/scripts/nudge.sh"; do
  [ -f "$c" ] && { NUDGE=$c; break; }
done
[ -n "$NUDGE" ] || { echo "KNOCK_FAIL: 找不到 nudge.sh" >&2; exit 1; }

try() {  # $1=会话码：同步成功且 nudge 输出含 DELIVERY CONFIRMED 才算送达
  local out
  BSK_SCOPE="$1" bsk cooperate sync --session "$1" >/dev/null 2>&1 || return 1
  out=$(bash "$NUDGE" "$MSG_FILE" "$1" 2>&1)
  grep -q "DELIVERY CONFIRMED" <<< "$out" || return 1
  echo "DELIVERED(session=$1)"
}

try "$SESS" && exit 0
bsk cooperate wait --session "$SESS" >/dev/null 2>&1; sleep 6
try "$SESS" && exit 0
bsk open "https://chatgpt.com/" --session "$SESS" >/dev/null 2>&1; sleep 8
try "$SESS" && exit 0
NEW=$(bsk session start --agent-name "EXEC-ZCode-LEAD线" --project "gpt-novel" 2>/dev/null | tail -1)
if [ -n "$NEW" ]; then
  bsk open "$THREAD_URL" --session "$NEW" >/dev/null 2>&1; sleep 8
  if try "$NEW"; then echo "NEW_SESSION=$NEW"; exit 0; fi
  bsk session stop "$NEW" >/dev/null 2>&1      # 只清理本次自己新开的那个
fi
echo "KNOCK_FAIL: BSK 通道不可用（Chrome 已关／扩展失联／守护异常），四级均未送达。" >&2
echo "下一步＝改走 ZCode 内置浏览器（gpt-web-handoff SKILL §3.5）——不要降级成纯票面，也不要让作者去重开 Chrome。" >&2
exit 1
