#!/bin/bash
# 项目层改造·全量核对（issue #11 本机接线）。
# 用法：bash system/development/engineering/evidence/2026-12-18_project-layer/run_all.sh <改动前的代码目录>
#   第一个参数＝改造开始时的代码快照（要含 src/、server.ts、index.html、package.json、tsconfig.json、vite.config.ts、public/），
#   例如：git worktree add /tmp/project-layer-verify/base-code <改造前的提交>
#   只在 /tmp/project-layer-verify 下建沙箱副本，不碰真实项目；模型调用一个不发（密钥全是占位值）。
#   3210／3211 两个端口必须是空的（api-check 自己会查并点名占用者）。前置：PATH 上要有 node／npx。
set -u
command -v npx >/dev/null 2>&1 || { echo "PATH 上没有 npx：先把 node 加进 PATH（席位运维手册 §3）"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../../../.." && pwd)"
BASE="${1:?用法：run_all.sh <改动前的代码目录>}"
V="${PL_WS:-/tmp/project-layer-verify/ws}"
[ -d "$BASE/src/lib" ] && [ -f "$BASE/server.ts" ] || { echo "改动前代码目录不完整：$BASE"; exit 2; }
cd "$REPO" || exit 2
RC=0
{
  echo "== 代码 =="; echo "REPO=$REPO"; git -C "$REPO" log --oneline -1; echo "改动前代码目录＝$BASE"
  echo "== tsc =="; npx tsc --noEmit 2>&1 | head -5; echo "tsc rc=${PIPESTATUS[0]}"
  echo "== unit =="
  for f in $(git ls-files -co --exclude-standard 'src/**/*.test.ts' | sort); do
    r=$(npx tsx --test "$f" 2>&1 | grep -E "^# (tests|pass|fail)|^not ok" | tr '\n' ' '); echo "$f :: $r"; done
  echo "== workspace-copy =="
  bash "$HERE/workspace-copy.sh" "$V" "$BASE"
  echo "== api-check =="
  PL_WS="$V" npx tsx "$HERE/api-check.ts" > "$V/out-api-check.log" 2>&1; RC=$?
  cat "$V/out-api-check.log"
  echo "api-check rc=$RC  通过 $(grep -c '^PASS' "$V/out-api-check.log") 项"
  [ "$RC" -eq 0 ] || exit $RC
  echo "== 执行器等价（001 副本上第 13 章全闭环：改动前 vs 当前）=="
  W="$(cd "$V/.." && pwd)"; CAP="$HERE/capture-001.ts"
  PL_CODE_ROOT="$BASE" PL_OUT="$W/cap-base" npx tsx "$CAP" capture > "$V/out-capture-base.log" 2>&1; echo "capture（改动前）rc=$?  $(grep -E '^SUMMARY' "$V/out-capture-base.log")"
  PL_OUT="$W/cap-now" npx tsx "$CAP" capture > "$V/out-capture-now.log" 2>&1; echo "capture（当前）rc=$?  $(grep -E '^SUMMARY' "$V/out-capture-now.log")"
  npx tsx "$CAP" compare "$W/cap-base" "$W/cap-now" > "$V/out-compare.log" 2>&1; RC=$?
  cat "$V/out-compare.log"; echo "compare rc=$RC"
  [ "$RC" -eq 0 ] || exit $RC
  echo "== 第二本书（流水线跟当前项目走：同一份资料放到 002 名下跑；全新项目点启动）=="
  for sc in same-data fresh; do
    PL_REF="$W/cap-now" npx tsx "$HERE/run-second-project.ts" "$sc" > "$V/out-second-$sc.log" 2>&1; rc2=$?
    echo "--- $sc (rc=$rc2) ---"; cat "$V/out-second-$sc.log"
    [ "$rc2" -eq 0 ] || RC=$rc2
  done
}
exit $RC
