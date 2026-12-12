#!/usr/bin/env bash
# R05 后台监听：抓取 ChatGPT 会话快照，等独立判词生成完成后落盘。
# 判据：①「停止」按钮消失（生成结束）②快照文本长度相对基线显著增长（新回复落地）
# 基线在脚本启动时取一次，避免把本席自己的敲门消息误判成判词。
export PATH="$HOME/.local/bin:$PATH"
cd /Users/jack/myProject/gpt-novel || exit 1
OUT=/tmp/gpt-novel-wait
mkdir -p "$OUT"
LOG="$OUT/r05_watch.log"
LATEST="$OUT/r05_latest.json"
echo "=== watch start $(date '+%F %T %z') R05 独立判词 ===" >> "$LOG"

timeout 40 bsk snapshot --json > "$LATEST" 2>/dev/null
BASE=$(python3 -c '
import json,sys
try:
    d=json.load(open(sys.argv[1],encoding="utf-8")); t=d.get("text") or d.get("vom") or ""
    print(len(t))
except Exception: print(0)
' "$LATEST" 2>/dev/null)
echo "$(date '+%T') baseline_text_len=$BASE" >> "$LOG"

for i in $(seq 1 1400); do
  timeout 40 bsk snapshot --json > "$LATEST" 2>/dev/null
  STATE=$(python3 -c '
import json,sys
try:
    d=json.load(open(sys.argv[1],encoding="utf-8")); t=d.get("text") or d.get("vom") or ""
    base=int(sys.argv[2])
    stopping="button \"停止\"" in t or "停止生成" in t
    grown=len(t) >= base + 700
    print("DONE" if (not stopping and grown) else ("GENERATING" if stopping else "IDLE"))
except Exception: print("NO_SNAPSHOT")
' "$LATEST" "$BASE" 2>/dev/null)
  echo "$(date '+%T') i=$i $STATE bytes=$(wc -c < "$LATEST" | tr -d ' ')" >> "$LOG"

  if [ "$STATE" = "DONE" ]; then
    python3 -c '
import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
open(sys.argv[2],"w",encoding="utf-8").write(d.get("text") or d.get("vom") or "")
' "$LATEST" "$OUT/r05_reply.txt" 2>/dev/null
    echo "$(date '+%F %T %z') R05 判词生成完成（需前台回原文复核）" > "$OUT/r05_reply.done"
    echo "判词已落盘，监听完成" >> "$LOG"
    exit 0
  fi
  sleep 25
done
echo "$(date '+%F %T %z') TIMEOUT" > "$OUT/r05_reply.timeout"
echo "监听超时退出" >> "$LOG"
exit 1
