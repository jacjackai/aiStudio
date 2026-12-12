#!/usr/bin/env bash
# #107 分歧裁定：后台监听（显式 session，避免多 scope 隐式会话歧义）
export PATH="$HOME/.local/bin:$PATH"
cd /Users/jack/myProject/gpt-novel || exit 1
SID="${1:-zezn}"
OUT=/tmp/gpt-novel-wait
mkdir -p "$OUT"
LOG="$OUT/r06_divergence_watch.log"
LATEST="$OUT/r06_divergence_latest.json"
echo "=== watch start $(date '+%F %T %z') #107 session=$SID ===" >> "$LOG"
timeout 40 bsk snapshot --session "$SID" --json > "$LATEST" 2>/dev/null
BASE=$(python3 -c '
import json,sys
try:
 d=json.load(open(sys.argv[1],encoding="utf-8")); print(len(d.get("text") or d.get("vom") or ""))
except Exception: print(0)
' "$LATEST" 2>/dev/null)
echo "$(date '+%T') baseline=$BASE" >> "$LOG"
for i in $(seq 1 1400); do
  timeout 40 bsk snapshot --session "$SID" --json > "$LATEST" 2>/dev/null
  STATE=$(python3 -c '
import json,sys
try:
 d=json.load(open(sys.argv[1],encoding="utf-8")); t=d.get("text") or d.get("vom") or ""
 base=int(sys.argv[2]); stopping="button \"停止\"" in t or "停止生成" in t
 print("DONE" if (not stopping and len(t)>=base+700) else ("GENERATING" if stopping else "IDLE"))
except Exception: print("NO_SNAPSHOT")
' "$LATEST" "$BASE" 2>/dev/null)
  echo "$(date '+%T') i=$i $STATE bytes=$(wc -c < "$LATEST" | tr -d ' ')" >> "$LOG"
  if [ "$STATE" = "DONE" ]; then
    python3 -c '
import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
open(sys.argv[2],"w",encoding="utf-8").write(d.get("text") or d.get("vom") or "")
' "$LATEST" "$OUT/r06_divergence_reply.txt"
    echo "$(date '+%F %T %z') #107 裁定回复生成完成（需前台回原文复核）" > "$OUT/r06_divergence_reply.done"
    exit 0
  fi
  sleep 25
done
echo "$(date '+%F %T %z') TIMEOUT" > "$OUT/r06_divergence_reply.timeout"
exit 1
