#!/usr/bin/env bash
# 回应回读：敲门后挂后台，等 issue 出现对席新评论即退出并打印正文
# 用法: wait_reply.sh <issue号> [超时秒=900] [起始评论id=当前最新]
# 说明: 两席共用一个 GitHub 账号，靠正文首个标记分席；默认跳过 [qoder] 开头的自席评论。
set -euo pipefail

repo="${GH_REPO:-jacjackai/gpt-novel}"
issue="${1:?用法: wait_reply.sh <issue号> [超时秒] [起始评论id]}"
deadline=$(( $(date +%s) + ${2:-900} ))
self_tag="${SELF_TAG:-[qoder]}"
since="${3:-}"

if [ -z "$since" ]; then
  since="$(gh issue view "$issue" -R "$repo" --json comments -q '.comments[-1].id // 0' 2>/dev/null || echo 0)"
fi
echo "WAIT issue=#$issue repo=$repo since_id=$since self_tag=$self_tag" >&2

while [ "$(date +%s)" -lt "$deadline" ]; do
  out="$(gh issue view "$issue" -R "$repo" --json comments \
    -q --argjson s "$since" --arg t "$self_tag" \
    '[.comments[] | select(.id > $s) | select((.body | ltrimstr(" ")) | startswith($t) | not)]
     | sort_by(.id) | .[0] // empty
     | "REPLY id=\(.id) author=\(.author.login) at=\(.createdAt)\n\(.body)"' 2>/dev/null || true)"
  if [ -n "$out" ]; then
    echo "$out"
    exit 0
  fi
  sleep 15
done

echo "TIMEOUT issue=#$issue since_id=$since" >&2
exit 2
