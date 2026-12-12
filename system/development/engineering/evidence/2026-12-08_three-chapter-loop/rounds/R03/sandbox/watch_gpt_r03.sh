#!/usr/bin/env bash
# R03 后台监听：持续抓取 ChatGPT 会话快照（session bobt），直到 R03 判词生成完成落盘。
# 用途：通宵 loop 的「设定好后台监听，持续工作」基础设施；前台可随时读 latest.json 人工复核。
export PATH="$HOME/.local/bin:$PATH"
cd /Users/jack/myProject/gpt-novel || exit 1
OUT=/tmp/gpt-novel-wait
mkdir -p "$OUT"
LOG="$OUT/r03_watch.log"
echo "=== watch start $(date '+%F %T %z') session=bobt ticket=103 ===" >> "$LOG"

for i in $(seq 1 1200); do
  timeout 40 bsk snapshot --json > "$OUT/r03_latest.json" 2>/dev/null
  STATE=$(python3 -c '
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    t = d.get("text") or d.get("vom") or ""
    stopping = "button \"停止\"" in t
    done = (not stopping) and len(t) > 5000 and ("最终裁定" in t or "HOLD" in t)
    print("DONE" if done else ("GENERATING" if stopping else "IDLE"))
except Exception:
    print("NO_SNAPSHOT")
' "$OUT/r03_latest.json" 2>/dev/null)
  echo "$(date '+%T') i=$i $STATE bytes=$(wc -c < "$OUT/r03_latest.json" | tr -d ' ')" >> "$LOG"

  if [ "$STATE" = "DONE" ]; then
    python3 -c '
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
open(sys.argv[2], "w", encoding="utf-8").write(d.get("text", ""))
' "$OUT/r03_latest.json" "$OUT/r03_reply.txt" 2>/dev/null
    echo "$(date '+%F %T %z') 判词生成完成（自动标记，仍需前台人工复核）" > "$OUT/r03_reply.done"
    echo "判词已落盘，监听完成" >> "$LOG"
    exit 0
  fi
  sleep 25
done

echo "$(date '+%F %T %z') TIMEOUT" > "$OUT/r03_reply.timeout"
echo "监听超时退出" >> "$LOG"
exit 1
