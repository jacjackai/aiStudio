#!/usr/bin/env bash
# R04 后台监听：持续抓取 ChatGPT 会话快照，直到「R04 靶子清单」回复生成完成落盘。
export PATH="$HOME/.local/bin:$PATH"
cd /Users/jack/myProject/gpt-novel || exit 1
OUT=/tmp/gpt-novel-wait
mkdir -p "$OUT"
LOG="$OUT/r04_watch.log"
echo "=== watch start $(date '+%F %T %z') R04 靶子清单 ===" >> "$LOG"

for i in $(seq 1 1200); do
  timeout 40 bsk snapshot --json > "$OUT/r04_latest.json" 2>/dev/null
  STATE=$(python3 -c '
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    t = d.get("text") or d.get("vom") or ""
    stopping = "button \"停止\"" in t
    done = (not stopping) and len(t) > 9000 and ("Q3" in t or "功能性" in t or "何欢" in t or "靶子" in t)
    print("DONE" if done else ("GENERATING" if stopping else "IDLE"))
except Exception:
    print("NO_SNAPSHOT")
' "$OUT/r04_latest.json" 2>/dev/null)
  echo "$(date '+%T') i=$i $STATE bytes=$(wc -c < "$OUT/r04_latest.json" | tr -d ' ')" >> "$LOG"

  if [ "$STATE" = "DONE" ]; then
    python3 -c '
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
open(sys.argv[2], "w", encoding="utf-8").write(d.get("text", ""))
' "$OUT/r04_latest.json" "$OUT/r04_reply.txt" 2>/dev/null
    echo "$(date '+%F %T %z') R04 靶子回复生成完成（需前台人工复核）" > "$OUT/r04_reply.done"
    echo "靶子回复已落盘，监听完成" >> "$LOG"
    exit 0
  fi
  sleep 25
done

echo "$(date '+%F %T %z') TIMEOUT" > "$OUT/r04_reply.timeout"
echo "监听超时退出" >> "$LOG"
exit 1
