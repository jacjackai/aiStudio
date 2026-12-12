#!/usr/bin/env bash
# GLM 机制风险检查回复监听（票 #108 优先序③，非小说评分）
export PATH="$HOME/.local/bin:$PATH"
SID="${1:-wyjb}"
OUT=/tmp/gpt-novel-wait
mkdir -p "$OUT"
LOG="$OUT/glm_mechanism_watch.log"
LATEST="$OUT/glm_mechanism_latest.json"
echo "=== watch start $(date '+%F %T %z') GLM mechanism-risk session=$SID ===" >> "$LOG"
timeout 40 bsk snapshot --session "$SID" --json > "$LATEST" 2>/dev/null
BASE=$(python3 -c '
import json,sys
try:
 d=json.load(open(sys.argv[1],encoding="utf-8")); print(len(d.get("text") or ""))
except Exception: print(0)
' "$LATEST" 2>/dev/null)
echo "$(date '+%T') baseline=$BASE" >> "$LOG"
for i in $(seq 1 60); do
  timeout 40 bsk snapshot --session "$SID" --json > "$LATEST" 2>/dev/null
  STATE=$(python3 -c '
import json,sys
try:
 d=json.load(open(sys.argv[1],encoding="utf-8")); t=d.get("text") or ""
 base=int(sys.argv[2]); stopping="停止" in t
 print("DONE" if (not stopping and len(t)>=base+400) else ("GENERATING" if stopping else "IDLE"))
except Exception: print("NO_SNAPSHOT")
' "$LATEST" "$BASE" 2>/dev/null)
  echo "$(date '+%T') i=$i $STATE bytes=$(wc -c < "$LATEST" | tr -d ' ')" >> "$LOG"
  if [ "$STATE" = "DONE" ]; then
    python3 -c '
import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
open(sys.argv[2],"w",encoding="utf-8").write(d.get("text") or "")
' "$LATEST" "$OUT/glm_mechanism_reply.txt"
    echo "$(date '+%F %T %z') GLM 机制风险回复生成完成（需前台回原文复核）" > "$OUT/glm_mechanism_reply.done"
    exit 0
  fi
  sleep 20
done
echo "$(date '+%F %T %z') TIMEOUT" > "$OUT/glm_mechanism_reply.timeout"
exit 1
