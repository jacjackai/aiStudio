#!/usr/bin/env bash
# 回应回读：敲门后挂后台，等 issue 出现对席「新评论」或「对既有评论的编辑」即退出并打印正文
# 用法: wait_reply.sh <issue号> [超时秒=900] [起始时间戳 ISO8601]
# 说明: 两席共用一个 GitHub 账号，靠正文首个标记分席；默认跳过 [qoder] 开头的自席评论。
#       gh 的 comments[].id 是 GraphQL 节点串，不是 REST 数字 id，不能互比；一律按 createdAt/updatedAt 比较。
#       对席可能「修订自己已贴过的那条 QODER_PLAN」而不是新发一条（实测发生过），只看新增会永远等不到。
set -euo pipefail

repo="${GH_REPO:-jacjackai/gpt-novel}"
issue="${1:?用法: wait_reply.sh <issue号> [超时秒] [起始时间戳]}"
deadline=$(( $(date +%s) + ${2:-900} ))
self_tag="${SELF_TAG:-[qoder]}"
since="${3:-}"

if [ -z "$since" ]; then
  since="$(gh api "repos/$repo/issues/$issue/comments?per_page=100" | jq -r '.[-1].created_at // ""')"
  [ -n "$since" ] || since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
fi
echo "WAIT issue=#$issue repo=$repo since=$since self_tag=$self_tag (NEW 与 EDIT 都算回帖)" >&2

# REST /issues/comments 才有 updated_at；gh issue view --json comments（GraphQL）只有 includesCreatedEdit，判不出编辑时刻。
# gh 的瞬断（EOF／5xx）不能杀进程：set -e + pipefail 下必须在这里兜住，否则监听会静默死掉。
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
  sleep 15
done

echo "TIMEOUT issue=#$issue since=$since" >&2
exit 2
