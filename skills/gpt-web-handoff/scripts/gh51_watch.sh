#!/usr/bin/env bash
# gh51_watch.sh — 单票异步看门狗（gpt-web-handoff SKILL §9「票面通道」的现役实例）
#
# 契约（前两条＝LEAD 2026-11-27 P3 复核判词；第三条＝2026-11-27「半天没动静」事故教训；
#       三条全部由 scripts/test_gh51_watch.sh 跑真实脚本锁定）：
#   ① 扫描基线之后的**全部**新评论，不是只看末条——LEAD 回帖被他席评论插队时不漏
#   ② 以**正文首行席位标记**判 LEAD（[chatgpt]／[gpt]／[LEAD…]），不看 GitHub author——双席共用账号
#   ③ gh 不可达必须**报错退出**（rc=3），不得静默空转（本地代理一死，gh 连拒，看门狗空转半天）
#
# 用法:
#   gh51_watch.sh --after <已处理末条评论id> [选项]    循环轮询，直到命中或超时
#   gh51_watch.sh --after-last [选项]                  以首次取到评论时的末条为基线
#   选项: --issue <票号>=51   --repo <owner/name>=jacjackai/gpt-novel
#         --interval <秒>=60（须 <300：任务未完成＝5 分钟内必看一次）
#         --timeout <秒>=43200   --max-fail <次>=3   --once（只轮询一次）   --warn-untagged
#   测试钩子（仅自测用）: GH51_GH=<替代 gh 的命令>   LEAD_TAGS=<额外的 LEAD 精确标记，空格分隔>
#
# 退出码:
#   0  命中——基线之后出现 LEAD 新评论。首行 `NEW_LEAD_COMMENTS <n> BASE <id> LAST <id>`，
#      随后逐条 `=== LEAD_COMMENT <id> <时间> ===` ＋ 评论全文。调用方处理后应以 LAST 为新基线重挂。
#   1  （仅 --once）本轮取到了评论，但没有 LEAD 新评论——打印 `NONE <末条id>`（末条 id 可作下次基线）
#   2  超时，期间没有 LEAD 新评论
#   3  gh 连续失败达 --max-fail 次（stderr 首行 GH_UNREACHABLE）——通道断了，交调用方处置
#   4  用法错误，或基线评论在票中不存在（fail-closed：不猜基线）
#
# 席位标记（与 wait_reply.sh --claim 同一约定）：正文首个非空行，去掉 Markdown 标题前缀（#～######）后以 [tag] 开头。
#   引用前缀 > 不剥离：`> [gpt] …` 是引用块里的内容，不取得 LEAD 身份（引用伪造不命中）。
#   LEAD：tag 为 chatgpt 或 gpt，或以 LEAD 开头且其后不是 ASCII 字母数字（LEAD／LEAD→EXEC／LEAD更正）。
#   其余一律非 LEAD、静默跳过——含无标记评论与 [EXEC…]/[zcode]/[qoder] 等他席标记。
set -u

ISSUE=51; REPO="jacjackai/gpt-novel"; BASE=""; AFTER_LAST=0
INTERVAL=60; TIMEOUT=43200; MAX_FAIL=3; ONCE=0; WARN=0

usage() { sed -n '/^# 用法:/,/^#   4  用法错误/p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --after)         [ $# -ge 2 ] || { usage >&2; exit 4; }; BASE="$2"; shift 2 ;;
    --after-last)    AFTER_LAST=1; shift ;;
    --issue)         [ $# -ge 2 ] || { usage >&2; exit 4; }; ISSUE="$2"; shift 2 ;;
    --repo)          [ $# -ge 2 ] || { usage >&2; exit 4; }; REPO="$2"; shift 2 ;;
    --interval)      [ $# -ge 2 ] || { usage >&2; exit 4; }; INTERVAL="$2"; shift 2 ;;
    --timeout)       [ $# -ge 2 ] || { usage >&2; exit 4; }; TIMEOUT="$2"; shift 2 ;;
    --max-fail)      [ $# -ge 2 ] || { usage >&2; exit 4; }; MAX_FAIL="$2"; shift 2 ;;
    --once)          ONCE=1; shift ;;
    --warn-untagged) WARN=1; shift ;;
    -h|--help)       usage; exit 4 ;;
    *) echo "未知参数: $1" >&2; usage >&2; exit 4 ;;
  esac
done
[ -n "$BASE" ] || [ "$AFTER_LAST" = 1 ] || { echo "必须给基线：--after <评论id> 或 --after-last" >&2; usage >&2; exit 4; }
case "$ISSUE$INTERVAL$TIMEOUT$MAX_FAIL" in
  ''|*[!0-9]*) echo "票号／--interval／--timeout／--max-fail 必须是非负整数" >&2; exit 4 ;;
esac
[ "$MAX_FAIL" -ge 1 ] || { echo "--max-fail 必须 ≥1（0＝永不报错＝静默空转，已禁）" >&2; exit 4; }
[ "$INTERVAL" -lt 300 ] || { echo "--interval 必须 <300 秒（SKILL T5：任务未完成＝5 分钟内必看一次）" >&2; exit 4; }
read -r -a GH <<< "${GH51_GH:-gh}"
[ "${#GH[@]}" -gt 0 ] || { echo "GH51_GH 不能为空" >&2; exit 4; }

# analyze：$1＝`gh issue view --json comments` 输出所在的文件（程序走 stdin，数据只能走文件）。
# 参数：JSON 文件／基线 id（可空）／是否告警无标记／额外 LEAD 标记
# 退出码：0＝有 LEAD 新评论（已打印）  1＝没有（打印 `NONE <末条id>`）  9＝JSON 不可解析  10＝基线缺失或票无评论
analyze() {
  python3 - "$1" "$2" "$3" "$4" <<'PY'
import json, re, sys
path, base, warn, extra = sys.argv[1], sys.argv[2], sys.argv[3] == '1', set(sys.argv[4].split())
try:
    with open(path, encoding='utf-8') as f:
        comments = json.load(f).get('comments')
except Exception as e:
    print('BAD_JSON', e); sys.exit(9)
if not isinstance(comments, list):
    print('BAD_JSON comments 字段不是列表'); sys.exit(9)
if not comments:
    print('NO_COMMENTS'); sys.exit(10)
if base == '':                       # --after-last：以本次（首次）取到的末条为基线
    base = str(comments[-1]['id'])
idx = next((i for i, c in enumerate(comments) if str(c.get('id')) == base), None)
if idx is None:
    print('BASELINE_MISSING', base); sys.exit(10)

def seat_tag(body):
    for line in (body or '').splitlines():
        l = line.strip()
        if not l:
            continue
        l = re.sub(r'^#{1,6}\s*', '', l)                 # 只剥离 Markdown 标题前缀
        # 引用前缀 > 不剥离（LEAD 2026-11-28 复核）：`> [gpt] …` 是在引用别人，说话人不是 LEAD——
        # 引用来的内容不取得发言人身份；带 > 的首行因此匹配不到行首 [tag]，判为无席位标记
        m = re.match(r'^\[([^\]\n]{1,32})\]', l)
        return m.group(1) if m else ''
    return ''

def is_lead(tag):
    return tag in {'chatgpt', 'gpt'} or tag in extra or re.match(r'LEAD(?![A-Za-z0-9])', tag) is not None

leads = []
for c in comments[idx + 1:]:
    tag = seat_tag(c.get('body'))
    if is_lead(tag):
        leads.append(c)
    elif warn:
        lines = (c.get('body') or '').strip().splitlines()
        print(f"UNTAGGED_OR_OTHER {c.get('id')} tag=[{tag}] {(lines[0] if lines else '')[:60]}", file=sys.stderr)
if not leads:
    print('NONE', comments[-1]['id']); sys.exit(1)
print(f"NEW_LEAD_COMMENTS {len(leads)} BASE {base} LAST {comments[-1]['id']}")
for c in leads:
    print(f"=== LEAD_COMMENT {c.get('id')} {c.get('createdAt')} ===")
    print(c.get('body') or '')
    print()
PY
}

ERRF="$(mktemp -t gh51_watch.XXXXXX)"; JSONF="$(mktemp -t gh51_watch.XXXXXX)"
trap 'rm -f "$ERRF" "$JSONF"' EXIT
JSON=""; start=$(date +%s); fails=0

# poll：取一次评论。成功返回 0 并置 JSON；失败返回 1（stderr 落在 $ERRF）
poll() {
  local out rc
  out="$("${GH[@]}" issue view "$ISSUE" --repo "$REPO" --json comments 2>"$ERRF")"; rc=$?
  JSON="$out"
  [ "$rc" -eq 0 ] && [ -n "$out" ]
}

while :; do
  if poll; then
    fails=0
    printf '%s' "$JSON" > "$JSONF"
    out="$(analyze "$JSONF" "$BASE" "$WARN" "${LEAD_TAGS:-}")"; arc=$?
    case "$arc" in
      0) printf '%s\n' "$out"; exit 0 ;;
      1) [ -z "$BASE" ] && BASE="${out##* }"        # --after-last：首次取到后固化基线
         [ "$ONCE" = 1 ] && { printf '%s\n' "$out"; exit 1; } ;;   # 单次模式：回显 `NONE <末条id>`（可作下次基线）
      10) echo "BASELINE_MISSING：基线评论 ${BASE:-<首取>} 不在票 #$ISSUE 的评论列表中（或票无评论）——不猜基线，退出" >&2; exit 4 ;;
      *)  echo "BAD_JSON：gh 返回的不是可解析的评论列表" >&2; printf '%s\n' "$out" >&2; exit 4 ;;
    esac
    [ "$ONCE" = 1 ] && exit 1
  else
    fails=$((fails + 1))
    if [ "$ONCE" = 1 ] || [ "$fails" -ge "$MAX_FAIL" ]; then
      echo "GH_UNREACHABLE：gh issue view 失败（连续 $fails 次，票 #${ISSUE}）——看门狗不静默空转，退出交调用方处置" >&2
      sed 's/^/  /' "$ERRF" >&2
      echo "  排查：报 proxyconnect／connection refused＝本地代理已死 → 用 no_proxy=\"*\" https_proxy= HTTP_PROXY= HTTPS_PROXY= gh … 绕行；否则查网络／gh 登录态" >&2
      exit 3
    fi
  fi
  [ $(( $(date +%s) - start )) -ge "$TIMEOUT" ] && { echo "WATCH_TIMEOUT ${TIMEOUT}s：票 #$ISSUE 无 LEAD 新评论" >&2; exit 2; }
  sleep "$INTERVAL"
done
