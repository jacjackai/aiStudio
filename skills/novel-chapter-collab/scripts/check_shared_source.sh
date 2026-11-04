#!/usr/bin/env bash
# 共享真源闸：比对本地文件与远端 ref 上该文件的 blob SHA。对席只能读远端，不一致就等于让它判一份不存在的文件。
# 用法: check_shared_source.sh <仓库内路径> [ref=main] [仓库 owner/name]
# rc: 0=一致(可投递) 1=不一致(先提交推送) 2=远端读不到该路径 3=用法/本地错误
set -euo pipefail

[ $# -ge 1 ] || { echo "用法: $0 <仓库内路径> [ref=main] [owner/repo]"; exit 3; }
P="$1"
REF="${2:-main}"
REPO="${3:-${GH_REPO:-jacjackai/gpt-novel}}"

[ -f "$P" ] || { echo "FAIL 本地文件不存在 → $P"; exit 3; }

URL=$(python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$P")
LOCAL=$(git hash-object "$P")
REMOTE=$(gh api "repos/$REPO/contents/$URL?ref=$REF" --jq .sha 2>/dev/null || true)

if ! printf '%s' "$REMOTE" | grep -Eq '^[0-9a-f]{40}$'; then
  echo "FAIL 远端读不到 $P @ $REF（$REPO）→ 该路径/ref 不存在或 API 报错：先把文件推到对席能读到的 ref"
  exit 2
fi

if [ "$LOCAL" = "$REMOTE" ]; then
  echo "ok 共享真源一致 $P @ $REF blob=$REMOTE"
  exit 0
fi

echo "MISMATCH $P @ $REF"
echo "  本地 git hash-object = $LOCAL"
echo "  远端 contents .sha   = $REMOTE"
echo "→ 未同步的版本对对席不存在：先 commit + push（未批准版本推协作分支），再在 issue 里写明 commit 与 blob SHA"
exit 1
