#!/usr/bin/env bash
# knock_retry.sh — 敲门韧性循环（2026-11-11 r 序连滚实战定式固化）
#
# 背景：复用会话的敲门循环必败——sleep 间隔＞bsk 会话 5 分钟闲置线，首轮失败
# 后会话即死、后续全空转（r22 实测 8 连败）；且用户真实操作浏览器期间 fill
# 必败（焦点被夺）。本脚本每轮新建会话（start→navigate 首页→nudge→败则
# stop），间隔等待，直到 DELIVERY CONFIRMED 或尝试用尽。
#
# 用法：knock_retry.sh <消息文件> [最大尝试=8] [间隔秒=75] [起始页=https://chatgpt.com/]
# 输出：成功时末行 DELIVERY CONFIRMED，并把存活会话短码写入 $KNOCK_SEAT_FILE
#       （默认 /tmp/knock_seat）；失败（用尽）rc 5。
# 注意：首页发消息即成为新会话；现役写手会话 URL 由调用方决策（新聊天＝首页，
#       续会话＝navigate 到 /c/<id> 后仍用本脚本，只改起始页参数）。
set -uo pipefail
MSG="${1:?用法: knock_retry.sh <消息文件> [最大尝试=8] [间隔秒=75] [起始页]}"
MAX="${2:-8}"
INTERVAL="${3:-75}"
START_URL="${4:-https://chatgpt.com/}"
SEAT_OUT="${KNOCK_SEAT_FILE:-/tmp/knock_seat}"

for i in $(seq 1 "$MAX"); do
  NEW=$(bsk session start --json 2>/dev/null | python3 -c "import json,sys; print(json.load(sys.stdin).get('session_id',''))")
  if [ -z "$NEW" ]; then echo "attempt $i $(date +%H:%M:%S): session start 失败"; sleep "$INTERVAL"; continue; fi
  bsk navigate "$START_URL" --session "$NEW" > /dev/null 2>&1
  sleep 10
  OUT=$(bash "$(dirname "$0")/nudge.sh" "$MSG" "$NEW" 2>&1 | tail -1)
  echo "attempt $i $(date +%H:%M:%S) [$NEW]: $OUT"
  if echo "$OUT" | grep -q "DELIVERY CONFIRMED"; then
    echo "$NEW" > "$SEAT_OUT"
    echo "SEAT=$NEW" ; exit 0
  fi
  bsk session stop "$NEW" > /dev/null 2>&1
  [ "$i" -lt "$MAX" ] && sleep "$INTERVAL"
done
echo "用尽 $MAX 次尝试，敲门未成功" >&2
exit 5
