#!/bin/bash
# agent-team · 监督检测环（后台进程版）：lead 写好 CHECK_CMD（固定条件的机械检查），
# 本环每 INTERVAL 秒跑一轮；任一轮非零退出（stdout＝告警文本）→ 写 ALERT_FILE 并立即退出 1
# ——后台任务的完成通知会把告警带回 lead。安静跑满 MAX_ROUNDS → 退出 0（本班干净）。
# 设计依据（PR #76 七轮教训）：检测是固定条件，后台进程零额度、不会像监督 agent 那样死于
# 额度超限（班次五实证）；判断与催办才需要模型 agent——告警 fires 或要催办时再按需起。
# 每轮 CHECK_CMD 自带超时（240 秒；macOS 无 GNU timeout，用后台＋轮询＋击杀实现，
# 并顺带杀直接子进程——套件挂死不会把本环拖死）。
# 用法：supervisor_loop.sh <CHECK_CMD> [INTERVAL秒=180] [MAX_ROUNDS=15] [STOP_FILE] [ALERT_FILE]
#
# 【防休眠（作者 2026-11-29 令：监督进程自己也要管电脑休眠）】开班起**自己的**
# caffeinate -dims（TTL 覆盖整班＋余量），退出（含告警退出／停止文件／INT／TERM／被杀）只收
# 自己记录的这个 PID；绝不用 pkill 按名字清场——别的组件（看门狗、别的班次、人工）各有的
# caffeinate 一律不碰（多后端安全）。本环被 SIGKILL 时 caffeinate 由 TTL 兜底自然过期（防休眠
# 反而多撑一阵，无害）。崩溃残留的 caffeinate：下次开班读状态文件里的 PID，存活且命令行确为
# caffeinate -dims 才 TERM 收掉，否则不动。
set -uo pipefail
CHECK_CMD="${1:?用法：supervisor_loop.sh <CHECK_CMD> [INTERVAL] [MAX_ROUNDS] [STOP_FILE] [ALERT_FILE]}"
INTERVAL="${2:-180}"
MAX_ROUNDS="${3:-15}"
STOP_FILE="${4:-}"
ALERT_FILE="${5:-}"
CAFFEINATE_BIN="/usr/bin/caffeinate"
SP_STATE="${ALERT_FILE:+${ALERT_FILE}.sp}"
SP_STATE="${SP_STATE:-/tmp/agent-team-supervisor.sp}"

# ---------- 防休眠（多后端安全：只认自己状态文件里记录的 PID） ----------
sp_pid=""
sp_release() {  # 只 TERM 自己记录的 PID；别人的 caffeinate 一律不碰
  [ -n "$sp_pid" ] || return 0
  if kill -0 "$sp_pid" 2>/dev/null; then
    kill -TERM "$sp_pid" 2>/dev/null
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$sp_pid" 2>/dev/null || break; sleep 1; done
    kill -0 "$sp_pid" 2>/dev/null && kill -9 "$sp_pid" 2>/dev/null
  fi
  sp_pid=""
}
sp_release_done() { sp_release; rm -f "$SP_STATE"; }
sp_reap_stale() {  # 上班残留：状态文件里有记录、还活着、命令行确为 caffeinate -dims 才收；否则不动
  [ -f "$SP_STATE" ] || return 0
  prev=$(cat "$SP_STATE" 2>/dev/null)
  case "$prev" in ''|*[!0-9]*) rm -f "$SP_STATE"; return 0 ;; esac
  if kill -0 "$prev" 2>/dev/null; then
    cmdline=$(ps -p "$prev" -o command= 2>/dev/null)
    case "$cmdline" in
      *caffeinate\ -dims*) kill -TERM "$prev" 2>/dev/null; echo "  收掉上班残留的 caffeinate（pid ${prev}）" ;;
      *) echo "  上班记录的 pid ${prev} 已被别的进程复用，不碰" ;;
    esac
  fi
  rm -f "$SP_STATE"
}
sp_arm() {  # TTL 覆盖整班（轮数×（间隔＋单轮超时））＋30 分钟余量；被 SIGKILL 时 TTL 兜底
  ttl=$((MAX_ROUNDS * (INTERVAL + 240) + 1800))
  "$CAFFEINATE_BIN" -dims -t "$ttl" >/dev/null 2>&1 &
  sp_pid=$!
  printf '%s' "$sp_pid" > "$SP_STATE"
  echo "  防休眠：本班自己的 caffeinate（pid ${sp_pid}，TTL ${ttl}s）——退出只收这个"
}

sp_reap_stale
sp_arm
trap 'sp_release_done' EXIT
trap 'sp_release_done; exit 130' INT
trap 'sp_release_done; exit 143' TERM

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
