#!/usr/bin/env bash
# #109 裁定：一次性后台等待器（发完报告才启动，拿到回复立即退出）
# 遵守 gpt-web-handoff 铁律 R1/R2/R6：先发后等、一次性、baseline 防误报。
export PATH="$HOME/.local/bin:$PATH"
cd /Users/jack/myProject/gpt-novel || exit 1
SID="${1:-lsax}"
SCOPE="${2:-wb-r07-109}"
OUT=/tmp/gpt-novel-wait
mkdir -p "$OUT"
LOG="$OUT/issue109_watch.log"
LATEST="$OUT/issue109_latest.json"
echo "=== watch start $(date '+%F %T %z') #109 session=$SID scope=$SCOPE ===" >> "$LOG"
BSK_SCOPE="$SCOPE" timeout 40 bsk snapshot --session "$SID" --json > "$LATEST" 2>/dev/null
BASE=$(python3 -c '
import json,sys
try:
 d=json.load(open(sys.argv[1],encoding="utf-8")); print(len(d.get("text") or d.get("vom") or d.get("observation",{}).get("text","") or ""))
except Exception: print(0)
' "$LATEST" 2>/dev/null)
echo "$(date '+%T') baseline=$BASE" >> "$LOG"
for i in $(seq 1 1200); do
  BSK_SCOPE="$SCOPE" timeout 40 bsk snapshot --session "$SID" --json > "$LATEST" 2>/dev/null
  STATE=$(python3 -c '
import json,sys
try:
 d=json.load(open(sys.argv[1],encoding="utf-8")); t=d.get("text") or d.get("vom") or d.get("observation",{}).get("text","") or ""
 base=int(sys.argv[2]); stopping="button \"停止\"" in t or "停止生成" in t
 print("DONE" if (not stopping and len(t)>=base+700) else ("GENERATING" if stopping else "IDLE"))
except Exception: print("NO_SNAPSHOT")
' "$LATEST" "$BASE" 2>/dev/null)
  echo "$(date '+%T') i=$i $STATE bytes=$(wc -c < "$LATEST" | tr -d ' ')" >> "$LOG"
  if [ "$STATE" = "DONE" ]; then
    python3 -c '
import json,sys
d=json.load(open(sys.argv[1],encoding="utf-8"))
open(sys.argv[2],"w",encoding="utf-8").write(d.get("text") or d.get("vom") or d.get("observation",{}).get("text","") or "")
' "$LATEST" "$OUT/issue109_reply.txt"
    echo "$(date '+%F %T %z') #109 裁定回复生成完成（需前台回原文复核 DELIVERY CONFIRMED）" > "$OUT/issue109_reply.done"
    exit 0
  fi
  sleep 25
done
echo "$(date '+%F %T %z') TIMEOUT" > "$OUT/issue109_reply.timeout"
exit 1
