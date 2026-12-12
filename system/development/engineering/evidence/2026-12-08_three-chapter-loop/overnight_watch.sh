#!/usr/bin/env bash
# 通宵后台监听（作者指令：设定好后台监听，持续工作到明早 9 点）
# 职责：①防休眠自愈 ②通道心跳（9223 / bsk / 判词文件）③每小时跑一次交付一致性闸与回归自检
#       ④到 2026-12-09 09:00 自动收尾并写结束标记
# 只读＋追加日志，不写正文、不写 001 canon、不 push、不碰另一席 skills。
export PATH="$HOME/.local/bin:$PATH"
cd /Users/jack/myProject/gpt-novel || exit 1
ROOT=system/development/engineering/evidence/2026-12-08_three-chapter-loop
LOG="$ROOT/overnight-heartbeat.log"
DEADLINE=$(python3 -c "import datetime; print(int(datetime.datetime.fromisoformat('2026-12-09T09:00:00+08:00').timestamp()))")
mkdir -p /tmp/gpt-novel-wait
echo "=== overnight watch start $(date '+%F %T %z') deadline 2026-12-09 09:00 ===" >> "$LOG"

tick=0
while :; do
  NOW=$(date +%s)
  if (( NOW >= DEADLINE )); then
    echo "$(date '+%F %T %z') WATCH_END 到 09:00，后台监听正常收尾" >> "$LOG"
    exit 0
  fi
  tick=$((tick+1))

  # ① 防休眠自愈（caffeinate 覆盖到 9 点；挂了就按剩余秒数重启）
  if ! pgrep -f "caffeinate -dims" >/dev/null 2>&1; then
    REM=$((DEADLINE - NOW + 600))
    nohup caffeinate -dims -t "$REM" >/dev/null 2>&1 &
    echo "$(date '+%F %T %z') caffeinate 重启 -t $REM" >> "$LOG"
  fi

  # ② 通道心跳
  CDP="DOWN"; curl -s --max-time 3 http://127.0.0.1:9223/json/version >/dev/null 2>&1 && CDP="UP"
  BSK="DOWN"; timeout 8 bsk status >/dev/null 2>&1 && BSK="UP"
  DONE=$(ls /tmp/gpt-novel-wait/*.done 2>/dev/null | tr '\n' ',' )
  WCOUT=$(find "$ROOT/rounds/R05/wc-out" -type f 2>/dev/null | wc -l | tr -d ' ')
  echo "$(date '+%F %T %z') tick=$tick cdp=$CDP bsk=$BSK done_markers=[$DONE] wc_out_files=$WCOUT caffeinate=$(pgrep -f 'caffeinate -dims' | head -1)" >> "$LOG"

  # ③ 每 60 tick（约 1 小时）跑一次交付一致性闸 + 三章机检，结果追加日志
  if (( tick % 60 == 0 )); then
    python3 "$ROOT/mechanism/check_ticket_consistency.py" \
      --ticket /tmp/issue105_remote.md --chapters-dir "$ROOT/rounds/R05" \
      --baseline-dir "$ROOT/rounds/R04" --json > /tmp/gpt-novel-watch-gate.json 2>/dev/null
    GRC=$?
    GV=$(python3 -c "import json;print(json.load(open('/tmp/gpt-novel-watch-gate.json')).get('verdict','ERR'))" 2>/dev/null)
    echo "$(date '+%F %T %z') HOURLY_GATE rc=$GRC verdict=$GV" >> "$LOG"
  fi
  sleep 60
done
