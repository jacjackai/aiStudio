#!/bin/bash
# agent-team · 监督检测环（后台进程版）：lead 写好 CHECK_CMD（固定条件的机械检查），
# 本环每 INTERVAL 秒跑一轮；任一轮非零退出（stdout＝告警文本）→ 写 ALERT_FILE 并立即退出 1
# ——后台任务的完成通知会把告警带回 lead。安静跑满 MAX_ROUNDS → 退出 0（本班干净）。
# 设计依据（PR #76 七轮教训）：检测是固定条件，后台进程零额度、不会像监督 agent 那样死于
# 额度超限（班次五实证）；判断与催办才需要模型 agent——告警 fires 或要催办时再按需起。
# 每轮 CHECK_CMD 自带超时（240 秒；macOS 无 GNU timeout，用后台＋轮询＋击杀实现，
# 并顺带杀直接子进程——套件挂死不会把本环拖死）。
# 用法：supervisor_loop.sh <CHECK_CMD> [INTERVAL秒=180] [MAX_ROUNDS=15] [STOP_FILE] [ALERT_FILE]
set -uo pipefail
CHECK_CMD="${1:?用法：supervisor_loop.sh <CHECK_CMD> [INTERVAL] [MAX_ROUNDS] [STOP_FILE] [ALERT_FILE]}"
INTERVAL="${2:-180}"
MAX_ROUNDS="${3:-15}"
STOP_FILE="${4:-}"
ALERT_FILE="${5:-}"

run_check() {  # 跑一轮检查；告警文本写 $round_out，返回 rc（124＝超时击杀）
  round_out="$(mktemp)"
  bash -c "$CHECK_CMD" >"$round_out" 2>&1 &
  local pid=$!
  local waited=0
  while kill -0 "$pid" 2>/dev/null && [ "$waited" -lt 240 ]; do
    sleep 5
    waited=$((waited + 5))
  done
  if kill -0 "$pid" 2>/dev/null; then
    pkill -9 -P "$pid" 2>/dev/null
    kill -9 "$pid" 2>/dev/null
    wait "$pid" 2>/dev/null
    echo "检测命令本身超时（240 秒，已击杀）——被检对象疑似挂死"
    return 124
  fi
  wait "$pid"
  return $?
}

round=0
while [ "$round" -lt "$MAX_ROUNDS" ]; do
  round=$((round + 1))
  if [ -n "$STOP_FILE" ] && [ -e "$STOP_FILE" ]; then echo "收到停止文件，本班干净收班（第 ${round} 轮前）"; exit 0; fi
  round_out=""
  run_check "$?"
  rc=$?
  out="$(cat "$round_out" 2>/dev/null)"
  rm -f "$round_out"
  if [ "$rc" -ne 0 ]; then
    report="监督检测环告警（第 ${round} 轮，$(date '+%H:%M:%S')）：${out:-（无输出，rc=${rc}）}"
    echo "$report"
    [ -n "$ALERT_FILE" ] && printf '%s\n' "$report" > "$ALERT_FILE"
    exit 1
  fi
  echo "第 ${round}/${MAX_ROUNDS} 轮干净（$(date '+%H:%M:%S')）"
  [ "$round" -lt "$MAX_ROUNDS" ] && sleep "$INTERVAL"
done
echo "本班 ${MAX_ROUNDS} 轮全程干净，收班"
exit 0
