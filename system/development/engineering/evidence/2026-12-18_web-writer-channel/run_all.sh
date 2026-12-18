#!/bin/bash
# 网页写手通道·全量沙盘（issue #8 第一步）。
# 用法：bash system/development/engineering/evidence/2026-12-18_web-writer-channel/run_all.sh [改动前的代码目录]
#   只在 /tmp/web-writer-verify 下写沙箱副本，不碰真实项目；模型调用全部打桩，不发真实请求。
#   第一个参数可选：给了「改动前的代码目录」就多做一项回归对照（全 API 配置下新旧代码逐字节比对）。
#   前置：PATH 上要有 node／npx（非交互 shell 默认没有，见席位运维手册 §3）。
set -u
command -v npx >/dev/null 2>&1 || { echo "PATH 上没有 npx：先把 node 加进 PATH（席位运维手册 §3）"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../../../.." && pwd)"
BASE="${1:-}"
V="${WW_WORK:-/tmp/web-writer-verify}"
E="$HERE/e2e-web-writer.ts"
rm -rf "$V"; mkdir -p "$V"
cd "$REPO" || exit 2
{
  echo "== 代码 =="; echo "REPO=$REPO"; git -C "$REPO" log --oneline -1
  echo "== tsc =="; npx tsc --noEmit 2>&1 | head -5; echo "tsc rc=${PIPESTATUS[0]}"
  echo "== unit =="; for f in src/lib/pipelineLogic.test.ts src/lib/studioRules.test.ts src/lib/workspaceParser.test.ts src/lib/webWriter.test.ts; do
    r=$(npx tsx --test "$f" 2>&1 | grep -E "^# (tests|pass|fail)|^not ok" | tr '\n' ' '); echo "$f :: $r"; done
  echo "== sandbox =="
  for s in api web cancel cancel-late cancel-race empty preflight; do
    WW_WORK="$V" npx tsx "$E" "$s" > "$V/out-$s.log" 2>&1; rc=$?
    echo "--- $s (rc=$rc) ---"; grep -E "^(PASS|FAIL)  |^SUMMARY|^HARNESS ERROR|^CHAPTER|^CALLS" "$V/out-$s.log"
  done
  if [ -n "$BASE" ]; then
    [ -d "$BASE/src/lib" ] || { echo "改动前代码目录不存在：$BASE"; exit 2; }
    echo "== sandbox（改动前代码，对照组）=="
    mkdir -p "$V/base"
    WW_WORK="$V/base" WW_CODE_ROOT="$BASE" WW_PROJECT_SRC="$REPO/projects/001_空心纪元" WW_REVIEW_SRC="$REPO/system/review" npx tsx "$E" api > "$V/base/out-api.log" 2>&1; echo "baseline api rc=$?"
    python3 - "$V" <<'PY'
import json, sys
v = sys.argv[1]
a = json.load(open(f'{v}/base/out-api/api-summary.json', encoding='utf-8'))
b = json.load(open(f'{v}/out-api/api-summary.json', encoding='utf-8'))
pa = open(f'{v}/base/out-api/api-draft-prompt.txt', encoding='utf-8').read()
pb = open(f'{v}/out-api/api-draft-prompt.txt', encoding='utf-8').read()
ma = open(f'{v}/base/out-api/api-manuscript.txt', encoding='utf-8').read()
mb = open(f'{v}/out-api/api-manuscript.txt', encoding='utf-8').read()
print('== 回归对照：改动前 vs 本分支（全 API 配置）==')
for k in ['status', 'chapter', 'kinds', 'draftSha', 'verdict', 'checks', 'draftPromptLen']:
    print(('PASS' if a.get(k) == b.get(k) else 'FAIL'), f'  {k}')
print(('PASS' if pa == pb else 'FAIL'), f'  执笔提示词逐字节相等（{len(pa)} / {len(pb)} 字）')
print(('PASS' if ma == mb else 'FAIL'), f'  成稿正文逐字节相等（{len(ma)} / {len(mb)} 字）')
PY
  fi
}
