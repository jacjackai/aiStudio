#!/bin/bash
# agent-team · 监督检测环（后台进程版）：lead 写好 CHECK_CMD（固定条件的机械检查），
# 本环每 INTERVAL 秒跑一轮；任一轮非零退出（stdout＝告警文本）→ 写 ALERT_FILE 并立即退出 1
# ——后台任务的完成通知会把告警带回 lead。安静跑满 MAX_ROUNDS → 退出 0（本班干净）。
# 设计依据（PR #76 七轮教训）：检测是固定条件，后台进程零额度、不会像监督 agent 那样死于
# 额度超限（班次五实证）；判断与催办才需要模型 agent——告警 fires 或要催办时再按需起。
#
# 【生命周期安全（GPT 七审 teammate 意见 1—3，2026-11-29）】
# ① 状态文件按实例隔离（含 shell PID）：两个活跃班次互不共享，谁也不会误杀谁的 caffeinate；
# ② 每次发信号（TERM／KILL）前都重核进程身份（命令行必须仍是本模块记录的那只 caffeinate）——
#    PID 相同不等于还是原来的进程；身份不符（疑似复用）不发信号、只如实提示；
# ③ CHECK_CMD 以独立进程组运行（set -m）：超时／INT／TERM 都按组击杀（含孙进程），
#    临时输出文件一并清理——「杀掉检查命令的 shell」不等于「检查任务已全部停止」。
# 崩溃残留的 caffeinate 不再自动收：由 TTL 兜底自然过期（多后端安全的最保守形态）。
# 用法：supervisor_loop.sh <CHECK_CMD> [INTERVAL秒=180] [MAX_ROUNDS=15] [STOP_FILE] [ALERT_FILE]
#
# 【防休眠（作者 2026-11-29 令）】开班起自己的 caffeinate -dims（TTL 覆盖整班＋余量），
# 退出只收自己记录的这个 PID；绝不 pkill 按名字清场——别的组件各有的 caffeinate 一律不碰。
set -uo pipefail
set -m   # 后台任务独立进程组：超时与信号按组击杀（含孙进程）
CHECK_CMD="${1:?用法：supervisor_loop.sh <CHECK_CMD> [INTERVAL] [MAX_ROUNDS] [STOP_FILE] [ALERT_FILE]}"
INTERVAL="${2:-180}"
MAX_ROUNDS="${3:-15}"
STOP_FILE="${4:-}"
ALERT_FILE="${5:-}"
CAFFEINATE_BIN="/usr/bin/caffeinate"
SP_STATE="${ALERT_FILE:+${ALERT_FILE}.sp.$$}"
SP_STATE="${SP_STATE:-/tmp/teammate-supervisor.$$.sp}"

sp_pid=""; sp_identity=""; sp_lstart=""; sp_cleaned=0
check_pid=""; check_group=""; round_out=""

sp_alive_verified() {  # pid 存活＋命令行仍是 caffeinate -dims＋启动时刻与记录一致（每次发信号前重核）。
  # 只比对命令行前缀挡不住「同命令行的另一只 caffeinate 复用了 PID」——lstart（进程启动时刻）才是
  # 能区分实例的身份（LEAD 八审 1：PID 相同不等于还是原来的进程）。
  kill -0 "$1" 2>/dev/null || return 1
  local cl ls
  cl=$(ps -p "$1" -o command= 2>/dev/null) || return 1
  case "$cl" in "$CAFFEINATE_BIN"\ -dims*) ;; *) return 1 ;; esac
  ls=$(ps -p "$1" -o lstart= 2>/dev/null) || return 1
  [ -n "$sp_lstart" ] && [ "$ls" = "$sp_lstart" ]
}
sp_signal_own() {  # 每次发信号前都经 sp_alive_verified 重核（PID＋命令行＋lstart 三重）
  local sig="$1"
  sp_alive_verified "$sp_pid" || return 0
  kill -"$sig" "$sp_pid" 2>/dev/null
  [ "$sig" = "TERM" ] || return 0
  local i; for i in 1 2 3 4 5 6 7 8 9 10; do sp_alive_verified "$sp_pid" || return 0; sleep 1; done
  sp_alive_verified "$sp_pid" && kill -9 "$sp_pid" 2>/dev/null
  return 0
}
sp_kill_check_tree() {  # 按组击杀检查任务；清理依据＝进程组，不看主进程是否还活着
  #（LEAD 八审 2：CHECK_CMD 启动后台子进程后自行退出时，主进程没了、组内后代还在——
  #  只看 check_pid 会整段跳过清理。组空时信号返回 ESRCH，无害。）
  [ -n "$check_group" ] || return 0
  kill -TERM -- -"$check_group" 2>/dev/null
  sleep 2
  kill -9 -- -"$check_group" 2>/dev/null
  [ -n "$round_out" ] && rm -f "$round_out"
  check_pid=""; check_group=""
}
sp_cleanup() {
  [ "$sp_cleaned" -eq 0 ] || return 0
  sp_cleaned=1
  sp_kill_check_tree
  [ -n "$sp_pid" ] && sp_signal_own TERM
  [ -n "$sp_pid" ] && sp_alive_verified "$sp_pid" && sp_signal_own KILL
  rm -f "$SP_STATE"
}
trap sp_cleanup EXIT
trap 'sp_cleanup; exit 130' INT
trap 'sp_cleanup; exit 143' TERM

sp_arm() {  # TTL 覆盖整班（轮数×（间隔＋单轮超时））＋30 分钟余量；被 SIGKILL 时 TTL 兜底
  local ttl=$((MAX_ROUNDS * (INTERVAL + 240) + 1800))
  "$CAFFEINATE_BIN" -dims -t "$ttl" >/dev/null 2>&1 &
  sp_pid=$!
  sp_identity=$(ps -p "$sp_pid" -o command= 2>/dev/null)
  sp_lstart=$(ps -p "$sp_pid" -o lstart= 2>/dev/null)
  printf 'pid=%s\nidentity=%s\nlstart=%s\n' "$sp_pid" "$sp_identity" "$sp_lstart" > "$SP_STATE"
  echo "  防休眠：本班自己的 caffeinate（pid ${sp_pid}，TTL ${ttl}s，身份已记录）——退出只收这个"
}
sp_arm

run_check() {  # 独立进程组跑一轮检查；告警文本写 $round_out，返回 rc（124＝超时按组击杀）
  round_out="$(mktemp)"
  bash -c "$CHECK_CMD" >"$round_out" 2>&1 &
  check_pid=$!
  check_group="$check_pid"   # set -m：后台任务自带进程组，组号＝其 PID
  local waited=0
  while kill -0 "$check_pid" 2>/dev/null && [ "$waited" -lt 240 ]; do
    sleep 5
    waited=$((waited + 5))
  done
  if kill -0 "$check_pid" 2>/dev/null; then
    kill -TERM -- -"$check_group" 2>/dev/null
    sleep 2
    kill -9 -- -"$check_group" 2>/dev/null
    wait "$check_pid" 2>/dev/null
    echo "检测命令本身超时（240 秒，已按进程组击杀，含孙进程）——被检对象疑似挂死"
    check_pid=""
    return 124
  fi
  wait "$check_pid" 2>/dev/null
  local rc=$?
  # 主进程退了不等于后代退了（CHECK_CMD 可后台 spawn 后正常退出，LEAD 八审 2 实证）：
  # 按组清扫一遍——组空时信号返回 ESRCH，无害
  kill -TERM -- -"$check_group" 2>/dev/null
  sleep 1
  kill -9 -- -"$check_group" 2>/dev/null
  check_pid=""; check_group=""
  return $rc
}

round=0
while [ "$round" -lt "$MAX_ROUNDS" ]; do
  round=$((round + 1))
  if [ -n "$STOP_FILE" ] && [ -e "$STOP_FILE" ]; then echo "收到停止文件，本班干净收班（第 ${round} 轮前）"; exit 0; fi
  run_check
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
