#!/usr/bin/env bash
# gpt_bus_wake.sh — LEAD(ChatGPT 网页席) 唤醒器（会话续用优先）
#
# 2026-11-17 作者两次指正后的定式：
#   1. **连续工作必须在同一个会话内持续**，不能每条消息都新开会话。
#      —— 每次都新开，ChatGPT 就丢掉上下文，反复从零理解，等于把协作降级成
#         「陌生人每次接手」。
#   2. 只有当该会话**上下文真的用完**（出现「聊天上下文已用完」／发送按钮禁用）
#      时，才按定式换一个新会话：点「新聊天」→ 填内容 → 开思考 → 发送；
#      新会话之后**一直用它**，直到它也用完。
#
# 会话选择顺序（seat 文件 = /tmp/knock_seat 或 $KNOCK_SEAT_FILE）：
#   a) --session 指定
#   b) seat 文件里存的会话，且该会话仍活跃、且 composer 可用
#   c) 现有活跃会话中挑一个可用的
#   d) 都没有／都用完 → 新建一个，并把新会话写回 seat 文件
#
# 用法：
#   gpt_bus_wake.sh [--dry-run] [--session ID] [--new] [--max N] [--interval S] <消息文件>
#
# 退出码：0 已投递；5 用尽；1 环境错误；6 用法错
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"
# bash 3.2 + UTF-8：中文字符紧邻 $VAR 会被误读为变量名的一部分（如 $i）→ i））。
export LC_ALL=C

MAX=3
INTERVAL=15
DRY=0
FORCE_NEW=0
SEAT_ARG=""
MSG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1; shift ;;
    --session) SEAT_ARG="$2"; shift 2 ;;
    --new) FORCE_NEW=1; shift ;;
    --max) MAX="$2"; shift 2 ;;
    --interval) INTERVAL="$2"; shift 2 ;;
    -*) echo "未知参数: $1" >&2; exit 6 ;;
    *) MSG="$1"; shift ;;
  esac
done
[ -n "$MSG" ] && [ -f "$MSG" ] || { echo "用法: $0 [--dry-run] [--session ID] [--new] [--max N] [--interval S] <消息文件>" >&2; exit 6; }

if [ "$(grep -c '' "$MSG")" -gt 1 ]; then
  echo "[ERR] 消息文件必须单行（当前 $(grep -c '' "$MSG") 行）" >&2
  exit 6
fi
timeout 25 bsk status >/dev/null 2>&1 || { echo "[ERR] bsk 守护不可用" >&2; exit 1; }

SEAT_FILE="${KNOCK_SEAT_FILE:-/tmp/knock_seat}"
TEXT="$(cat "$MSG")"
echo "[msg] 长度=${#TEXT}"

if [ "$DRY" = "1" ]; then
  echo "[DRY] 环境检查通过，不写不发送。"
  exit 0
fi

# ---------- 基础读页能力 ----------
snap() { timeout 40 bsk snapshot --session "$1" 2>/dev/null; }

read_composer() { # read_composer <session>
  timeout 40 bsk read --session "$1" --selector "div.ProseMirror" \
    --fields-json '[{"key":"text","read":"text"}]' --max-nodes 3 --max-bytes 4000 --json 2>/dev/null \
  | python3 -c "
import json,sys
try: d=json.load(sys.stdin)
except Exception: print(''); raise SystemExit
it=d.get('items') or []
if it:
    v=(it[0].get('values') or {}).get('text')
    print(v if isinstance(v,str) else '')
else:
    print('')
"
}

find_ref() { # find_ref <session> <grep-pattern>
  snap "$1" | grep -E "$2" | grep -oE '@e[0-9]+' | head -1
}

sync_ctx() { # sync_ctx <session> -> 打印 context_id
  timeout 60 bsk cooperate sync --session "$1" 2>/dev/null \
  | python3 -c "import json,sys
try: print(json.load(sys.stdin).get('context_id',''))
except Exception: print('')"
}

click() { # click <session> <context> <ref>
  [ -n "$3" ] || return 1
  timeout 50 bsk step --session "$1" --context "$2" --action click --params "{\"ref\":\"$3\"}" 2>&1 \
    | grep -q '"ok": true'
}

think_state() { # think_state <session>
  local ref; ref=$(find_ref "$1" 'button "思考"')
  [ -n "$ref" ] || { echo "GONE"; return; }
  timeout 40 bsk read --session "$1" --ref "$ref" \
    --fields-json '[{"key":"pressed","read":"attribute","attribute":"aria-pressed"},{"key":"disabled","read":"attribute","attribute":"disabled"}]' \
    --json 2>/dev/null \
  | python3 -c "
import json,sys
try: d=json.load(sys.stdin)
except Exception: print('GONE'); raise SystemExit
it=d.get('items') or []
v=(it[0].get('values') or {}) if it else {}
p=v.get('pressed'); dis=v.get('disabled')
if dis not in (None,'',False,'false'): print('DISABLED')
else: print('ON' if str(p).lower()=='true' else 'OFF')
"
}

# 会话上下文是否已耗尽（页面出现「聊天上下文已用完」）
ctx_exhausted() { # ctx_exhausted <session>
  snap "$1" | grep -q "聊天上下文已用完" && return 0
  return 1
}

# 会话是否正在生成回答（有「停止」按钮＝忙）。
# 忙与耗尽必须区分：忙要等它答完，不是换会话。
session_busy() { # session_busy <session>
  local s; s="$(snap "$1")"
  echo "$s" | grep -q 'button "停止"' && return 0
  return 1
}

# 等会话空闲，最多 <秒>
wait_idle() { # wait_idle <session> <max_sec>
  local sid="$1" max="$2" i=0
  while [ "$i" -lt "$max" ]; do
    session_busy "$sid" || return 0
    sleep 5; i=$((i+5))
  done
  return 1
}

active_sessions() {
  timeout 30 bsk session list --json 2>/dev/null \
  | python3 -c "
import json,sys
try: d=json.load(sys.stdin)
except Exception: print(''); raise SystemExit
print(' '.join(x.get('session_id','') for x in d if x.get('session_id')))
"
}

new_session() {
  timeout 40 bsk session start --json 2>/dev/null \
  | python3 -c "import json,sys; print(json.load(sys.stdin).get('session_id',''))"
}

# ---------- 在指定会话里投递 ----------
deliver() { # deliver <session> <is_new>
  local sid="$1" is_new="$2" ctx head sref ts tref k

  if [ "$is_new" = "1" ]; then
    timeout 50 bsk navigate "https://chatgpt.com/" --session "$sid" >/dev/null 2>&1
    sleep 8
  fi

  # 会话正在生成回答时不能投递（会 fill 失败）——先等，不换会话
  if session_busy "$sid"; then
    echo "  会话正在生成，等待空闲（最多 600s）…"
    if ! wait_idle "$sid" 600; then
      echo "  ! 等待超时，会话仍忙"
      return 3
    fi
    echo "  会话已空闲"
  fi

  ctx=$(sync_ctx "$sid")
  [ -n "$ctx" ] || { echo "  ! cooperate sync 失败"; return 1; }

  # 会话已耗尽 → 交回外层换会话
  if ctx_exhausted "$sid"; then
    echo "  ! 该会话上下文已用完"
    return 2
  fi

  local box; box=$(find_ref "$sid" 'textbox "询问 ChatGPT"')
  [ -n "$box" ] || { echo "  ! 未找到输入框"; return 1; }

  local pf; pf="$(mktemp "${TMPDIR:-/tmp}/wake.XXXXXX")"
  python3 - "$MSG" "$pf" "$box" <<'PYEOF'
import json, sys
msg_path, out, ref = sys.argv[1], sys.argv[2], sys.argv[3]
v = open(msg_path, encoding="utf-8").read().strip()
json.dump({"ref": ref, "value": v}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
PYEOF
  if ! timeout 50 bsk step --session "$sid" --context "$ctx" --action fill --params "$(cat "$pf")" 2>&1 | grep -q '"ok": true'; then
    rm -f "$pf"; echo "  ! fill 失败"; return 1
  fi
  rm -f "$pf"
  sleep 1
  head="$(read_composer "$sid")"
  [ "${#head}" -ge 10 ] || { echo "  ! 填充未落地"; return 1; }
  echo "  fill ok 长度=${#head}"

  # 开思考（未开则不发）
  ts=$(think_state "$sid")
  if [ "$ts" = "OFF" ]; then
    tref=$(find_ref "$sid" 'button "思考"')
    click "$sid" "$ctx" "$tref" && sleep 1
    ts=$(think_state "$sid")
  fi
  if [ "$ts" != "ON" ]; then
    echo "  ! 思考不可用（${ts}）"; return 1
  fi
  echo "  思考=ON"

  # 开思考会改 DOM，context 失效 → 重新 sync 再发（带一次重试）
  ctx=$(sync_ctx "$sid")
  [ -n "$ctx" ] || { echo "  ! 发送前 re-sync 失败"; return 1; }
  for k in 1 2; do
    head="$(read_composer "$sid")"
    [ "${#head}" -ge 10 ] || { echo "  ! 发送前草稿为空"; return 1; }
    sref=$(find_ref "$sid" 'button "发送"')
    if [ -n "$sref" ] && click "$sid" "$ctx" "$sref"; then
      echo "  已点发送（第 ${k} 次）"
      break
    fi
    echo "  发送点击失败，重取 context"
    ctx=$(sync_ctx "$sid"); sleep 1
  done

  for k in 1 2 3 4 5 6 7 8; do
    sleep 2
    if [ -z "$(read_composer "$sid")" ]; then
      echo "  投递确认（composer 已清空，轮次 ${k}）"
      return 0
    fi
  done
  echo "  ! 投递未确认"
  return 1
}

# ---------- 选会话：续用优先 ----------
CANDIDATES=""
[ -n "$SEAT_ARG" ] && CANDIDATES="$SEAT_ARG"
if [ -z "$CANDIDATES" ] && [ -f "$SEAT_FILE" ]; then
  CANDIDATES="$(cat "$SEAT_FILE" 2>/dev/null)"
fi
ACTIVE="$(active_sessions)"

try_order=""
for c in $CANDIDATES; do
  case " $ACTIVE " in *" $c "*) try_order="$try_order $c" ;; esac
done

echo "[sessions] active=$ACTIVE  seat=${CANDIDATES:-none}"

# 先按续用顺序试；忙则等它答完再重试同一会话（不新建）
for sid in $try_order; do
  echo "── 续用会话 $sid ──"
  for round in 1 2 3; do
    deliver "$sid" 0
    rc=$?
    [ $rc -eq 0 ] && { echo "$sid" > "$SEAT_FILE"; echo "[SEAT=$sid] [OK] 已投递（续用同一会话）"; exit 0; }
    if [ $rc -eq 3 ]; then
      echo "  → 会话仍忙，再等一轮（${round}/3）"
      wait_idle "$sid" 300 || true
      continue
    fi
    break
  done
  if [ $rc -eq 2 ]; then
    echo "  → 会话已耗尽，需要新会话"
    break
  fi
  echo "  → 该会话投递失败，尝试下一个"
done

# 续用失败或没有可用会话 → 新建（这是唯一允许新开会话的场景）
tries=0
while [ $tries -lt "$MAX" ]; do
  tries=$((tries+1))
  echo "── 新建会话 attempt ${tries}/${MAX}（仅在续用不可行时）──"
  sid=$(new_session)
  if [ -z "$sid" ]; then echo "  session start 失败"; sleep "$INTERVAL"; continue; fi
  echo "  session=$sid"
  deliver "$sid" 1
  rc=$?
  if [ $rc -eq 0 ]; then
    echo "$sid" > "$SEAT_FILE"
    echo "[SEAT=$sid] [OK] 已投递（新会话，后续持续复用）"
    exit 0
  fi
  timeout 20 bsk session stop "$sid" >/dev/null 2>&1
  [ $tries -lt "$MAX" ] && sleep "$INTERVAL"
done

echo "[FAIL] 未投递（续用与新建均失败）" >&2
exit 5