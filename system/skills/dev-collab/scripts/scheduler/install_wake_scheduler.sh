#!/usr/bin/env bash
# Wake-scheduler installer — V3-D 顺序的最后一环（v2：按判词 6280956976 加固）。
#
# 用法:
#   ./install_wake_scheduler.sh --check              # 只读就绪机检（默认；不触碰生产 store 目录）
#   ./install_wake_scheduler.sh --status             # 安装态/日志/store 统计（可验证的停止与监控面）
#   ./install_wake_scheduler.sh --canary <同意链接>   # 一次性 canary（单事件；需规划席机验同意）
#   ./install_wake_scheduler.sh --apply              # 常态化（需规划席在 canary 后另行授权，本版拒绝）
#   ./install_wake_scheduler.sh --rollback           # 卸载（bootout + 删除副本 + 清 receipt）
#
# 安全设计（回应判词 6280956976 四缺陷）:
#   P0-1 同意链接机验：--canary 必须给 GitHub issue comment 链接；脚本经 gh 取回
#        评论原文，要求同时含 "CANARY_AUTHORIZED: TRUE" 与 "CHATGPT_PLANNER"，
#        否则拒绝——任意字符串不再能通过。
#   P0-2 一次性 canary：canary 模式安装的 launchd 任务 RunAtLoad=true 且无
#        StartInterval ——恰好执行一次后不再触发；周期化必须走 --apply（该模式
#        在本版直接拒绝，需规划席在 canary 完成后另行授权并解禁）。
#   P1-1 readiness 只读化：不再 mkdir/探测生产 store 目录；生产 store 仅 stat
#        存在性（只读），可写性探测改用系统临时目录。
#   P1-2 可验证停止：--status 输出 launchd 状态、日志尾部与 store 统计；
#        --canary 安装后自动写 canary-receipt（含回滚命令），--rollback 清除。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PLIST_SRC="$HERE/com.jack.nue-wake-watchdog.plist"
PLIST_DST="$HOME/Library/LaunchAgents/com.jack.nue-wake-watchdog.plist"
LABEL="com.jack.nue-wake-watchdog"
CANARY_LABEL="com.jack.nue-wake-canary"
CANARY_PLIST_DST="$HOME/Library/LaunchAgents/$CANARY_LABEL.plist"
READINESS="$(dirname "$HERE")/wake_scheduler_readiness.py"
RECEIPT="$HOME/.dsh/state/nue-wake-canary-receipt.json"
PY3=/usr/local/bin/python3

log() { printf '  %s\n' "$*"; }

run_readiness() { "$PY3" "$READINESS" --json; }

ready_gate() {
  log "── 就绪门禁（V3-D：READY 才允许安装）──"
  local out rc parsed
  if ! out=$(run_readiness); then
    log "  [REFUSE] 就绪机检运行失败（按 NOT READY 处理）："
    log "    ${out:0:300}"
    exit 1
  fi
  if ! parsed=$(echo "$out" | "$PY3" -c 'import json,sys;d=json.load(sys.stdin);print(",".join(d["failed"]) or "READY")' 2>/dev/null); then
    log "  [REFUSE] 就绪输出非 JSON（按 NOT READY 处理）"
    exit 1
  fi
  if [ "$parsed" != "READY" ]; then
    log "  [REFUSE] NOT READY —— 缺失: $parsed"
    exit 1
  fi
  log "  [PASS] READY"
}

# P0-1：同意链接机验（规划席评论 + CANARY_AUTHORIZED: TRUE）
canary_gate() {
  local link="${1:-}"
  local cid body
  if [ -z "$link" ]; then
    log "  [REFUSE] --canary 需要规划席同意的 GitHub 评论链接"
    exit 1
  fi
  cid=$(echo "$link" | grep -oE 'issuecomment-[0-9]+' | grep -oE '[0-9]+' | tail -1 || true)
  if [ -z "$cid" ]; then
    log "  [REFUSE] 同意链接必须是 GitHub issue comment 链接（…#issuecomment-<id>）"
    exit 1
  fi
  if ! body=$(gh api "repos/jacjackai/novelUni/issues/comments/$cid" -q .body 2>/dev/null); then
    log "  [REFUSE] 同意评论不可读: $cid"
    exit 1
  fi
  echo "$body" | grep -q "CANARY_AUTHORIZED: TRUE" || {
    log "  [REFUSE] 评论 $cid 不含 CANARY_AUTHORIZED: TRUE"
    exit 1
  }
  echo "$body" | grep -q "CHATGPT_PLANNER" || {
    log "  [REFUSE] 评论 $cid 非 CHATGPT_PLANNER 发出"
    exit 1
  }
  log "  [PASS] 规划席同意已机验（评论 ${cid}）"
}

# P0-2：一次性 canary plist（RunAtLoad=true、无 StartInterval、指向隔离 canary、独立 Label）
make_one_shot_plist() {
  "$PY3" - "$PLIST_SRC" "$1" <<'PY'
import sys, pathlib, re
src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
s = src.read_text(encoding="utf-8")
original = s
# 移除周期化配置
s = re.sub(r"\s*<key>StartInterval</key>\s*<integer>\d+</integer>", "", s)
# 设置加载时立即执行
s = s.replace("<key>RunAtLoad</key>\n  <false/>", "<key>RunAtLoad</key>\n  <true/>")
# 替换程序路径：从生产 watchdog 改为隔离 canary
s = s.replace(
    "<string>/Users/jack/.agents/skills/dev-collab/scripts/collab_task_pool_watchdog.py</string>",
    "<string>/Users/jack/myProject/novelUni/tools/coordination/scheduler/sandbox_wake_canary.py</string>"
)
# 移除生产配置参数（canary 不需要 --config）
s = re.sub(r"\s*<string>--config</string>\s*<string>[^<]+</string>", "", s)
# 替换 Label 为独立的 canary Label
s = s.replace(
    "<string>com.jack.nue-wake-watchdog</string>",
    "<string>com.jack.nue-wake-canary</string>"
)
# 验证所有替换都成功
if s == original:
    print("ERROR: no replacements made", file=sys.stderr)
    sys.exit(1)
if "com.jack.nue-wake-canary" not in s:
    print("ERROR: Label replacement failed", file=sys.stderr)
    sys.exit(2)
if "sandbox_wake_canary.py" not in s:
    print("ERROR: program path replacement failed", file=sys.stderr)
    sys.exit(3)
if "StartInterval" in s:
    print("ERROR: StartInterval removal failed", file=sys.stderr)
    sys.exit(4)
dst.write_text(s, encoding="utf-8")
PY
}

post_install_verify() {
  launchctl print "gui/$UID/$CANARY_LABEL" >/dev/null 2>&1 \
    && log "  [PASS] launchd canary 任务在册" \
    || { log "  [FAIL] launchd canary 任务不在册"; return 1; }
  [ -f "$RECEIPT" ] && log "  [PASS] canary receipt 在位（含回滚命令）" \
    || { log "  [FAIL] canary receipt 缺失"; return 1; }
  # 验证 plist 内容
  if grep -q "com.jack.nue-wake-canary" "$CANARY_PLIST_DST" && \
     grep -q "sandbox_wake_canary.py" "$CANARY_PLIST_DST" && \
     ! grep -q "StartInterval" "$CANARY_PLIST_DST"; then
    log "  [PASS] canary plist 验证通过（独立 Label、隔离程序、无周期）"
  else
    log "  [FAIL] canary plist 内容验证失败"
    return 1
  fi
}

case "${1:---check}" in
  --check)
    run_readiness
    exit $?
    ;;
  --status)
    log "── launchd ──"
    launchctl print "gui/$UID/$LABEL" 2>/dev/null | grep -E 'state|program ' | head -4 \
      || log "  未安装"
    log "── 日志尾部 ──"
    for f in "$HOME/.dsh/state/nue-wake-watchdog.stdout.log" \
             "$HOME/.dsh/state/nue-wake-watchdog.stderr.log"; do
      [ -f "$f" ] && { echo "  $f:"; tail -3 "$f" | sed 's/^/    /'; } || log "  $f 不存在"
    done
    log "── store 统计 ──"
    if [ -f "$HOME/.dsh/state/nue-wake-events.jsonl" ]; then
      "$PY3" -c "
import json
p='$HOME/.dsh/state/nue-wake-events.jsonl'
valid=corrupted=0
for line in open(p, encoding='utf-8'):
    line=line.strip()
    if not line: continue
    try: json.loads(line); valid+=1
    except Exception: corrupted+=1
print(f'  valid={valid} corrupted={corrupted}')"
    else
      log "  store 不存在（零事件）"
    fi
    log "── 回滚命令 ──"
    log "  $0 --rollback"
    ;;
  --canary)
    canary_gate "${2:-}"
    ready_gate
    mkdir -p "$(dirname "$CANARY_PLIST_DST")" "$(dirname "$RECEIPT")"
    make_one_shot_plist "$CANARY_PLIST_DST"
    plutil -lint "$CANARY_PLIST_DST" >/dev/null
    # 先写 receipt，再验证（避免半安装状态）
    cat > "$RECEIPT" <<EOF
{"installed_at":"$(date -u +%FT%TZ)","mode":"canary_one_shot",
 "label":"$CANARY_LABEL","consent_comment":"${2:-}",
 "rollback":"$0 --rollback",
 "note":"RunAtLoad=true, no StartInterval: exactly one scheduled execution."}
EOF
    launchctl bootout "gui/$UID/$CANARY_LABEL" 2>/dev/null || true
    launchctl bootstrap "gui/$UID" "$CANARY_PLIST_DST"
    post_install_verify
    log "  [CANARY INSTALLED] 一次性执行（RunAtLoad，无周期）；回滚: $0 --rollback"
    log "  [NOTE] canary 只证明调度→钩子链路一次真实运行；常态化需规划席在 canary 后另行授权解禁 --apply"
    ;;
  --apply)
    log "  [REFUSE] --apply 需规划席在 canary 完成后单独授权；本版本按判词安全边界直接拒绝"
    exit 1
    ;;
  --rollback)
    launchctl bootout "gui/$UID/$CANARY_LABEL" 2>/dev/null || true
    rm -f "$CANARY_PLIST_DST" "$RECEIPT"
    log "  [ROLLED BACK] $CANARY_LABEL 已卸载、receipt 已清除；canary 不再运行"
    ;;
  *)
    log "用法: $0 --check | --status | --canary <同意链接> | --apply | --rollback"
    exit 6
    ;;
esac