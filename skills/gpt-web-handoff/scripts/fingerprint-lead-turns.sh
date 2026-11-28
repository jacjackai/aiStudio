#!/usr/bin/env bash
# fingerprint-lead-turns.sh — 记录/比对 LEAD 会话的「最后一轮」指纹
#
# 用途（对应 gpt-web-handoff §2.5「插入前扫描」）：
#   用户可能在协作中途亲自插话，导致 GPT 产生我未见过的新断言。
#   这个脚本把「我上次离开时会话最后几轮的指纹」记下来；
#   下次动手前再跑一次，指纹不一致就说明中间有人插过话，必须先看增量。
#
# 用法：
#   # 离开时（收尾后）记录基线
#   fingerprint-lead-turns.sh --session bjql --save
#
#   # 回来动手前比对
#   fingerprint-lead-turns.sh --session bjql --check
#     rc=0  一致，可安全继续
#     rc=1  不一致，打印差异（新增的用户/助手轮次），必须先阅读
#     rc=3  会话不可用 / 无基线
#
# 指纹口径：最后 TAIL 轮的可读文本（含「你说：」与「ChatGPT 说：」两侧），
# 因此用户自己插的话也会改变指纹——这正是我们要抓的。
set -u
# 白名单校验依赖 case 的字符范围匹配，而它受 locale 字符排序影响。
# 要把 session id 严格限定为 ASCII（A-Z a-z 0-9 _ -），就不能依赖运行环境的 locale，
# 必须在脚本开头固定 C locale。
export LC_ALL=C
export PATH="$HOME/.local/bin:$PATH"

SESSION="bjql"
TAIL=6
MODE="check"
STATE_DIR="/tmp/gpt-novel-wait"

while [ $# -gt 0 ]; do
  case "$1" in
    --session) SESSION="$2"; shift 2 ;;
    --save) MODE="save"; shift ;;
    --check) MODE="check"; shift ;;
    --tail) TAIL="$2"; shift 2 ;;
    *) echo "unknown arg: $1" >&2; exit 64 ;;
  esac
done

mkdir -p "$STATE_DIR"

# --session 是外部输入，直接拼进路径会让 "/" ".." 等字符把状态文件写到预期目录之外。
# 只接受 BSK session id 实际使用的字符集；不合规直接报错退出，
# 【不做字符替换】——替换会让不同 session 映射到同一文件，反而制造串档。
case "$SESSION" in
  ''|*[!A-Za-z0-9_-]*)
    echo "[fp] 非法 session id: '$SESSION'（只允许 A-Z a-z 0-9 _ -）" >&2
    exit 64
    ;;
esac
if [ "${#SESSION}" -gt 64 ]; then
  echo "[fp] session id 过长（>64）" >&2
  exit 64
fi

# 按 session 隔离状态文件：不同会话绝不能共用基线，
# 否则会用 A 会话的指纹去校验 B 会话，产生错误的"一致/不一致"判定。
FP_FILE="$STATE_DIR/last_fingerprint.${SESSION}.txt"
FP_TEXT="$STATE_DIR/last_fingerprint_text.${SESSION}.txt"
DIFF_FILE="$STATE_DIR/fingerprint_diff.${SESSION}.txt"

if ! bsk status >/dev/null 2>&1; then
  echo "[fp] bsk 守护不可用" >&2
  exit 3
fi

# 提取最后 TAIL 轮（用户 + 助手），去掉 ref 噪声，得到稳定文本
extract_tail() {
  BSK_SCOPE="$SESSION" bsk snapshot --session "$SESSION" 2>/dev/null | python3 -c '
import sys, re, hashlib
tail = int(sys.argv[1])
t = sys.stdin.read()
# 会话主体：从「对话」region 开始
i = t.find("region \"对话\"")
body = t[i:] if i >= 0 else t
# 轮次锚点：heading "你说：" / heading "ChatGPT 说："
marks = [(m.start(), m.group(1)) for m in re.finditer(r"heading \"(你说：|ChatGPT 说：)\"", body)]
if not marks:
    print("EMPTY")
    sys.exit(0)
start = marks[max(0, len(marks) - tail)][0]
seg = body[start:]
keep = []
for line in seg.split("\n"):
    s = line.strip()
    if not s or re.match(r"^@e\d+ ", s):
        continue
    if s.startswith(("@", "status", "ListMarker", "sectionheader")):
        continue
    keep.append(s)
text = "\n".join(keep)
print(hashlib.sha256(text.encode()).hexdigest())
print(text)
' "$TAIL"
}

OUT=$(extract_tail)
CUR_HASH=$(printf '%s\n' "$OUT" | head -1)
CUR_TEXT=$(printf '%s\n' "$OUT" | tail -n +2)

if [ "$CUR_HASH" = "EMPTY" ] || [ -z "$CUR_HASH" ]; then
  echo "[fp] 无法读取会话轮次" >&2
  exit 3
fi

if [ "$MODE" = "save" ]; then
  printf '%s\n' "$CUR_HASH" > "$FP_FILE"
  printf '%s\n' "$CUR_TEXT" > "$FP_TEXT"
  echo "[fp] 已记录基线 hash=${CUR_HASH:0:12}（tail=${TAIL}）"
  exit 0
fi

# check
if [ ! -f "$FP_FILE" ]; then
  echo "[fp] 无基线（先跑一次 --save）；本次按不一致处理" >&2
  printf '%s\n' "$CUR_TEXT" > "$DIFF_FILE"
  exit 3
fi

BASE_HASH=$(cat "$FP_FILE" 2>/dev/null)
if [ "$CUR_HASH" = "$BASE_HASH" ]; then
  echo "[fp] 一致 hash=${CUR_HASH:0:12}，可安全继续"
  exit 0
fi

echo "[fp] ⚠️ 不一致：基线=${BASE_HASH:0:12} 当前=${CUR_HASH:0:12}"
echo "[fp] 说明我离开期间会话有变化（用户插话或 LEAD 追加断言）"

# 真正的增量：把旧文本与当前文本做 diff，只输出变化部分
if [ -f "$FP_TEXT" ]; then
  printf '%s\n' "$CUR_TEXT" > "$STATE_DIR/.cur.$$.txt"
  # diff 退出码必须区分：0=无差异 1=有差异 >1=执行错误。
  # 不区分的话，diff 自身出错会被当成"正常增量"报出去。
  diff -u "$FP_TEXT" "$STATE_DIR/.cur.$$.txt" > "$DIFF_FILE" 2>"$STATE_DIR/.differr.$$.txt"
  DIFF_RC=$?
  if [ "$DIFF_RC" -gt 1 ]; then
    echo "[fp] diff 执行错误（rc=${DIFF_RC}），不能据此报告增量：" >&2
    cat "$STATE_DIR/.differr.$$.txt" >&2 2>/dev/null
    rm -f "$STATE_DIR/.cur.$$.txt" "$STATE_DIR/.differr.$$.txt" "$DIFF_FILE"
    echo "[fp] 已清除不可信的增量文件；请检查文件权限或磁盘状态" >&2
    exit 3
  fi
  rm -f "$STATE_DIR/.differr.$$.txt"
  if [ "$DIFF_RC" -eq 0 ]; then
    echo "[fp] 文本逐字相同但哈希不同（理论不应发生），已写全量到 $DIFF_FILE"
    printf '%s\n' "$CUR_TEXT" > "$DIFF_FILE"
  fi
  rm -f "$STATE_DIR/.cur.$$.txt"
  echo "[fp] 增量（+ 为新增，- 为消失）已写入 $DIFF_FILE"
  echo "----- 增量开始 -----"
  grep -E '^[+-]' "$DIFF_FILE" | grep -vE '^(\+\+\+|---)' | head -60
  echo "----- 增量结束 -----"
else
  echo "[fp] 无旧文本可比（仅保存了 hash），下面是当前尾部全文；"
  echo "[fp] 建议今后用 --save 保存文本以便下次出真增量"
  printf '%s\n' "$CUR_TEXT" > "$DIFF_FILE"
  echo "----- 当前尾部（最后 $TAIL 轮）-----"
  printf '%s\n' "$CUR_TEXT"
fi
exit 1
