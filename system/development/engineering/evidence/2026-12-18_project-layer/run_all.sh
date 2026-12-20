#!/bin/bash
# 项目层改造·全量核对（issue #11 本机接线；口径按写手席 #14 返修后的样子）。
# 用法：bash system/development/engineering/evidence/2026-12-18_project-layer/run_all.sh <改动前的代码目录> > <日志>
#   第一个参数＝改造开始时的代码快照（要含 src/、server.ts、index.html、package.json、tsconfig.json、vite.config.ts、public/），
#   例如：git worktree add /tmp/project-layer-verify/base-code <改造前的提交>
#   只在 /tmp/project-layer-verify 下建沙箱副本，不碰真实项目；模型调用一个不发（密钥全是占位值）。
#   环境变量：PL_WS（沙箱根，默认 /tmp/project-layer-verify/ws）、
#             PL_PROJECT_SRC（001 快照来源，默认本仓库的 001——被测代码检出得干净时，项目数据可以另指主工作区当前的那份；
#                           必须是「第 13 章为第一个空缺章」的 12 章那份，不是的话开跑前就拒跑）。
#   3210／3211 两个端口上不能有监听者（api-check 自己会查并点名占用者）。前置：PATH 上要有 node／npx、python3、lsof。
# 日志头一段记下「测的是哪份代码」：HEAD、git status --porcelain、有未提交改动时把 diff 存档并记哈希、被测副本的代码树摘要。
# 任何一步失败（类型检查、单测、capture、接口核对、比对、第二本书、各项自证）都立刻以非零退出——
# 只打印退出码不阻断的话，「单测红了、总日志却写着全过」是会发生的。
set -uo pipefail
command -v npx >/dev/null 2>&1 || { echo "PATH 上没有 npx：先把 node 加进 PATH（席位运维手册 §3）"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../../../.." && pwd)"
BASE="${1:?用法：run_all.sh <改动前的代码目录>}"
V="${PL_WS:-/tmp/project-layer-verify/ws}"
W="$(cd "$V/.." && pwd)"
PROJECT_SRC="${PL_PROJECT_SRC:-$REPO/projects/001_空心纪元}"
[ -d "$BASE/src/lib" ] && [ -f "$BASE/server.ts" ] || { echo "改动前代码目录不完整：$BASE"; exit 2; }
[ -d "$PROJECT_SRC/manuscript" ] || { echo "001 源目录不完整：$PROJECT_SRC"; exit 2; }
# 这套核对围着「第 13 章＝第一个空缺章」设计：001 快照必须是第 13–16 章清除后的 12 章（capture 拿第 12 章当夹具、
# 批次从第 13 章起跑，C6／C7b／C11 核对「已写 12 章」）。拿别的份数来跑，要等十二分钟才在接口核对里报三处 FAIL，
# 原因却不在被测代码——开跑前就查，不对直接拒。
# 逐章核对，不能只数份数（写手席 #14 四审 P2-3）：第 01–11 章加第 13 章，数出来也是 12 份，却既缺第 12 章夹具、第 13 章又已存在
snapshot_bad=""
for n in 01 02 03 04 05 06 07 08 09 10 11 12; do
  [ -f "$PROJECT_SRC/manuscript/第一卷/第${n}章.md" ] || snapshot_bad="${snapshot_bad}、第${n}章.md 不在"
done
[ -e "$PROJECT_SRC/manuscript/第一卷/第13章.md" ] && snapshot_bad="${snapshot_bad}、第13章.md 已在"
chapters_n=$(find "$PROJECT_SRC/manuscript" -type f -name '第*章.md' | wc -l | tr -d ' ')
if [ -n "$snapshot_bad" ] || [ "$chapters_n" -ne 12 ]; then
  echo "001 快照不对：这份核对要的是「第 01–12 章逐章都在、第 13 章还没有」的 001（共 12 章）；现在这份数到 ${chapters_n} 份正文${snapshot_bad}。用 PL_PROJECT_SRC 指到第 13–16 章清除后的那份 001（现在是 ${PROJECT_SRC}）"
  exit 2
fi
cd "$REPO" || exit 2
CAP="$HERE/capture-001.ts"
mkdir -p "$HERE/logs"

# 摘要算法：逐文件 sha256 排成清单，再对清单整体 sha256（不含 node_modules 与 .DS_Store）
tree_digest() {
  ( cd "$1" && find . -type f ! -path './node_modules/*' ! -name '.DS_Store' -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1 )
}
# 被测副本的代码树：副本里除 projects/ 之外的全部文件
code_digest() {
  ( cd "$1" && find . -type f ! -path './node_modules/*' ! -path './projects/*' ! -name '.DS_Store' -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1 )
}

echo "== 被测代码的归属（写手席 #14 P1-3：日志要能证明测的是哪份代码） =="
echo "REPO=$REPO"
echo "HEAD=$(git rev-parse HEAD)  $(git log --oneline -1 | cut -c9-90)"
# 依赖目录的软链接与刚写出来的 diff 存档不算「未提交改动」；变量后面紧跟全角标点时要加花括号（macOS 自带的 bash 3.2 会把它读进变量名）
DIRTY="$(git status --porcelain | grep -v -e '^?? node_modules$' -e 'logs/tested-tree\.diff$' || true)"
if [ -z "$DIRTY" ]; then
  echo "git status --porcelain：干净（被测＝HEAD 这一个提交）"
else
  echo "git status --porcelain：有未提交改动——这次测的不是纯提交，是 HEAD 加上下面这份 diff："
  echo "$DIRTY" | sed 's/^/    /'
  git diff HEAD > "$HERE/logs/tested-tree.diff"
  UNTRACKED="$(git ls-files --others --exclude-standard | grep -v -e '^node_modules$' -e 'logs/tested-tree\.diff$' || true)"
  [ -n "$UNTRACKED" ] && { echo "    未跟踪文件（不在 diff 里，另列）："; echo "$UNTRACKED" | sed 's/^/      /'; }
  echo "diff 已存 logs/tested-tree.diff（$(wc -l < "$HERE/logs/tested-tree.diff" | tr -d ' ') 行）sha256=$(shasum -a 256 "$HERE/logs/tested-tree.diff" | cut -d' ' -f1)"
fi
echo "改动前代码目录＝${BASE}（代码树摘要 $(tree_digest "$BASE")）"
echo "001 快照来源＝$PROJECT_SRC"

echo "== tsc =="
npx tsc --noEmit > "$W/out-tsc.log" 2>&1; rc=$?
head -20 "$W/out-tsc.log"
echo "tsc rc=$rc"
[ "$rc" -eq 0 ] || exit "$rc"

echo "== unit =="
# 测试文件按「仓库里所有 *.test.ts」找：早先写成 'src/**/*.test.ts'，git 的这个通配匹配不到直接放在 src/ 下的测试文件——
# 那里的失败单测会被静默跳过（失败路径自证时真抓到过，见 logs/run-all-failpath.txt）。
# 一份都没找到也算不过（写手席 #14 二审）：测试文件被删光或改了名时，循环一次都不跑，不能算「单测全过」。
# 「找得到几份」按磁盘上现存的文件数（不按 git 的索引）：已被删掉但 git 还没记下删除的测试文件，索引里仍算「在」，
# 那样数出来是满的、实际一份都跑不了——零单测自证时真抓到过，见 logs/run-all-failpath.txt 的探针三。
# PL_MIN_TESTS＝最少要找到几份（默认 12＝现有测试文件的数目，少一份就说明有测试没被找到）。
# 必须是正整数：设成非数字时 [ a -lt b ] 会报整数表达式错误、整个条件被当成假，设成 0 则直接放行——
# 两种都会让「零单测」重新蒙混过去（写手席 #14 三审）。非法值一律报错退出，硬下限不许调成 0。
# 光「全是数字」还不够（写手席 #14 四审 P2-1）：00、000 这样的全零串能过字符检查，比起来又等于 0。
# 光按数值判也还不够（写手席 #14 五审 P2-3）：超长的大数在 64 位算术里会回绕——
# 18446744073709551617 经 10# 一算成了 1，若盘上恰好只有 1 份测试文件，这 1 份就被当成够数往下跑了。
# 所以先去前导零、按位数拦（超过 6 位直接拒，不进算术），再取数值判不小于 1——三层都不靠回绕后的结果
unit_bad=0
unit_count=0
unit_min="${PL_MIN_TESTS:-12}"
case "$unit_min" in
  ''|*[!0-9]*) echo "PL_MIN_TESTS 必须是正整数，现在是「${unit_min}」——不许把单测下限调成 0 或非数字"; exit 2 ;;
esac
unit_trim="${unit_min#"${unit_min%%[!0]*}"}"
if [ -z "$unit_trim" ] || [ "${#unit_trim}" -gt 6 ]; then
  echo "PL_MIN_TESTS 必须是正整数，现在是「${PL_MIN_TESTS}」——全零串等于 0、超过 6 位的大数在算术里会回绕，都不合格"; exit 2
fi
unit_min=$((10#$unit_min))
if ! [ "$unit_min" -ge 1 ]; then echo "PL_MIN_TESTS 必须是正整数，现在是「${PL_MIN_TESTS}」——不许把单测下限调成 0 或非数字"; exit 2; fi
while IFS= read -r f; do
  [ -n "$f" ] || continue
  unit_count=$((unit_count + 1))
  npx tsx --test "$f" > "$W/out-unit.log" 2>&1; rc=$?
  echo "$f :: $(grep -E '^# (tests|pass|fail)|^not ok' "$W/out-unit.log" | tr '\n' ' ') rc=$rc"
  if [ "$rc" -ne 0 ]; then unit_bad=$((unit_bad + 1)); sed -n '1,40p' "$W/out-unit.log" | sed 's/^/      /'; fi
done < <(find . -type f \( -name '*.test.ts' -o -name '*.test.tsx' \) ! -path './node_modules/*' ! -path './.git/*' | LC_ALL=C sort)
if [ "$unit_count" -lt "$unit_min" ]; then echo "单测：只找到 $unit_count 份测试文件，少于要求的 $unit_min 份——有测试没被找到，不能算全过"; exit 1; fi
echo "单测：找到 $unit_count 份测试文件（要求不少于 $unit_min 份），没过的 $unit_bad 份"
if [ "$unit_bad" -ne 0 ]; then echo "单测有 $unit_bad 份没过"; exit 1; fi

echo "== workspace-copy =="
PL_PROJECT_SRC="$PROJECT_SRC" bash "$HERE/workspace-copy.sh" "$V" "$BASE" || exit $?
echo "被测副本代码树摘要（$V/new，不含 projects/）＝$(code_digest "$V/new")"
echo "001 快照摘要：被测副本 $(tree_digest "$V/new/projects/001_空心纪元")／对照副本 $(tree_digest "$V/base/projects/001_空心纪元")（两份应当相同）"

echo "== 端口守卫自证：端口上有监听者时拒跑并点名 =="
command -v python3 >/dev/null 2>&1 || { echo "没有 python3：起不了占端口的假服务"; exit 2; }
python3 -m http.server 3211 --bind 127.0.0.1 >/dev/null 2>&1 &
GUARD=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -n "$(lsof -ti tcp:3211 -sTCP:LISTEN 2>/dev/null)" ] && break; sleep 0.5; done
PL_WS="$V" npx tsx "$HERE/api-check.ts" start-window > "$HERE/logs/port-guard.txt" 2>&1; rc=$?
kill "$GUARD" 2>/dev/null; wait "$GUARD" 2>/dev/null
head -2 "$HERE/logs/port-guard.txt"
echo "port-guard rc=${rc}（应当是 2：拒跑）"
[ "$rc" -eq 2 ] || { cat "$HERE/logs/port-guard.txt"; exit 1; }
for _ in 1 2 3 4 5 6 7 8 9 10; do [ -z "$(lsof -ti tcp:3211 -sTCP:LISTEN 2>/dev/null)" ] && break; sleep 0.5; done

echo "== api-check =="
PL_WS="$V" npx tsx "$HERE/api-check.ts" > "$W/out-api-check.log" 2>&1; rc=$?
cat "$W/out-api-check.log"
echo "api-check rc=$rc  通过 $(grep -c '^PASS' "$W/out-api-check.log") 项  没过 $(grep -c '^FAIL' "$W/out-api-check.log") 项"
[ "$rc" -eq 0 ] || exit "$rc"

echo "== 检测器自证：启动与切换的并发窗口那几条，撤掉修法必须都报出来 =="
PL_WS="$V" npx tsx "$HERE/api-check.ts" start-window --revert-fix > "$HERE/logs/start-window-tamper.txt" 2>&1; rc=$?
cat "$HERE/logs/start-window-tamper.txt"
echo "start-window --revert-fix rc=$rc"
[ "$rc" -eq 0 ] || exit "$rc"

# 撤「不猜」那一遍，写接口会真写进副本的 001（那正是缺陷的样子）——所以排在撤映射那一遍之后
echo "== 检测器自证：认不出当前项目时四个路由的统一映射，撤掉必须都报出来 =="
PL_WS="$V" npx tsx "$HERE/api-check.ts" project-unresolved --revert-mapping > "$HERE/logs/project-unresolved-mapping-tamper.txt" 2>&1; rc=$?
cat "$HERE/logs/project-unresolved-mapping-tamper.txt"
echo "project-unresolved --revert-mapping rc=$rc"
[ "$rc" -eq 0 ] || exit "$rc"

echo "== 检测器自证：认不出当前项目时不猜那几条，撤掉「不猜」必须都报出来 =="
PL_WS="$V" npx tsx "$HERE/api-check.ts" project-unresolved --revert-fix > "$HERE/logs/project-unresolved-tamper.txt" 2>&1; rc=$?
cat "$HERE/logs/project-unresolved-tamper.txt"
echo "project-unresolved --revert-fix rc=$rc"
[ "$rc" -eq 0 ] || exit "$rc"

echo "== 执行器等价（001 副本上第 13 章全闭环：改动前 vs 当前） =="
# 上一轮的旧产物先清掉：capture 半路失败时，compare 会拿旧产物接着过
rm -rf "$W/cap-base" "$W/cap-now"
PL_PROJECT_SRC="$PROJECT_SRC" PL_CODE_ROOT="$BASE" PL_OUT="$W/cap-base" npx tsx "$CAP" capture > "$W/out-capture-base.log" 2>&1; rc=$?
echo "capture（改动前）rc=$rc  $(grep -E '^SUMMARY' "$W/out-capture-base.log")"
if [ "$rc" -ne 0 ]; then tail -20 "$W/out-capture-base.log"; exit "$rc"; fi
PL_PROJECT_SRC="$PROJECT_SRC" PL_OUT="$W/cap-now" npx tsx "$CAP" capture > "$W/out-capture-now.log" 2>&1; rc=$?
echo "capture（当前）rc=$rc  $(grep -E '^SUMMARY' "$W/out-capture-now.log")"
if [ "$rc" -ne 0 ]; then tail -20 "$W/out-capture-now.log"; exit "$rc"; fi
npx tsx "$CAP" compare "$W/cap-base" "$W/cap-now" > "$W/out-compare.log" 2>&1; rc=$?
cat "$W/out-compare.log"; echo "compare rc=$rc"
[ "$rc" -eq 0 ] || exit "$rc"

echo "== 比对器自证 =="
# 同一份代码拍两次：K1–K4 必须全过，且不该有任何一条说好的变化发生
rm -rf "$W/cap-now-2"
PL_PROJECT_SRC="$PROJECT_SRC" PL_OUT="$W/cap-now-2" npx tsx "$CAP" capture > "$W/out-capture-now-2.log" 2>&1; rc=$?
echo "capture（当前，第二拍）rc=$rc  $(grep -E '^SUMMARY' "$W/out-capture-now-2.log")"
if [ "$rc" -ne 0 ]; then tail -20 "$W/out-capture-now-2.log"; exit "$rc"; fi
npx tsx "$CAP" compare "$W/cap-now" "$W/cap-now-2" --same-code > "$HERE/logs/compare-selfproof.txt" 2>&1; rc=$?
cat "$HERE/logs/compare-selfproof.txt"; echo "compare --same-code rc=$rc"
[ "$rc" -eq 0 ] || exit "$rc"
rm -rf "$W/cap-now-2"
# 五种篡改必须都被抓住
npx tsx "$CAP" tamper "$W/cap-base" "$W/cap-now" > "$HERE/logs/compare-tamper.txt" 2>&1; rc=$?
cat "$HERE/logs/compare-tamper.txt"; echo "tamper rc=$rc"
[ "$rc" -eq 0 ] || exit "$rc"

echo "== 第二本书（流水线跟当前项目走：同一份资料放到 002 名下跑；全新项目点启动） =="
second_bad=0
for sc in same-data fresh; do
  PL_PROJECT_SRC="$PROJECT_SRC" PL_REF="$W/cap-now" npx tsx "$HERE/run-second-project.ts" "$sc" > "$W/out-second-$sc.log" 2>&1; rc=$?
  echo "--- $sc (rc=$rc) ---"; cat "$W/out-second-$sc.log"
  [ "$rc" -eq 0 ] || second_bad=$((second_bad + 1))
done
if [ "$second_bad" -ne 0 ]; then echo "第二本书有 $second_bad 个场景没过"; exit 1; fi

WW="$HERE/../2026-12-18_web-writer-channel/e2e-web-writer.ts"
if [ -f "$WW" ]; then
  # 七个场景一个一个跑（后面的场景要拿前面场景的产物做基准，顺序不能乱）
  echo "== 网页写手通道回归（同一份执行器代码，七个场景） =="
  : > "$HERE/logs/web-writer-regression.txt"
  ww_bad=0
  for sc in api web cancel cancel-late cancel-race empty preflight; do
    WW_PROJECT_SRC="$PROJECT_SRC" WW_SYSTEM_SRC="$REPO" npx tsx "$WW" "$sc" > "$W/out-ww-$sc.log" 2>&1; rc=$?
    { echo "== 场景 ${sc}（rc=${rc}）=="; cat "$W/out-ww-$sc.log"; echo; } >> "$HERE/logs/web-writer-regression.txt"
    echo "  ${sc}：rc=$rc  通过 $(grep -c '^PASS' "$W/out-ww-$sc.log") 项  没过 $(grep -c '^FAIL' "$W/out-ww-$sc.log") 项"
    [ "$rc" -eq 0 ] || ww_bad=$((ww_bad + 1))
  done
  echo "网页写手通道回归合计：通过 $(grep -c '^PASS' "$HERE/logs/web-writer-regression.txt") 项  没过 $(grep -c '^FAIL' "$HERE/logs/web-writer-regression.txt") 项；没过的场景 $ww_bad 个"
  if [ "$ww_bad" -ne 0 ]; then grep -E '^(FAIL|HARNESS ERROR)' "$HERE/logs/web-writer-regression.txt" | head -20; exit 1; fi
fi

echo "== run_all：全过 =="
exit 0
