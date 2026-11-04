#!/usr/bin/env bash
# 回应回读：敲门后挂后台，等 issue 出现对席新评论即退出并打印正文
# 用法: wait_reply.sh <issue号> [超时秒=900] [起始时间戳 ISO8601]
# 说明: 两席共用一个 GitHub 账号，靠正文首个标记分席；默认跳过 [qoder] 开头的自席评论。
#       gh 的 comments[].id 是 GraphQL 节点串，不是 REST 数字 id，不能互比；一律按 createdAt 比较。
set -euo pipefail

repo="${GH_REPO:-jacjackai/gpt-novel}"
issue="${1:?用法: wait_reply.sh <issue号> [超时秒] [起始时间戳]}"
deadline=$(( $(date +%s) + ${2:-900} ))
self_tag="${SELF_TAG:-[qoder]}"
since="${3:-}"

if [ -z "$since" ]; then
  since="$(gh issue view "$issue" -R "$repo" --json comments -q '.comments[-1].createdAt // ""')"
  [ -n "$since" ] || since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
fi
echo "WAIT issue=#$issue repo=$repo since=$since self_tag=$self_tag" >&2

while [ "$(date +%s)" -lt "$deadline" ]; do
  out="$(gh issue view "$issue" -R "$repo" --json comments \
    | jq -r --arg t "$since" --arg self "$self_tag" \
    '[.comments[] | select(.createdAt > $t) | select(((.body | ltrimstr(" ")) | startswith($self)) | not)]
     | sort_by(.createdAt) | .[0] // empty
     | "REPLY node=\(.id) author=\(.author.login) at=\(.createdAt)\n\(.body)"')"
  if [ -n "$out" ]; then
    echo "$out"
    exit 0
  fi
  sleep 15
done

echo "TIMEOUT issue=#$issue since=$since" >&2
exit 2
