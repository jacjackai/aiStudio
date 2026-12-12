#!/usr/bin/env bash
# 共享真源闸：比对本地文件与远端 ref 上该文件的 blob SHA。对席只能读远端，不一致就等于让它判一份不存在的文件。
# 用法: check_shared_source.sh <仓库内路径> [ref=main] [仓库 owner/name] [本地ref]
#   第4参「本地ref」：引用未检出的分支时传分支名，比对 `git rev-parse <本地ref>:<路径>`；
#   不传则比对工作区文件——不传也能过，才证明「我手里这份」就是对席能读到的那份。
# rc: 0=一致(可投递) 1=不一致(先提交推送) 2=远端读不到该路径 3=用法/本地错误
set -euo pipefail

[ $# -ge 1 ] || { echo "用法: $0 <仓库内路径> [ref=main] [owner/repo] [本地ref]"; exit 3; }
P="$1"
REF="${2:-main}"
REPO="${3:-${GH_REPO:-jacjackai/gpt-novel}}"

URL=$(python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$P")
LOCAL_REF="${4:-}"
if [ -n "$LOCAL_REF" ]; then
  # 引用未检出的分支：比对本地 ref 上的 blob，而不是工作区文件，否则会假报不一致。
  LOCAL=$(git rev-parse "$LOCAL_REF:$P" 2>/dev/null) || { echo "FAIL 本地 ref 上没有该路径 → $LOCAL_REF:$P"; exit 3; }
else
  [ -f "$P" ] || { echo "FAIL 本地文件不存在 → $P"; exit 3; }
  LOCAL=$(git hash-object "$P")
fi
REMOTE=$(gh api "repos/$REPO/contents/$URL?ref=$REF" --jq .sha 2>/dev/null || true)

if ! printf '%s' "$REMOTE" | grep -Eq '^[0-9a-f]{40}$'; then
  echo "FAIL 远端读不到 $P @ ${REF}（${REPO}）→ 该路径/ref 不存在或 API 报错：先把文件推到对席能读到的 ref"
  exit 2
fi

if [ "$LOCAL" = "$REMOTE" ]; then
  echo "ok 共享真源一致 $P @ $REF blob=$REMOTE"
  exit 0
fi

SRC_LABEL="工作区文件"
[ -n "$LOCAL_REF" ] && SRC_LABEL="本地 ref $LOCAL_REF"
echo "MISMATCH $P @ $REF"
echo "  本地版本 blob（${SRC_LABEL}）= $LOCAL"
echo "  远端 contents .sha   = $REMOTE"
echo "→ 未同步的版本对对席不存在：先 commit + push（未批准版本推协作分支），再在 issue 里写明 commit 与 blob SHA"
exit 1
