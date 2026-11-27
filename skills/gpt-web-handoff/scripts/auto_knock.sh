#!/usr/bin/env bash
# auto_knock.sh — 回票后自动敲门（T6 标配，2026-11-27 作者令）
# 恢复梯子：当前会话直投 → frame恢复重试 → 同会话首页新对话 → 会话重启+首页
# 每级显式核验 DELIVERY CONFIRMED；全败 rc=1 交人工
# 用法: auto_knock.sh <单行消息文件> [初始会话码]
MSG_FILE="$1"; SESS="${2:-}"
export PATH="$HOME/.local/bin:$PATH"
NUDGE="$HOME/.agents/skills/novel-chapter-collab/scripts/nudge.sh"
[ -n "$SESS" ] || SESS=$(bsk session list 2>/dev/null | awk 'NR==1{print $1}')
try() { # $1=session
  BSK_SCOPE="$1" bsk cooperate sync --session "$1" >/dev/null 2>&1 || return 1
  out=$(bash "$NUDGE" "$MSG_FILE" "$1" 2>&1)
  echo "$out" | grep -q "DELIVERY CONFIRMED" && { echo "DELIVERED(session=$1)"; return 0; }
  return 1
}
[ -n "$SESS" ] && try "$SESS" && exit 0
bsk cooperate wait --session "$SESS" >/dev/null 2>&1; sleep 6
try "$SESS" && exit 0
bsk open "https://chatgpt.com/" --session "$SESS" >/dev/null 2>&1; sleep 8
try "$SESS" && exit 0
bsk session stop "$SESS" >/dev/null 2>&1; sleep 3
NEW=$(bsk session start --agent-name "EXEC-ZCode-LEAD线" --project "gpt-novel" 2>/dev/null | tail -1)
bsk open "https://chatgpt.com/" --session "$NEW" >/dev/null 2>&1; sleep 8
try "$NEW" && { echo "DELIVERED(restart=$NEW)"; exit 0; }
echo "ALL_FAILED — 浏览器层疑似僵死，需人工介入"; exit 1
