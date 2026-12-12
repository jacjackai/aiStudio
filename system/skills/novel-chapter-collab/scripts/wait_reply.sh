#!/usr/bin/env bash
# 回帖监听：只看 GitHub 有没有对席的合格回帖；通道死活是 probe_seat.sh 的事，送达是 nudge.sh 的事。
# 用法: wait_reply.sh <issue号> [--slot 秒=300] [--slots 次=1] [--since ISO8601] [--session bsk短码]
#                  [--claim] [--reknock] [--reknock-msg 文件] | wait_reply.sh --self-test
#   最小单位 slot＝一个检查窗口，默认 5 分钟（2026-11-07 作者口径：这类协作等待 5 分钟足够，15 分钟太长）。
#   到期打印 SLOT_TIMEOUT 检查点，再进下一格。格宽只决定检查点与探针节奏；格内每 ≤15 秒查一次 GitHub，
#   合格回帖命中即退出，不受格宽影响。总预算＝slot×slots。--session 会让每格到期顺带跑一次
#   probe_seat.sh，把「通道活/死、是否在生成」写进检查点；探针只做提示，回帖仍以 GitHub 为准。
#
#   --claim（2026-11-08 教训：写手席口头确认留在页面、GitHub 无承接，监听空转 37 分钟）：
#     合格回帖＝评论正文含机读承接标记（默认 ｜CLAIM / ｜DONE，COLLAB §3.1 格式；CLAIM_MARK 可换正则）。
#     只有口头确认/普通评论 → 打 NON_CLAIM_REPLY 继续等，不算命中；对席把已贴评论「编辑成」CLAIM
#   --claim 加固（2026-11-28，#51 P3 判词：非锚定子串匹配会把引用/模板/他席转述误判为承接）：
#     ①CLAIM/DONE 一律锚定行首且带席位标记：默认 ^\[chatgpt\]｜(CLAIM|DONE)（COLLAB §3.1 格式；CLAIM_MARK 仍可换）
#     ②自席识别改「正文首行席位标记」：^\[<tag>\] 提取 tag，与 SELF_TAG（默认 [qoder]）比对；
#       不再只认 startswith([qoder])——同账号下 [zcode]/[chatgpt] 等他席标记不再被误判
#     ③无席位标记的评论不参与自席排除，也不会命中锚定 CLAIM（双保险）
#     也算命中（EDIT 路径天然覆盖：updated_at > since 即重查正文）。
#
#   --reknock（须配 --session）：某格到期无合格回帖时按探针分诊，把关上三层在此串起来（送达→承接→补敲）：
#     通道活着但没在生成 → 自动经 nudge.sh 补一敲（内置催办文案，--reknock-msg 可换），预算默认 1 次
#       （REKNOCK_MAX 可调）；补敲走了 nudge 全套自测与投递确认；
#     正在生成 → REKNOCK_SKIP reason=writer-generating（人家在干活，不打扰）；
#     通道已死（耗尽横幅/思考禁用）→ 立即 rc 5（监听等不动死通道，席位须迁移会话）；
#     不可达（bsk 会话空闲自停是常态）→ REKNOCK_SKIP reason=probe-unreachable，继续等；
#       「自停后自动重建通道」是席位层动作（session start＋导航），本脚本不越权，检查点信号就是给席位读的。
#     预算耗尽收尾：补敲已发过且末次探针「活着但没在生成」仍无合格承接 → rc 5（判定卡死，需人工）；
#       其余（写手席在生成／通道不可达）→ 照旧 rc 2。
# 兼容旧写法：wait_reply.sh <issue> <秒> [since] —— 按该秒数作总预算，窗口仍切成 ≤5 分钟一格。
# rc: 0=合格回帖 2=全部格子到期仍未回帖 4=参数错 5=通道死/补敲失败/补敲后仍卡死（需席位或人工介入）
# 说明: 两席共用一个 GitHub 账号，靠正文首个标记分席；默认跳过 [qoder] 开头的自席评论。
#       gh 的 comments[].id 是 GraphQL 节点串，不是 REST 数字 id，不能互比；一律按 createdAt/updatedAt 比较。
#       对席可能「修订自己已贴过的那条」而不是新发一条，只看新增会永远等不到。
#       已知边界：已修（2026-11-09）——fetch_all_comments 分页取全，超 100 条不再漏；仍须配合 --since 过滤历史。
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

repo="${GH_REPO:-jacjackai/gpt-novel}"
self_tag="${SELF_TAG:-[qoder]}"
claim_mark="${CLAIM_MARK:-^\\[chatgpt\\]｜(CLAIM|DONE)}"
need=0; reknock_on=0; reknock_msg_file=""
issue=""; slot=300; slots=1; since=""; total=""; bsess=""
HIT_JSON=""; SEEN_JSON=""; PROBE_LAST=""; P_ALIVE=unknown; P_GEN=unknown

# --self-test 可出现在任意位置；剥离后纯本地跑，不碰 gh、不碰页面。
# 注意 bash 逐块读脚本：self_test 的「调用」在全部函数定义之后（文件尾 gh 段前），此处只做剥离。
self_mode=0
rest=()
for a in "$@"; do
  case "$a" in --self-test) self_mode=1 ;; *) rest+=("$a") ;; esac
done

if [ "$self_mode" = 0 ]; then
  set -- ${rest[@]+"${rest[@]}"}
  usage() { echo "用法: wait_reply.sh <issue号> [--slot 秒=300] [--slots 次=1] [--since ISO8601] [--session bsk短码] [--claim] [--reknock] [--reknock-msg 文件] | wait_reply.sh --self-test" >&2; exit 4; }

  [ $# -ge 1 ] || usage
issue="$1"; shift
if [ $# -ge 1 ] && [[ "$1" =~ ^[0-9]+$ ]]; then total="$1"; shift; fi
if [ $# -ge 1 ] && [[ "$1" != --* ]]; then since="$1"; shift; fi
while [ $# -gt 0 ]; do
  case "$1" in
    --slot) slot="${2:-}"; shift 2 || usage ;;
    --slots) slots="${2:-}"; shift 2 || usage ;;
    --since) since="${2:-}"; shift 2 || usage ;;
    --session) bsess="${2:-}"; shift 2 || usage ;;
    --claim) need=1; shift ;;
    --reknock) reknock_on=1; shift ;;
    --reknock-msg) reknock_msg_file="${2:-}"; shift 2 || usage ;;
    *) usage ;;
  esac
done
[[ "$slot" =~ ^[0-9]+$ && "$slots" =~ ^[0-9]+$ && "$slot" -gt 0 && "$slots" -gt 0 ]] || usage
if [ "$reknock_on" = 1 ]; then
  [ -n "$bsess" ] || { echo "参数错：--reknock 需要配 --session（补敲要经 nudge 走通道）" >&2; exit 4; }
  [ -z "$reknock_msg_file" ] || [ -f "$reknock_msg_file" ] || { echo "参数错：--reknock-msg 文件不存在: $reknock_msg_file" >&2; exit 4; }
fi
fi   # self_mode=0（正常解析段止）

scan_comments() {  # $1=comments json $2=since；置 HIT_JSON（合格回帖）/ SEEN_JSON（最新对席动静，仅诊断用）
  # 2026-11-28 加固：自席识别＝正文首行席位标记（^\[tag\]），非 startswith 前缀；
  #               CLAIM/DONE＝锚定行首＋席位标记的机读格式，引用/模板/转述中的标记不再命中
  HIT_JSON=""; SEEN_JSON=""
  local raw
  raw="$(printf '%s' "$1" | jq -c --arg t "$2" --arg self "$self_tag" --argjson need "$need" --arg mark "$claim_mark" '
    def seat_tag:
      (.body | capture("\\[(?<tag>[^\\]\\n]{1,24})\\]").tag) // "";
    [ .[]
      | (seat_tag) as $tag
      | select($tag != "") 
      | select(("[" + $tag + "]") != $self)
      | (if .created_at > $t then {kind:"NEW", ts:.created_at, c:.} else empty end),
        (if (.created_at <= $t) and (.updated_at > $t) and (.updated_at != .created_at) then {kind:"EDIT", ts:.updated_at, c:.} else empty end) ]
    | sort_by(.ts)
    | { hit: ([ .[] | select(if $need == 1 then ((.c.body | split("\n")) | any(test($mark))) else true end) ] | first // null),
        seen: ([ .[] | {kind: .kind, ts: .ts, author: .c.user.login,
                        head: (.c.body | gsub("\\n"; " ") | gsub("\\r"; " ") | .[0:80])} ] | last // null) }')" || return 1
  HIT_JSON="$(printf '%s' "$raw" | jq -c '.hit // empty' 2>/dev/null)" || return 1
  SEEN_JSON="$(printf '%s' "$raw" | jq -c '.seen // empty' 2>/dev/null)" || return 1
  return 0
}

print_reply() {
  printf '%s' "$HIT_JSON" | jq -r '"REPLY kind=\(.kind) node=\(.c.id) author=\(.c.user.login) created=\(.c.created_at) changed=\(.ts)\n\(.c.body)"'
}

reknock_default_msg() {
  printf '[自动催办] 请读 issue #%s 的章节任务并回应：先在 issue #%s 回一条机读 CLAIM（格式 [chatgpt]｜CLAIM 任务号｜写集一行）再动笔写作；页面里的口头确认不算承接。 https://github.com/%s/issues/%s' \
    "$issue" "$issue" "$repo" "$issue"
}

run_probe() {  # 置 PROBE_LAST / P_ALIVE(true|false|unknown) / P_GEN(true|false|unknown)
  P_ALIVE=unknown; P_GEN=unknown; PROBE_LAST=""
  local out rc gen alive
  out="$(bash "$here/probe_seat.sh" "$bsess" --json 2>&1)"; rc=$?
  PROBE_LAST="$(printf '%s' "$out" | tail -1)"
  case "$rc" in
    0) alive=true ;;
    2) alive=false ;;
    *) alive=unknown ;;
  esac
  gen="$(printf '%s' "$PROBE_LAST" | python3 -c 'import json,sys
try: print(str(json.loads(sys.stdin.read(), strict=False).get("generating")).lower())
except Exception: print("unknown")')"
  P_ALIVE=$alive; P_GEN=$gen
}

do_reknock() {
  local msgfile rc out tmp=0
  if [ -n "$reknock_msg_file" ]; then
    msgfile="$reknock_msg_file"
  else
    msgfile="$(mktemp "${TMPDIR:-/tmp}/waitreply-knock.XXXXXX")" || { echo "REKNOCK_FAIL：建临时文件失败" >&2; exit 5; }
    tmp=1
    reknock_default_msg > "$msgfile"
  fi
  case "$(cat "$msgfile")" in
    *$'\n'*) [ "$tmp" = 1 ] && rm -f "$msgfile"; echo "REKNOCK_FAIL：催办文案含换行（nudge 只收单行）" >&2; exit 5 ;;
  esac
  echo "REKNOCK attempt=$((knocks + 1)) max=$reknock_max session=$bsess" >&2
  out="$(bash "$here/nudge.sh" "$msgfile" "$bsess" 2>&1)"; rc=$?
  printf '%s\n' "$out" | tail -2 >&2
  [ "$tmp" = 1 ] && rm -f "$msgfile"
  if [ "$rc" != "0" ]; then
    echo "REKNOCK_FAIL rc=${rc}：补敲未确认送达——通道异常，需席位/人工重建通道（session start＋导航）或手敲后重挂监听" >&2
    exit 5
  fi
  knocks=$((knocks + 1))
  echo "REKNOCK_SENT count=$knocks" >&2
}

checkpoint() {
  local i="$1" why="$2"
  echo "SLOT_TIMEOUT ${i}/${slots} reason=$why at=$(date -u +%H:%M:%SZ)" >&2
  [ -n "$bsess" ] || return 0
  run_probe
  echo "PROBE $PROBE_LAST" >&2
  [ "$reknock_on" = 1 ] || return 0
  case "$P_ALIVE/$P_GEN" in
    false/*)
      echo "ALERT：通道已死（耗尽横幅/思考禁用）——监听等不动死通道，需席位迁移会话后重挂" >&2
      exit 5 ;;
    true/false)
      if [ "$knocks" -lt "$reknock_max" ]; then do_reknock
      else echo "REKNOCK_SKIP reason=budget-exhausted（已补敲 $knocks 次）" >&2; fi ;;
    true/true) echo "REKNOCK_SKIP reason=writer-generating" >&2 ;;
    *) echo "REKNOCK_SKIP reason=probe-unreachable（bsk 空闲自停是常态；自动重建是席位层动作）" >&2 ;;
  esac
}

self_test() {
  local rc=0
  local since="2026-11-08T12:00:00Z"
  t() { local name="$1" want="$2" got="$3"
        if [ "$want" = "$got" ]; then echo "  [PASS] $name"; else echo "  [FAIL] $name: want=$want got=$got"; rc=1; fi; }

  # 1. NEW 承接命中（--claim）
  fx='[{"id":"n1","user":{"login":"other"},"created_at":"2026-11-08T13:00:00Z","updated_at":"2026-11-08T13:00:00Z","body":"[chatgpt]｜CLAIM v9-01 @chatgpt｜基线 fd3b5a6\n- 写集：manuscript/第一卷/01.md"}]'
  need=1
  scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(1)"
  t "1 NEW CLAIM 命中" "yes" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"
  printf '%s' "$HIT_JSON" | grep -q "v9-01" && echo "  [PASS] 1b REPLY 含任务号" || { echo "  [FAIL] 1b REPLY 含任务号"; rc=1; }

  # 2. NEW 口头确认不命中（--claim）但记入 SEEN
  fx='[{"id":"n2","user":{"login":"other"},"created_at":"2026-11-08T13:01:00Z","updated_at":"2026-11-08T13:01:00Z","body":"[other] 已读 issue #25，我会按五件套交付"}]'
  scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(2)"
  t "2 口头确认不命中" "yes" "$([ -z "$HIT_JSON" ] && [ -n "$SEEN_JSON" ] && echo yes || echo no)"

  # 3. 旧评论编辑成 CLAIM（EDIT 路径）——2026-11-28 加固后语义：正文中间的标记不算锚定承接（LEAD 反例）
  fx='[{"id":"n3","user":{"login":"other"},"created_at":"2026-11-08T11:00:00Z","updated_at":"2026-11-08T13:02:00Z","body":"收到。[chatgpt]｜DONE v9-01"}]'
  scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(3)"
  t "3 正文中间标记不命中（加固语义）" "no" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"

  # 3b. 规范格式编辑成 DONE（整行锚定）→ 命中
  fx='[{"id":"n3b","user":{"login":"other"},"created_at":"2026-11-08T11:00:00Z","updated_at":"2026-11-08T13:02:00Z","body":"[chatgpt]｜DONE v9-01"}]'
  scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(3b)"
  t "3b 规范 DONE 命中" "yes" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"

  # 4. 自席评论永远不命中
  fx='[{"id":"n4","user":{"login":"self"},"created_at":"2026-11-08T13:03:00Z","updated_at":"2026-11-08T13:03:00Z","body":"[qoder]｜CLAIM x"}]'
  scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(4)"
  t "4 自席跳过" "yes" "$([ -z "$HIT_JSON" ] && [ -z "$SEEN_JSON" ] && echo yes || echo no)"

  # 5. 不带 --claim 时口头评论也算回帖（向后兼容）
  fx='[{"id":"n5","user":{"login":"other"},"created_at":"2026-11-08T13:04:00Z","updated_at":"2026-11-08T13:04:00Z","body":"[other] 已读，我会交付"}]'
  need=0
  scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(5)"
  t "5 无 --claim 兼容旧判据" "yes" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"
  need=1

  # 6. 内置催办文案：单行、含 issue 链接与 CLAIM 指令
  issue="42"
  msg="$(reknock_default_msg)"
  case "$msg" in *$'\n'*) bad=1 ;; *) bad=0 ;; esac
  t "6a 催办文案单行" "0" "$bad"
  printf '%s' "$msg" | grep -q "https://github.com/.*/issues/42" && echo "  [PASS] 6b 含 issue 链接" || { echo "  [FAIL] 6b 含 issue 链接"; rc=1; }
  printf '%s' "$msg" | grep -q "｜CLAIM" && echo "  [PASS] 6c 含 CLAIM 指令" || { echo "  [FAIL] 6c 含 CLAIM 指令"; rc=1; }

  # —— 2026-11-28 加固反例（#51 P3 判词：非锚定匹配会把引用/模板/他席标记误判为承接）——
  fx='[{"id":"q1","user":{"login":"other"},"created_at":"2026-11-08T12:30:00Z","updated_at":"2026-11-08T12:30:00Z","body":"引用：\n> [chatgpt]｜CLAIM 伪造行\n正文提到 ｜CLAIM 但非行首锚定"}]'
  HIT_JSON=""; scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(q1)"
  t "7 引用区伪造不命中" "no" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"

  fx='[{"id":"q2","user":{"login":"other"},"created_at":"2026-11-08T12:35:00Z","updated_at":"2026-11-08T12:35:00Z","body":"模板样例（说明文字）：CLAIM 与 ｜CLAIM 出现在句中，无行首席位标记"}]'
  HIT_JSON=""; scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(q2)"
  t "8 模板句中标记不命中" "no" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"

  fx='[{"id":"q3","user":{"login":"zcode"},"created_at":"2026-11-08T12:45:00Z","updated_at":"2026-11-08T12:45:00Z","body":"[zcode]｜CLAIM 他席 EXEC 标记，非 [chatgpt] 锚定格式"}]'
  HIT_JSON=""; scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(q3)"
  t "9 他席标记不命中" "no" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"

  fx='[{"id":"q4","user":{"login":"chatgpt"},"created_at":"2026-11-08T13:00:00Z","updated_at":"2026-11-08T13:00:00Z","body":"[chatgpt]｜CLAIM 加固后正例回归"}]'
  HIT_JSON=""; scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(q4)"
  t "10 加固后正例回归命中" "yes" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"

  # —— 11/12：转义正确性由测试断言锁定（2026-11-28 LEAD 质询：双引号展开后 jq 实收值须逐字断言）——
  want_mark='^\[chatgpt\]｜(CLAIM|DONE)'
  t "11 展开后 mark 逐字等于单层转义预期" "yes" "$([ "$claim_mark" = "$want_mark" ] && echo yes || echo no)"

  jqhit="$(printf '%s' '[{"body":"[chatgpt]｜CLAIM 测试"}]' | jq -c --arg mark "$claim_mark" '.[0].body | test($mark)' 2>/dev/null)"
  t "12 展开值对规范 body 的 jq test 为 true" "yes" "$([ "$jqhit" = "true" ] && echo yes || echo no)"

  # 13 非首行但行首出现伪造标记的边界：现行契约＝任意行行首锚定即命中（引用行 > 开头不命中）
  fx='[{"id":"b1","user":{"login":"other"},"created_at":"2026-11-08T14:00:00Z","updated_at":"2026-11-08T14:00:00Z","body":"第一行无标记\n[chatgpt]｜CLAIM 非首行但行首锚定"}]'
  HIT_JSON=""; scan_comments "$fx" "$since" || echo "  [FAIL] scan_comments 调用失败(b1)"
  t "13 非首行行首锚定＝按契约命中" "yes" "$([ -n "$HIT_JSON" ] && echo yes || echo no)"
  issue=""

  if [ "$rc" = 0 ]; then echo "SELF-TEST OK"; else echo "SELF-TEST FAIL"; fi
  return "$rc"
}

if [ "$self_mode" = 1 ]; then
  self_test
  exit $?
fi

fetch_all_comments() {
  # 分页取全部评论（2026-11-09 修复：超 100 条时只取第一页会漏——08 返修交付即因此漏监听）
  local page=1 rows
  local all="[]"
  while :; do
    rows="$(gh api "repos/$repo/issues/$issue/comments?per_page=100&page=$page" 2>/dev/null)" || { echo "$all"; return 1; }
    if [ "$(printf '%s' "$rows" | jq 'length')" = "0" ]; then break; fi
    all="$(printf '%s' "$all" | jq -c --argjson rows "$rows" '. + $rows')"
    page=$((page + 1))
  done
  printf '%s' "$all"
}

if [ -z "$since" ]; then
  since="$(fetch_all_comments | jq -r '.[-1].created_at // ""')"
  [ -n "$since" ] || since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
fi
knocks=0
reknock_max="${REKNOCK_MAX:-1}"
last_seen=""
echo "WATCH issue=#$issue repo=$repo since=$since slot=${slot}s slots=$slots total=$((slot * slots))s self_tag=$self_tag need_claim=$need reknock=$reknock_on (NEW 与 EDIT 都算回帖；--claim 时只认机读承接)" >&2

for (( i=1; i<=slots; i++ )); do
  deadline=$(( $(date +%s) + slot ))
  # REST /issues/comments 才有 updated_at；GraphQL 的 includesCreatedEdit 判不出编辑时刻。
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if ! raw="$(fetch_all_comments)"; then
      echo "GH_RETRY $(date -u +%H:%M:%S)（瞬时失败，继续等）" >&2
      sleep 15; continue
    fi
    if ! scan_comments "$raw" "$since"; then
      echo "SCAN_RETRY $(date -u +%H:%M:%S)（匹配失败，继续等）" >&2
      sleep 15; continue
    fi
    if [ -n "$HIT_JSON" ]; then
      print_reply
      exit 0
    fi
    if [ "$need" = 1 ] && [ -n "$SEEN_JSON" ]; then
      ts="$(printf '%s' "$SEEN_JSON" | jq -r '.ts')"
      if [ "$ts" != "$last_seen" ]; then
        last_seen="$ts"
        printf '%s' "$SEEN_JSON" | jq -r '"NON_CLAIM_REPLY kind=\(.kind) author=\(.author) ts=\(.ts) head=\(.head)（无机读承接标记，继续等；编辑成 CLAIM 即算命中）"' >&2
      fi
    fi
    rem=$(( deadline - $(date +%s) ))
    [ "$rem" -gt 0 ] || break
    [ "$rem" -gt 15 ] && rem=15
    sleep "$rem"
  done
  checkpoint "$i" "no-qualified-reply-in-slot"
done

# 预算耗尽收尾：区分「卡死需人工」与「普通超时」
issue="${issue:-}"; knocks="${knocks:-0}"; P_ALIVE="${P_ALIVE:-}"; P_GEN="${P_GEN:-}"; bsess="${bsess:-}"
if [ "$reknock_on" = 1 ] && [ -n "$bsess" ]; then
  run_probe
  echo "PROBE $PROBE_LAST" >&2
  if [ "$P_ALIVE" = "true" ] && [ "$P_GEN" = "false" ] && [ "$knocks" -ge 1 ]; then
    echo "ALERT issue=#${issue}：补敲 ${knocks} 次且送达确认后仍无合格承接，通道活着但写手席不在生成——判定卡死，需席位/人工介入" >&2
    exit 5
  fi
fi
echo "TIMEOUT issue=#$issue slots=$slots slot=${slot}s since=$since knocks=$knocks" >&2
exit 2
