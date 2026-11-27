#!/usr/bin/env bash
# knock_and_verify.sh — nudge 投递包装：核验交付字样，失败必然炸出非零退出码
#
# 起因（2026-11-28 半天零进展事故）：调用链把 nudge 输出接 `| tail`，ABORT 非零
# 退出码被吞、后续基线推进/看门狗重启照常执行＝提案未送达而全程静默。本包装使
# 「投递未确认」必然表现为非零退出，调用方在 rc!=0 时不得继续任何后续动作。
#
# 用法: knock_and_verify.sh <单行消息文件> <session短码> [nudge额外参数...]
#   例: knock_and_verify.sh /tmp/knock.txt qhvs
#       knock_and_verify.sh /tmp/knock.txt qhvs --force
# 退出码: 0=DELIVERY CONFIRMED
#         3=ABORT（stderr 打印 nudge 的 ABORT 行；线程劣化时走「新聊天」重开流程再投）
#         4=无确认且无 ABORT（未知态，一律当作未送达）
#         5=找不到 nudge.sh
set -u
[ $# -ge 2 ] || { echo "用法: $0 <单行消息文件> <session短码> [nudge额外参数...]" >&2; exit 4; }
MSG=$1; SESS=$2; shift 2
SELF_DIR=$(cd "$(dirname "$0")" && pwd)
NUDGE=""
for c in "$SELF_DIR/../../novel-chapter-collab/scripts/nudge.sh" \
         "$HOME/.agents/skills/novel-chapter-collab/scripts/nudge.sh" \
         "$HOME/.qoder/skills/novel-chapter-collab/scripts/nudge.sh"; do
  [ -f "$c" ] && { NUDGE=$c; break; }
done
[ -n "$NUDGE" ] || { echo "KNOCK_VERIFY_FAIL: 找不到 nudge.sh" >&2; exit 5; }
OUT=$(bash "$NUDGE" "$MSG" "$SESS" "$@" 2>&1)
rc=$?
printf '%s\n' "$OUT"
if printf '%s' "$OUT" | grep -q "DELIVERY CONFIRMED"; then
  exit 0
fi
abort_line=$(printf '%s' "$OUT" | grep -m1 "ABORT" || true)
if [ -n "$abort_line" ]; then
  echo "KNOCK_VERIFY_FAIL: $abort_line" >&2
  exit 3
fi
echo "KNOCK_VERIFY_FAIL: 无 DELIVERY CONFIRMED 且无 ABORT（未知态，禁止当作已送达）" >&2
exit 4
