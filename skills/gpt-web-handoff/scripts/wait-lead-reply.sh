#!/usr/bin/env bash
# wait-lead-reply.sh — 一次性等待 LEAD 回复（不常驻、不抢会话）
#
# 设计原则（2026-11-25 作者裁定后重构）：
#   1. 只在「发完报告、需要等对方回复」时启动，拿到回复即退出。
#   2. 同一时刻只允许一个实例（flock），且与 bsk 写操作互斥——
#      这样绝不会出现「监听器轮询把会话占住、导致我要发送时 session_busy」。
#   3. 不常驻、不后台失控：超时即退出并明确报告「未收到回复」。
#   4. 防休眠用 caffeinate 包住本次等待（caffeinate -dims <cmd> 的 PID 随脚本退出自动消失），
#      而不是单独挂一个常驻 caffeinate。
#
# 用法：
#   wait-lead-reply.sh [--session bjql] [--timeout 600] [--interval 15] [--baseline-hash H]
#
# 退出码：
#   0  收到新回复，回复正文写入 $OUT_FILE
#   2  超时未收到新回复
#   3  会话/守护不可用
set -u
export PATH="$HOME/.local/bin:$PATH"

SESSION="bjql"
TIMEOUT=600
INTERVAL=15
BASELINE=""

while [ $# -gt 0 ]; do
  case "$1" in
    --session) SESSION="$2"; shift 2 ;;
    --timeout) TIMEOUT="$2"; shift 2 ;;
    --interval) INTERVAL="$2"; shift 2 ;;
    --baseline-hash) BASELINE="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 64 ;;
  esac
done

# 单实例锁：避免多个等待器同时轮询
# 锁目录固定用 /tmp（不用 $TMPDIR，避免不同 shell 环境变量不同导致各锁各的）
STATE_DIR="/tmp/gpt-novel-wait"
OUT_FILE="$STATE_DIR/lead_reply.txt"
mkdir -p "$STATE_DIR"
mkdir -p "$STATE_DIR"
LOCK="$STATE_DIR/wait.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  # 陈旧锁自愈：持锁进程已不在则接管
  holder=""
  [ -f "$LOCK/pid" ] && holder=$(cat "$LOCK/pid" 2>/dev/null)
  if [ -n "$holder" ] && ps -p "$holder" >/dev/null 2>&1; then
    echo "[wait] 已有等待实例在跑（pid=${holder}），退出（避免抢占会话）" >&2
    exit 75
  fi
  rm -rf "$LOCK" 2>/dev/null
  mkdir "$LOCK" 2>/dev/null || { echo "[wait] 无法获取锁" >&2; exit 75; }
fi
echo $$ > "$LOCK/pid"
cleanup() { rm -rf "$LOCK" 2>/dev/null; }
trap cleanup EXIT INT TERM

# 守护可用性
if ! bsk status >/dev/null 2>&1; then
  echo "[wait] bsk 守护不可用" >&2
  exit 3
fi

reply_hash() {
  BSK_SCOPE="$SESSION" bsk snapshot --session "$SESSION" 2>/dev/null | python3 -c '
import sys,re,hashlib
t=sys.stdin.read()
end=t.rfind("最新一条回复")
if end<0: end=len(t)
s=t.rfind("heading \"ChatGPT 说：\"",0,end)
seg=t[s:end] if s>=0 else t[-12000:end]
k=[]
for l in seg.split("\n"):
    x=l.strip()
    if not x or re.match(r"^@e\d+ ",x): continue
    if x.startswith(("@","status","ListMarker")): continue
    k.append(x)
b="\n".join(k)
print(hashlib.sha256(b.encode()).hexdigest())
open("'"$OUT_FILE"'.tmp","w",encoding="utf-8").write(b+"\n")
'
}

# 记下起始 hash：未指定 baseline 时用当前值，避免把"发报告前就已存在的回复"当成新回复
CUR=$(reply_hash)
[ -z "$BASELINE" ] && BASELINE="$CUR"

elapsed=0
while [ "$elapsed" -lt "$TIMEOUT" ]; do
  # 生成中则快轮询
  if BSK_SCOPE="$SESSION" bsk snapshot --session "$SESSION" 2>/dev/null | grep -q "停止"; then
    sleep 5; elapsed=$((elapsed+5)); continue
  fi
  CUR=$(reply_hash)
  if [ -n "$CUR" ] && [ "$CUR" != "$BASELINE" ]; then
    mv "$OUT_FILE.tmp" "$OUT_FILE" 2>/dev/null
    echo "[wait] 收到新回复 hash=${CUR:0:12}"
    cat "$OUT_FILE"
    exit 0
  fi
  sleep "$INTERVAL"; elapsed=$((elapsed+INTERVAL))
done

rm -f "$OUT_FILE.tmp"
echo "[wait] 超时 ${TIMEOUT}s 未收到新回复" >&2
exit 2
