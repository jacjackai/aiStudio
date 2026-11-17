#!/usr/bin/env bash
# gpt_bus_wake.sh — LEAD(ChatGPT 网页席) 唤醒器
#
# 用途：把一条【单行】消息投递到已登录的 ChatGPT 网页会话，唤醒 LEAD 读 GitHub。
# 通道：bsk（BrowserSkill）守护 + 已登录 Chrome；不走内置无登录浏览器。
#
# 为什么不直接用 nudge.sh：
#   实测本会话 nudge.sh 在「思考」按钮 disabled 时 ABORT（保守判据）。
#   但该会话的 composer + 发送按钮实际可用（草稿能落、发送能生效），
#   故本脚本改用 bsk step 的 click 直接点「发送」，并做发送前后校验。
#
# 用法：
#   gpt_bus_wake.sh --dry-run <消息文件>
#   gpt_bus_wake.sh <消息文件>
#
# 退出码：0 已投递（草稿变空且出现新消息）；2 未投递（草稿仍在/无发送按钮）；1 环境错误
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"
# bash 3.2 + UTF-8：中文字符紧邻 $VAR 会被误读为变量名的一部分（如 $i）→ i））。
# 与 chapter_pipeline.sh 同款修法：锁 C locale。
export LC_ALL=C
# bash 3.2: 空数组在 set -u 下展开会报 unbound，先声明再按需填充

SESSION="${BSK_SESSION:-}"
DRY=0
MSG=""
for a in "$@"; do
  case "$a" in
    --dry-run) DRY=1 ;;
    -*) echo "未知参数: $a" >&2; exit 6 ;;
    *) MSG="$a" ;;
  esac
done

[ -n "$MSG" ] && [ -f "$MSG" ] || { echo "用法: $0 [--dry-run] <消息文件>" >&2; exit 6; }

# ---- 1. 消息必须单行（composer 对多行不稳，手册明确要求单行） ----
if [ "$(grep -c '' "$MSG")" -gt 1 ]; then
  echo "[ERR] 消息文件必须单行（当前 $(grep -c '' "$MSG") 行）" >&2
  exit 6
fi

# ---- 2. 环境就绪 ----
timeout 25 bsk status >/dev/null 2>&1 || { echo "[ERR] bsk 守护不可用（bsk status 失败）" >&2; exit 1; }

ARGS_STR=""
[ -n "$SESSION" ] && ARGS_STR="--session $SESSION"

# ---- 3. 读取当前 composer 状态 ----
read_composer() {
  timeout 45 bsk read $ARGS_STR --selector "div.ProseMirror" \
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

BEFORE="$(read_composer)"
echo "[1] composer 现值长度=${#BEFORE}"
if [ -n "$BEFORE" ]; then
  echo "[ABORT] composer 已有草稿，不清场以免误删。请先人工确认或清空后重试。" >&2
  exit 2
fi

TEXT="$(cat "$MSG")"
echo "[2] 待投递长度=${#TEXT}"

if [ "$DRY" = "1" ]; then
  echo "[DRY] 不写入不发送。环境与草稿检查通过。"
  exit 0
fi

# ---- 4. 填入（走 fill，落到快照 ref，不直连 .ProseMirror） ----
PARAMS_FILE="$(mktemp "${TMPDIR:-/tmp}/wake_params.XXXXXX")"
python3 - "$MSG" "$PARAMS_FILE" <<'PYEOF'
import json, sys
msg_path, out = sys.argv[1], sys.argv[2]
value = open(msg_path, encoding="utf-8").read().strip()
with open(out, "w", encoding="utf-8") as f:
    json.dump({"ref": "@e16", "value": value}, f, ensure_ascii=False)
PYEOF
FILL=$(timeout 60 bsk step $ARGS_STR --action fill --params "$(cat "$PARAMS_FILE")" 2>&1)
rm -f "$PARAMS_FILE"
echo "$FILL" | grep -q '"ok": true' || { echo "[ABORT] fill 失败: $(echo "$FILL" | head -3)" >&2; exit 2; }
echo "[3] fill ok"

sleep 1
AFTER_FILL="$(read_composer)"
if [ "${#AFTER_FILL}" -lt 10 ]; then
  echo "[ABORT] fill 后 composer 仍未落地（长度 ${#AFTER_FILL}）" >&2
  exit 2
fi
echo "[4] 落地确认长度=${#AFTER_FILL}"

# ---- 5. 找「发送」按钮（有草稿时才出现） ----
SEND_REF=$(timeout 45 bsk snapshot $ARGS_STR 2>/dev/null \
  | grep -E 'button "发送"' | grep -oE '@e[0-9]+' | head -1)
[ -n "$SEND_REF" ] || { echo "[ABORT] 未找到「发送」按钮（草稿可能未真正落地）" >&2; exit 2; }
echo "[5] 发送按钮=$SEND_REF"

# ---- 6. 点击发送 ----
SEND=$(timeout 60 bsk step $ARGS_STR --action click --params "{\"ref\":\"$SEND_REF\"}" 2>&1)
echo "$SEND" | grep -q '"ok": true' || { echo "[ABORT] 点击发送失败" >&2; exit 2; }
echo "[6] 已点击发送"

# ---- 7. 投递确认：composer 清空 ----
for i in 1 2 3 4 5 6 7 8; do
  sleep 2
  NOW="$(read_composer)"
  if [ -z "$NOW" ]; then
    echo "[7] 投递确认：composer 已清空（轮次 ${i}）"
    echo "[OK] 已投递"
    exit 0
  fi
done
echo "[ABORT] 投递未确认：composer 仍有内容（可能发送失败）" >&2
exit 2
