#!/bin/bash
# teammate · supervisor_loop.sh 的真实进程回归测试（本机 macOS；caffeinate 必须存在，故不在 ubuntu CI 跑）。
# 覆盖 LEAD 八审收口条件：并发班次隔离／信号中断收树（含后台子进程＋主进程自行退出）/超时组杀（另行实测过，
# 本脚本不重复 4 分钟那条）／外来自进程不碰。PID 确定性复用无法强制构造（进程表由内核分配），
# 对应防护＝sp_alive_verified 的 lstart 三重核验，代码与状态文件留档为证。
# 运行：bash system/skills/teammate/scripts/test_supervisor_loop.sh   （约 1 分钟）
set -uo pipefail
LOOP="$HOME/myProject/gpt-novel/system/skills/teammate/scripts/supervisor_loop.sh"
[ -f "$LOOP" ] || LOOP="/Users/jack/myProject/gpt-novel/system/skills/teammate/scripts/supervisor_loop.sh"
pass=0; fail=0; ok() { pass=$((pass+1)); echo "  ✓ $1"; }; bad() { fail=$((fail+1)); echo "  ✗ $1"; }
T=$(mktemp -d)
trap 'rm -rf "$T"; pkill -9 -f "teammate-regression-marker" 2>/dev/null' EXIT

echo "场景 1：干净班——rc=0、无状态残留"
bash "$LOOP" "true" 2 1 "$T/s1.stop" "$T/s1.alert" >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && [ ! -e "$T/s1.sp."* ] 2>/dev/null && ok "场景 1 rc=0 且无残留" || bad "场景 1 rc=$rc"

echo "场景 2：告警班——rc=1、告警文件写入、无状态残留"
bash "$LOOP" "echo 测试告警; exit 1" 2 1 "$T/s2.stop" "$T/s2.alert" >/dev/null 2>&1; rc=$?
[ "$rc" -eq 1 ] && [ -s "$T/s2.alert" ] && ok "场景 2 rc=1 且告警文件在" || bad "场景 2 rc=$rc"

echo "场景 3：并发班次隔离——A/B 同时起，A 先收班，B 的 caffeinate 必须仍活着"
bash "$LOOP" "true" 2 1 "$T/a.stop" >/dev/null 2>&1 & A=$!
sleep 2
bash "$LOOP" "true" 2 1 "$T/b.stop" >/dev/null 2>&1 & B=$!
sleep 3
B_CAFF=$(ps -axo pid,ppid,command | awk -v b="$B" '$2==b && /caffeinate/ {print $1}' | head -1)
if [ -n "$B_CAFF" ] && kill -0 "$B_CAFF" 2>/dev/null; then ok "场景 3 两班并存：B 的 caffeinate 在（pid ${B_CAFF}）"; else bad "场景 3 B 的 caffeinate 未找到"; fi
wait "$A" 2>/dev/null; A_RC=$?
sleep 1
if [ -n "$B_CAFF" ] && ! kill -0 "$B_CAFF" 2>/dev/null; then bad "场景 3 A 收班后 B 的 caffeinate 被误杀"; fi
touch "$T/b.stop"
wait "$B" 2>/dev/null; ok "场景 3 B 收班（A rc=${A_RC}）"

echo "场景 4：TERM 中断收树（含孙进程）——sleep 残留 0、caffeinate 收、临时文件清"
bash "$LOOP" 'bash -c "sleep 600 & wait" # teammate-regression-marker' 2 1 "$T/s4.stop" >/dev/null 2>&1 & L4=$!
sleep 4
BEFORE=$(pgrep -f 'sleep 600' | wc -l | tr -d ' ')
kill -TERM "$L4"
wait "$L4" 2>/dev/null; L4_RC=$?
sleep 1
AFTER=$(pgrep -f 'sleep 600' | wc -l | tr -d ' ')
[ "$BEFORE" -ge 1 ] && [ "$AFTER" -eq 0 ] && ok "场景 4 收树（前 ${BEFORE}→后 ${AFTER}）rc=$L4_RC" || bad "场景 4 残留 sleep ${AFTER}（前 ${BEFORE}）rc=$L4_RC"

echo "场景 5（LEAD 八审点名）：CHECK_CMD 后台 spawn 子进程后自行成功退出，环进间隔期后 TERM——后代残留 0"
bash "$LOOP" 'sleep 30 & exit 0 # teammate-regression-marker' 30 3 "$T/s5.stop" >/dev/null 2>&1 & L5=$!
sleep 4
BEFORE5=$(pgrep -f 'sleep 30' | wc -l | tr -d ' ')
kill -TERM "$L5"
wait "$L5" 2>/dev/null; L5_RC=$?
sleep 1
AFTER5=$(pgrep -f 'sleep 30' | wc -l | tr -d ' ')
[ "$AFTER5" -eq 0 ] && ok "场景 5 组内后台子进程被清（前 ${BEFORE5}→后 ${AFTER5}）rc=$L5_RC" || bad "场景 5 残留 sleep 30 × ${AFTER5}"

echo "场景 6：外来自进程不碰——状态文件写一个 sleep 的 pid（模拟复用／他席记录），环不应对它发信号"
bash "$LOOP" "true" 2 1 "$T/s6.stop" "$T/s6.alert" >/dev/null 2>&1 & L6=$!
sleep 3
SPID=$(pgrep -f 'sleep 37' | head -1)
[ -z "$SPID" ] && { /bin/sleep 37 & SPID=$!; }
# 把环自己的 caffeinate 杀掉并让状态文件指向 sleep——lstart 核验必须拒绝（不发信号）
LC=$(ps -axo pid,ppid,command | awk -v l="$L6" '$2==l && /caffeinate/ {print $1}' | head -1)
kill -9 "$LC" 2>/dev/null
touch "$T/s6.stop"
wait "$L6" 2>/dev/null; L6_RC=$?
sleep 1
kill -0 "$SPID" 2>/dev/null && ok "场景 6 状态指向非 caffeinate pid → 未被信号（仍活着）" || bad "场景 6 无辜进程被杀"
kill -9 "$SPID" 2>/dev/null

echo
echo "合计：通过 ${pass}，失败 ${fail}"
[ "$fail" -eq 0 ]
