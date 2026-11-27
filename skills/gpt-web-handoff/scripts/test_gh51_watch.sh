#!/usr/bin/env bash
# test_gh51_watch.sh — gh51_watch.sh 的契约测试
# 覆盖：LEAD 2026-11-27 P3 复核判词（基线后全量新评论／席位标记判身份／插队·同账号异席·多条评论）
#       ＋ 2026-11-27 事故教训（gh 不可达必须报错退出，不得静默空转）
# 方法：用桩命令替代 gh（GH51_GH 钩子），跑的是真实脚本与真实轮询路径。
# rc: 0=全部通过   5=有失败
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
WATCH="$HERE/gh51_watch.sh"
export T
T="$(mktemp -d "${TMPDIR:-/tmp}/gh51_watch_test.XXXXXX")"
trap 'rm -rf "$T"' EXIT
pass=0; fail=0

# 桩 gh：fail 文件里的数 >0 → 本次失败并把数减一（模拟本地代理死的连拒）；
#        calls 计每次调用；调用次数超过 switch_after 后改吐 fixture2（模拟轮询中途 LEAD 回帖）
cat > "$T/gh" <<'STUB'
#!/usr/bin/env bash
n=$(cat "$T/calls" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$T/calls"
if [ -f "$T/fail" ] && [ "$(cat "$T/fail" 2>/dev/null || echo 0)" -gt 0 ]; then
  echo $(( $(cat "$T/fail") - 1 )) > "$T/fail"
  echo 'Post "https://api.github.com/graphql": proxyconnect tcp: dial tcp 127.0.0.1:7892: connect: connection refused' >&2
  exit 1
fi
if [ -f "$T/switch_after" ] && [ "$n" -gt "$(cat "$T/switch_after")" ] && [ -f "$T/fixture2.json" ]; then
  cat "$T/fixture2.json"
else
  cat "$T/fixture.json"
fi
STUB

reset() { rm -f "$T"/calls "$T"/fail "$T"/switch_after "$T"/fixture2.json; }

# fx <输出文件> <id|作者|首行>…：每条评论的 body＝首行＋换行＋「正文 <id>」（python 生成，避免 shell 转义）
fx() {
  local f="$1"; shift
  python3 - "$f" "$@" <<'PY'
import json, sys
out, cs = sys.argv[1], []
for a in sys.argv[2:]:
    cid, author, first = a.split('|', 2)
    cs.append({"id": cid, "author": {"login": author}, "createdAt": "2026-11-28T00:00:0%dZ" % (len(cs) % 10),
               "body": first + "\n正文 " + cid})
json.dump({"comments": cs}, open(out, 'w'), ensure_ascii=False)
PY
}

RUN_RC=""; out=""
run() { out="$(GH51_GH="bash $T/gh" bash "$WATCH" "$@" 2>&1)"; RUN_RC=$?; }

# check <用例名> <期望rc> <实际rc> <输出> [+必须出现的子串|-不得出现的子串]…
check() {
  local name="$1" want_rc="$2" got_rc="$3" text="$4"; shift 4
  local problems=() pat
  [ "$got_rc" = "$want_rc" ] || problems+=("rc 期望 $want_rc 实得 $got_rc")
  for pat in "$@"; do
    case "$pat" in
      -*) pat="${pat#-}"; grep -qF -- "$pat" <<< "$text" && problems+=("不应出现：$pat") ;;
      +*) pat="${pat#+}"; grep -qF -- "$pat" <<< "$text" || problems+=("应出现：$pat") ;;
    esac
  done
  if [ ${#problems[@]} -eq 0 ]; then pass=$((pass + 1)); echo "  [PASS] $name"
  else fail=$((fail + 1)); echo "  [FAIL] ${name}：$(IFS='；'; echo "${problems[*]}")"; fi
}
# check_true <用例名> <断言描述> <0/1>
check_true() {
  if [ "$3" = "1" ]; then pass=$((pass + 1)); echo "  [PASS] $1"
  else fail=$((fail + 1)); echo "  [FAIL] $1：$2"; fi
}

echo "== P3 判词：基线后全量新评论 ＋ 席位标记判身份 =="
# 1 插队：LEAD 回帖之后又有他席评论——末条不是 LEAD，「只看末条」的实现会漏
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|# [EXEC→LEAD] 他席甲' 'c2|jacjackai|# [LEAD→EXEC] 真裁定内容' 'c3|jacjackai|[zcode]｜CLAIM 他席乙'
run --once --after c0
check "1 插队：LEAD 回帖被后续他席评论压住仍命中，且只命中 LEAD 那条" 0 "$RUN_RC" "$out" \
      +"NEW_LEAD_COMMENTS 1 BASE c0 LAST c3" +"=== LEAD_COMMENT c2 " +"真裁定内容" +"正文 c2" -"他席甲" -"他席乙"

# 2 同账号异席：作者一律 jacjackai（双席共用账号）；新评论首行是 EXEC 标记 → 不命中
reset; fx "$T/fixture.json" 'c0|jacjackai|[LEAD→EXEC] 基线' 'c1|jacjackai|[EXEC→LEAD] EXEC 自帖' 'c2|jacjackai|## [EXEC 代录] 转录 LEAD 线程裁定'
run --once --after c0
check "2 同账号异席：按 author 判会把 EXEC 自帖当 LEAD，按席位标记判不命中" 1 "$RUN_RC" "$out" -"NEW_LEAD_COMMENTS" -"LEAD_COMMENT" +"NONE c2"

# 3 基线后多条 LEAD，中间夹他席评论：全部按出现顺序输出
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|[LEAD] 第一条裁定' 'c2|jacjackai|[EXEC→LEAD] 插队自帖' 'c3|jacjackai|[chatgpt]｜DONE 第二条裁定'
run --once --after c0
check "3 基线后多条 LEAD：两条都输出，夹在中间的他席评论不输出" 0 "$RUN_RC" "$out" \
      +"NEW_LEAD_COMMENTS 2 BASE c0 LAST c3" +"=== LEAD_COMMENT c1 " +"=== LEAD_COMMENT c3 " -"插队自帖"
check_true "3b 多条 LEAD 按出现顺序输出" "c1 应排在 c3 之前" \
      "$(printf '%s' "$out" | python3 -c 'import sys; s=sys.stdin.read(); print(1 if 0 <= s.find("LEAD_COMMENT c1 ") < s.find("LEAD_COMMENT c3 ") else 0)')"

# 4 席位标记的各种首行写法：Markdown 标题前缀（可带前导空格）／LEAD 变体／gpt
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|# [LEAD→EXEC] 标题前缀' 'c2|jacjackai|[gpt]｜ 无前缀' 'c3|jacjackai|## [LEAD更正] 笔误更正' 'c4|jacjackai|   ###### [chatgpt]｜DONE 六级标题带前导空格'
run --once --after c0
check "4 首行写法：# 标题前缀／无前缀 [gpt]／[LEAD更正]／带前导空格的六级标题 均识别为 LEAD" 0 "$RUN_RC" "$out" +"NEW_LEAD_COMMENTS 4 BASE c0 LAST c4"
# 4b 引用块不取得发言人身份（LEAD 2026-11-28 复核：只剥离标题前缀，不剥离 > 引用前缀）
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|> [gpt]｜ 引用块里的 LEAD 内容' 'c2|jacjackai|> > [chatgpt]｜CLAIM 多层引用' 'c3|jacjackai|  > [LEAD→EXEC] 先空格再引用' 'c4|jacjackai|> # [LEAD] 引用里的标题'
run --once --after c0
check "4b 引用伪造不命中：> [gpt]／多层引用／带前导空格的引用／引用里的标题 一律不算 LEAD" 1 "$RUN_RC" "$out" +"NONE c4" -"LEAD_COMMENT"

# 5 不算 LEAD 的：标记不在首行／[LEADING]／无标记／他席标记
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|正文里才出现 [chatgpt]｜CLAIM' 'c2|jacjackai|[LEADING] 不是 LEAD' 'c3|jacjackai|没有席位标记的普通评论' 'c4|jacjackai|[qoder]｜CLAIM 写手席'
run --once --after c0
check "5 非首行标记／[LEADING]／无标记／他席标记 一律不命中" 1 "$RUN_RC" "$out" +"NONE c4" -"LEAD_COMMENT"

echo "== gh 不可达必须报错退出（2026-11-27 事故：本地代理死→看门狗空转半天）=="
# 6 连续失败达上限 → rc 3，带可排查的错误信息
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线'; echo 3 > "$T/fail"
run --after c0 --interval 0 --timeout 5 --max-fail 3
check "6 gh 连续失败 3 次：rc=3 且报 GH_UNREACHABLE 与原始错误" 3 "$RUN_RC" "$out" +"GH_UNREACHABLE" +"proxyconnect" +"connection refused" -"WATCH_TIMEOUT"
check_true "6b 恰好在第 3 次失败时退出（不提前也不空转）" "桩被调用次数=$(cat "$T/calls")" "$([ "$(cat "$T/calls")" = 3 ] && echo 1 || echo 0)"
# 7 失败一次后恢复：不得误报不可达；恢复后照常工作
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线'; echo 1 > "$T/fail"; fx "$T/fixture2.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|[LEAD→EXEC] 恢复后的裁定'; echo 1 > "$T/switch_after"
run --after c0 --interval 0 --timeout 5 --max-fail 3
check "7 失败一次后恢复：不误报不可达，恢复后正常命中" 0 "$RUN_RC" "$out" +"LEAD_COMMENT c1 " -"GH_UNREACHABLE"
# 8 --once 轮询失败也必须报错
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线'; echo 1 > "$T/fail"
run --once --after c0
check "8 --once 取不到评论：rc=3 报错，不当作「没有新评论」" 3 "$RUN_RC" "$out" +"GH_UNREACHABLE" -"NONE"

echo "== 轮询、基线与参数 =="
# 9 循环中途出现 LEAD → 命中退出
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线'; fx "$T/fixture2.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|# [LEAD→EXEC] 中途回帖'; echo 1 > "$T/switch_after"
run --after c0 --interval 0 --timeout 5
check "9 循环中途 LEAD 回帖：命中并退出" 0 "$RUN_RC" "$out" +"LEAD_COMMENT c1 " +"中途回帖"
# 10 超时：一直没有 LEAD → rc 2
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|[EXEC→LEAD] 自帖'
run --after c0 --interval 0 --timeout 1
check "10 超时无 LEAD：rc=2" 2 "$RUN_RC" "$out" +"WATCH_TIMEOUT" -"LEAD_COMMENT"
# 11 --after-last：以首取时末条为基线，已有末条不算新评论
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|[LEAD→EXEC] 启动前就有的裁定'
run --once --after-last
check "11 --after-last：启动前的末条 LEAD 评论不算新评论" 1 "$RUN_RC" "$out" +"NONE c1" -"LEAD_COMMENT"
# 12 基线评论不在票中 → fail-closed
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|[LEAD→EXEC] 裁定'
run --once --after cNOTEXIST
check "12 基线评论不存在：rc=4 不猜基线" 4 "$RUN_RC" "$out" +"BASELINE_MISSING" +"cNOTEXIST" -"LEAD_COMMENT"
# 13 票无评论 / 返回不是 JSON
reset; echo '{"comments":[]}' > "$T/fixture.json"; run --once --after c0
check "13 票无评论：rc=4" 4 "$RUN_RC" "$out" +"BASELINE_MISSING"
reset; echo 'not json at all' > "$T/fixture.json"; run --once --after c0
check "14 gh 返回不可解析：rc=4 报 BAD_JSON" 4 "$RUN_RC" "$out" +"BAD_JSON" -"NONE"
# 15 参数校验：会静默空转的参数一律拒绝
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线'
run --once --after c0 --interval 300;  check "15a --interval 300（越过 5 分钟窗口）：rc=4" 4 "$RUN_RC" "$out" -"NONE"
run --once --after c0 --max-fail 0;    check "15b --max-fail 0（永不报错＝静默空转）：rc=4" 4 "$RUN_RC" "$out" +"静默空转"
run --once;                            check "15c 不给基线：rc=4" 4 "$RUN_RC" "$out" +"必须给基线"
run --once --after c0 --interval abc;  check "15d 非数值参数：rc=4" 4 "$RUN_RC" "$out" +"非负整数"
# 16 无标记评论默认静默；--warn-untagged 时给诊断但不触发
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|没有标记的新评论'
run --once --after c0;              check "16a 无标记新评论默认静默" 1 "$RUN_RC" "$out" +"NONE c1" -"UNTAGGED_OR_OTHER"
run --once --after c0 --warn-untagged; check "16b --warn-untagged 给诊断行但不触发" 1 "$RUN_RC" "$out" +"UNTAGGED_OR_OTHER c1" -"LEAD_COMMENT"
# 17 LEAD_TAGS 追加自定义席位标记
reset; fx "$T/fixture.json" 'c0|jacjackai|[EXEC→LEAD] 基线' 'c1|jacjackai|[chief] 自定义 LEAD 标记'
out="$(LEAD_TAGS="chief" GH51_GH="bash $T/gh" bash "$WATCH" --once --after c0 2>&1)"; RUN_RC=$?
check "17 LEAD_TAGS 可追加 LEAD 标记" 0 "$RUN_RC" "$out" +"LEAD_COMMENT c1 "

echo
if [ "$fail" -eq 0 ]; then echo "RESULT: $pass/$pass passed"; exit 0; fi
echo "RESULT: $((pass + fail)) 项中 $fail 项失败"; exit 5
