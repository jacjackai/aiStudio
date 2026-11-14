#!/usr/bin/env bash
# chapter_pipeline.sh — 章节生命周期状态机（2026-11-15，issue #33 P0）
# 子命令：start <NN> | status [NN] | resume <NN> --dispatch-comment <id> | check <NN> | ledger
# 阶段：CARD → DISPATCH(暂停：网页派工由 AI/人执行) → EXTRACT → MECHECK → REVIEW(暂停：语义验收签字) → VERDICT → COMMIT
# 原则：机器做确定性动作；AI/人只做判断与外部交互；中断可恢复（恢复时核对产物，不沿用旧 PASS）。
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
PROJ="projects/001_空心纪元"
LEDGER="$ROOT/$PROJ/ledger"
LEDGER_JSON="$LEDGER/ledger.json"
EVENTS="$LEDGER/events.jsonl"
SCRIPTS="$ROOT/skills/novel-chapter-collab/scripts"

ensure_dirs() { mkdir -p "$LEDGER"; [ -f "$LEDGER_JSON" ] || echo '{}' > "$LEDGER_JSON"; [ -f "$EVENTS" ] || touch "$EVENTS"; }
ev() { # ev <chapter> <event> <detail-json>
  ensure_dirs
  python3 - "$1" "$2" "$3" "$EVENTS" << 'PY'
import json,sys,datetime
ch,ev,de,path=sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4]
with open(path,"a",encoding="utf-8") as f:
    f.write(json.dumps({"ts":datetime.now(timezone.utc).isoformat(),"chapter":ch,"event":ev,"detail":json.loads(de) if de else {}},ensure_ascii=False)+"\n")
PY
}
st_get() { python3 -c "import json,sys; d=json.load(open('$LEDGER_JSON')); print(json.dumps(d.get('$1',{}),ensure_ascii=False))"; }
st_set() { # st_set <chapter> <key> <value-json>
  ensure_dirs
  python3 - "$1" "$2" "$3" "$LEDGER_JSON" << 'PY'
import json,sys
ch,k,v,path=sys.argv[1],sys.argv[2],json.loads(sys.argv[3]),sys.argv[4]
d=json.load(open(path,encoding="utf-8"))
d.setdefault(ch,{})[k]=v
json.dump(d,open(path,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
PY
}

cmd="${1:-}"; case "$cmd" in
start)
  NN="${2:?用法: start <NN>}"; NN=$(printf '%02d' $((10#$NN)))
  ensure_dirs
  CUR=$(st_get "$NN" | python3 -c "import json,sys; print(json.load(sys.stdin).get('stage','none'))")
  if [ "$CUR" != "none" ]; then echo "章 $NN 已在台账中（stage=$CUR），用 resume 继续"; exit 1; fi
  st_set "$NN" stage '"DISPATCH"'
  st_set "$NN" started "$(date -u +%FT%TZ)"
  ev "$NN" start '{}'
  echo "章 $NN 状态机启动（DISPATCH）。"
  echo "下一步（AI/人执行）：按卡出派工票并投递 ChatGPT 网页写手；交付评论 id 拿到后："
  echo "  ./chapter_pipeline.sh resume $NN --dispatch-comment <评论id>"
  ;;

resume)
  NN="${2:?}"; shift 2; DC=""
  [ "${1:-}" = "--dispatch-comment" ] && { DC="${2:?}"; }
  CUR=$(st_get "$NN" | python3 -c "import json,sys; print(json.load(sys.stdin).get('stage','none'))")
  if [ "$CUR" != "DISPATCH" ]; then echo "章 $NN stage=$CUR，resume 仅在 DISPATCH 后有效"; exit 1; fi
  [ -z "$DC" ] && { echo "缺 --dispatch-comment <写手交付评论id>"; exit 1; }
  st_set "$NN" dispatch_comment "$DC"
  st_set "$NN" stage '"EXTRACT"'
  ev "$NN" dispatch_confirmed "{\"comment\":$DC}"
  echo "[EXTRACT] 从评论 $DC 提取正文……"
  python3 - "$DC" "$ROOT" << 'PY'
import json, subprocess, pathlib, re, sys
cid, root = sys.argv[1], sys.argv[2]
M = pathlib.Path(root, "projects/001_空心纪元/manuscript/第一卷_重写版v4"); M.mkdir(parents=True, exist_ok=True)
body = subprocess.run(["gh","api",f"repos/jacjackai/gpt-novel/issues/comments/{cid}","--jq",".body"],capture_output=True,text=True).stdout
lines = body.split("\n")
start = next((i for i,l in enumerate(lines) if re.match(r'#\s*第.{1,4}章', l)), None)
if start is None: print("评论内未找到章标题行"); sys.exit(2)
# 章号从标题提取
title = lines[start]
m = re.search(r'第(\d+)章', title)
num = m.group(1).zfill(2) if m else "??"
text = "\n".join(lines[start:]).strip() + "\n"
(M / f"第{num}章.md").write_text(text, encoding="utf-8")
print(f"已落盘 第{num}章.md（{len(re.sub(chr(92)+'s','',text))} 字）")
PY
  [ $? -ne 0 ] && { echo "提取失败"; exit 1; }
  st_set "$NN" stage '"MECHECK"'
  ev "$NN" extracted '{}'
  echo "[MECHECK] 全套机检由验收闸执行（见 check）。"
  st_set "$NN" stage '"REVIEW"'
  ev "$NN" mecheck_pending '{}'
  echo "[REVIEW·暂停] AI 执行对话验收八项＋四问＋判词，写入对话验收记录后运行："
  echo "  ./chapter_pipeline.sh check $NN"
  ;;

check)
  NN="${2:?}"; NN=$(printf '%02d' $((10#$NN)))
  DC=$(st_get "$NN" | python3 -c "import json,sys; print(json.load(sys.stdin).get('dispatch_comment',0))")
  [ "$DC" = "0" ] && { echo "章 $NN 无派工评论 id（先 resume）"; exit 1; }
  echo "[GATE] 运行验收闸（闸自行执行机检、验证证据）……"
  GOUT=$(python3 "$SCRIPTS/acceptance_check.py" --num "$NN" --root "$ROOT" --proj "$PROJ" --ticket 31 --dispatch-comment "$DC" 2>&1)
  RC=$?
  VERDICT=$(printf '%s' "$GOUT" | python3 -c "import sys,json
try:
    d=json.loads(sys.stdin.read()); print(d.get('verdict','ERR'))
except Exception: print('ERR')" 2>/dev/null || echo ERR)
  echo "$GOUT" | tail -6
  case "$VERDICT" in
    PASS) st_set "$NN" stage '"VERDICT"'; st_set "$NN" gate '"PASS"'; ev "$NN" gate_pass '{}'
       echo "[VERDICT·暂停] 闸 PASS。验收席确认判词并提交后：./chapter_pipeline.sh commit $NN" ;;
    REVIEW_REQUIRED) echo "REVIEW_REQUIRED：语义判词未签字——完成人工判后在对话验收记录落判词行，再重跑 check。" ;;
    BLOCKED) echo "BLOCKED：缺证据，按缺项清单补齐后重跑 check。" ;;
    *) echo "[GATE-ERROR] gate runner rc=$RC - check args/env; treat as no-state." ;;
  esac
  exit $RC
  ;;

commit)
  NN="${2:?}"; NN=$(printf '%02d' $((10#$NN)))
  G=$(st_get "$NN" | python3 -c "import json,sys; print(json.load(sys.stdin).get('gate','none'))")
  [ "$G" != "PASS" ] && { echo "章 $NN 闸状态=$G，未过闸不得提交"; exit 1; }
  ev "$NN" committed '{}'
  st_set "$NN" stage '"COMMITTED"'
  echo "章 $NN 提交放行（commit 由 AI/人执行，trailer: Task/Seat）。"
  ;;

status)
  if [ -n "${2:-}" ]; then NN=$(printf '%02d' $((10#$2))); st_get "$NN"; else python3 -c "
import json
d=json.load(open('$LEDGER_JSON'))
for k,v in sorted(d.items()): print(k, v.get('stage','?'), 'gate='+str(v.get('gate','-')))"; fi
  ;;

ledger) ensure_dirs; echo "ledger: $LEDGER_JSON"; echo "events: $EVENTS ($(wc -l < "$EVENTS" | tr -d ' ') 条)";;

*) echo "用法: $0 start <NN> | resume <NN> --dispatch-comment <id> | check <NN> | commit <NN> | status [NN] | ledger"; exit 1;;
esac
