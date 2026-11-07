#!/usr/bin/env bash
# 回帖监听：只看 GitHub 有没有对席新评论或对既有评论的编辑——不判断通道死活（那是 probe_seat.sh 的事）。
# 用法: wait_reply.sh <issue号> [--slot 秒=300] [--slots 次=1] [--since ISO8601] [--session bsk短码]
#   最小单位 slot＝一个检查窗口，默认 5 分钟（2026-11-07 作者口径：这类协作等待 5 分钟足够，15 分钟太长）。
#   到期打印 SLOT_TIMEOUT 检查点，再进下一格。格宽只决定检查点与探针节奏；格内每 ≤15 秒查一次 GitHub，
#   回帖命中即退出，不受格宽影响。
#   总预算＝slot×slots。--session 会让每格到期顺带跑一次 probe_seat.sh，把「通道活/死、是否在生成」
#   写进检查点；探针只做提示，回帖仍以 GitHub 为准。
# 兼容旧写法：wait_reply.sh <issue> <秒> [since] —— 按该秒数作总预算，窗口仍切成 ≤5 分钟一格。
# 说明: 两席共用一个 GitHub 账号，靠正文首个标记分席；默认跳过 [qoder] 开头的自席评论。
#       gh 的 comments[].id 是 GraphQL 节点串，不是 REST 数字 id，不能互比；一律按 createdAt/updatedAt 比较。
#       对席可能「修订自己已贴过的那条」而不是新发一条，只看新增会永远等不到。
# rc: 0=有回帖 2=全部格子到期仍未回帖 4=参数错
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

repo="${GH_REPO:-jacjackai/gpt-novel}"
self_tag="${SELF_TAG:-[qoder]}"
issue=""; slot=300; slots=1; since=""; total=""; bsess=""

usage() {
  echo "用法: wait_reply.sh <issue号> [--slot 秒=300] [--slots 次=1] [--since ISO8601] [--session bsk短码]" >&2
  exit 4
}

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
    *) usage ;;
  esac
done
[[ "$slot" =~ ^[0-9]+$ && "$slots" =~ ^[0-9]+$ && "$slot" -gt 0 && "$slots" -gt 0 ]] || usage

if [ -z "$since" ]; then
  since="$(gh api "repos/$repo/issues/$issue/comments?per_page=100" | jq -r '.[-1].created_at // ""')"
  [ -n "$since" ] || since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
fi

if [ -n "$total" ]; then
  slots=$(( (total + slot - 1) / slot ))
fi
echo "WATCH issue=#$issue repo=$repo since=$since slot=${slot}s slots=$slots total=$((slot * slots))s self_tag=$self_tag (NEW 与 EDIT 都算回帖)" >&2

checkpoint() {
  local i="$1" why="$2" p
  echo "SLOT_TIMEOUT ${i}/${slots} reason=$why at=$(date -u +%H:%M:%SZ)" >&2
  if [ -n "$bsess" ]; then
    p="$(bash "$here/probe_seat.sh" "$bsess" 2>&1 | tail -1)"
    echo "PROBE ${p}" >&2
  fi
}

for (( i=1; i<=slots; i++ )); do
  deadline=$(( $(date +%s) + slot ))
  # REST /issues/comments 才有 updated_at；GraphQL 的 includesCreatedEdit 判不出编辑时刻。
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if ! raw="$(gh api "repos/$repo/issues/$issue/comments?per_page=100" 2>/dev/null)"; then
      echo "GH_RETRY $(date -u +%H:%M:%S)（瞬时失败，继续等）" >&2
      sleep 15; continue
    fi
    out="$(printf '%s' "$raw" | jq -r --arg t "$since" --arg self "$self_tag" \
      '[.[]
         | select((.body | ltrimstr(" ") | startswith($self)) | not)
         | (if .created_at > $t then {kind:"NEW", ts:.created_at, c:.} else empty end),
           (if (.created_at <= $t) and (.updated_at > $t) and (.updated_at != .created_at) then {kind:"EDIT", ts:.updated_at, c:.} else empty end)
       ]
       | sort_by(.ts) | .[0] // empty
       | "REPLY kind=\(.kind) node=\(.c.id) author=\(.c.user.login) created=\(.c.created_at) changed=\(.ts)\n\(.c.body)"')"
    if [ -n "$out" ]; then
      echo "$out"
      exit 0
    fi
    rem=$(( deadline - $(date +%s) ))
    [ "$rem" -gt 0 ] || break
    [ "$rem" -gt 15 ] && rem=15
    sleep "$rem"
  done
  checkpoint "$i" "no-reply-in-slot"
done

echo "TIMEOUT issue=#$issue slots=$slots slot=${slot}s since=$since" >&2
exit 2
