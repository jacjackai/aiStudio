#!/usr/bin/env bash
# chapter_pipeline.sh v2 — 章节生命周期状态机（2026-11-15，issue #33 P0-1/5/6/7/8 修复版）
# 修复：JSON 通道分离（闸 stdout=JSON，stderr 进度存档）；ev() 修 import＋失败即停；
# resume 支持全阶段＋产物 SHA 校验；commit 读真实 HEAD 并比对 blob 才标 COMMITTED；
# ledger 由 events 回放投影（rebuild），状态写入失败即停。
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
PROJ="projects/001_空心纪元"
LEDGER="$ROOT/$PROJ/ledger"
LEDGER_JSON="$LEDGER/ledger.json"
EVENTS="$LEDGER/events.jsonl"
SCRIPTS="$ROOT/skills/novel-chapter-collab/scripts"

ensure_dirs() { mkdir -p "$LEDGER"; [ -f "$EVENTS" ] || touch "$EVENTS"; }

# ev <chapter> <event> <detail-json-or-{}> —— 事件写入失败必须停止（fail-closed）
ev() {
  ensure_dirs
  python3 - "$1" "$2" "$3" "$EVENTS" << 'PY' || { echo "[FATAL] 事件写入失败——状态推进被阻止（fail-closed）" >&2; exit 9; }
import json, sys
from datetime import datetime, timezone
ch, ev, de, path = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "chapter": ch,
                        "event": ev, "detail": json.loads(de) if de else {}}, ensure_ascii=False) + "\n")
PY
}

# st_set <chapter> <key> <value-json> —— 状态写入失败必须停止
st_set() {
  ensure_dirs
  python3 - "$1" "$2" "$3" "$LEDGER_JSON" << 'PY' || { echo "[FATAL] 状态写入失败——状态推进被阻止（fail-closed）" >&2; exit 9; }
import json, sys
ch, k, v, path = sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), sys.argv[4]
raw = open(path, encoding="utf-8").read() if __import__("os").path.isfile(path) else "{}"
try:
    d = json.loads(raw or "{}")
except Exception:
    print("[FATAL] ledger.json 损坏——禁止静默重置（先 rebuild 或人工修复）", file=sys.stderr)
    sys.exit(9)
d.setdefault(ch, {})[k] = v
json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
}

st_get_stage() {
  python3 -c "import json,sys; d=json.load(open('$LEDGER_JSON')); print(d.get('$1',{}).get('stage','none'))" 2>/dev/null || echo "none"
}

body_blob() { git -C "$ROOT" hash-object "$ROOT/$PROJ/manuscript/第一卷_重写版v4/第$(printf '%02d' $((10#$1)))章.md" 2>/dev/null | head -c 40; }

cmd="${1:-}"; case "$cmd" in

start)
  NN="${2:?用法: start <NN>}"; NN=$(printf '%02d' $((10#$NN)))
  ensure_dirs
  CUR=$(st_get_stage "$NN")
  if [ "$CUR" != "none" ]; then echo "章 $NN 已在台账（stage=$CUR），用 resume 继续"; exit 1; fi
  B=$(body_blob "$NN"); [ -z "$B" ] && { echo "正文文件不存在"; exit 1; }
  st_set "$NN" stage '"WAIT_DISPATCH"'
  st_set "$NN" body_blob "\"$B\""
  st_set "$NN" started "\"$(date -u +%FT%TZ)\""
  ev "$NN" start "{\"body_blob\":\"$B\"}"
  echo "[WAIT_DISPATCH·暂停] 章 $NN 状态机启动（正文 blob ${B:0:12}）。"
  echo "下一步：出派工票＋网页投递；拿到写手交付评论 id 后："
  echo "  $0 resume $NN --dispatch-comment <id>"
  ;;

resume)
  NN="${2:?}"; NN=$(printf '%02d' $((10#$NN))); shift 2
  DC="${2:-}"
  [ "${1:-}" = "--dispatch-comment" ] || { echo "用法: resume <NN> --dispatch-comment <id>"; exit 1; }
  [ -z "$DC" ] && { echo "缺评论 id"; exit 1; }
  CUR=$(st_get_stage "$NN")
  case "$CUR" in
    WAIT_DISPATCH|EXTRACT|MECHECK|WAIT_REVIEW|GATE|WAIT_VERDICT|COMMIT_READY) ;;
    *) echo "章 $NN stage=$CUR 不可 resume"; exit 1;;
  esac
  # 分阶段恢复：WAIT_REVIEW/GATE/WAIT_VERDICT 不覆盖正文（只更新评论 id）；其余重走提取
  if [ "$CUR" = "WAIT_REVIEW" ] || [ "$CUR" = "GATE" ] || [ "$CUR" = "WAIT_VERDICT" ]; then
    st_set "$NN" dispatch_comment "$DC"
    ev "$NN" resume_review "{"comment":$DC,"from":"$CUR"}"
    echo "[WAIT_REVIEW] 章 $NN 保持语义验收阶段（正文不覆盖）。完成验收后：$0 check $NN"
    exit 0
  fi
  B_NOW=$(body_blob "$NN"); B_OLD=$(python3 -c "import json;print(json.load(open('$LEDGER_JSON')).get('$NN',{}).get('body_blob',''))" 2>/dev/null)
  if [ "$B_NOW" != "$B_OLD" ]; then
    st_set "$NN" body_blob "\"$B_NOW\""
    ev "$NN" body_changed "{\"old\":\"$B_OLD\",\"new\":\"$B_NOW\"}"
    echo "[resume] 正文 blob 已变化（旧验收失效）：$B_OLD -> $B_NOW"
  fi
  st_set "$NN" dispatch_comment "$DC"
  st_set "$NN" stage '"EXTRACT"'
  ev "$NN" dispatch_confirmed "{\"comment\":$DC}"
  echo "[EXTRACT] 从评论 $DC 提取正文……"
  EXOUT=$(python3 - "$DC" "$ROOT" << 'PY'
import json, subprocess, pathlib, re, sys
cid, root = sys.argv[1], sys.argv[2]
M = pathlib.Path(root, "projects/001_空心纪元/manuscript/第一卷_重写版v4"); M.mkdir(parents=True, exist_ok=True)
body = subprocess.run(["gh","api",f"repos/jacjackai/gpt-novel/issues/comments/{cid}","--jq",".body"],capture_output=True,text=True).stdout
lines = body.split("\n")
start = next((i for i,l in enumerate(lines) if re.match(r'#\s*第.{1,4}章', l)), None)
if start is None:
    print("FAIL"); sys.exit(2)
title = lines[start]
m = re.search(r'第(\d+)章', title)
num = m.group(1).zfill(2) if m else "??"
text = "\n".join(lines[start:]).strip() + "\n"
(M / f"第{num}章.md").write_text(text, encoding="utf-8")
print(f"OK 第{num}章 {len(re.sub(chr(92)+'s','',text))}字")
PY
) || { echo "[FATAL] 提取失败——状态停在 EXTRACT"; exit 1; }
  echo "$EXOUT"
  case "$EXOUT" in
    OK*) st_set "$NN" stage '"WAIT_REVIEW"'; ev "$NN" extracted '{}'
    echo "[WAIT_REVIEW·暂停] 提取完成。AI 做语义验收（对话八项＋四问＋判词，写入对话验收记录并绑定正文 blob），完成后："
    echo "  $0 check $NN";;
    *) echo "提取异常，停在 EXTRACT";;
  esac
  ;;

check)
  NN="${2:?}"; NN=$(printf '%02d' $((10#$NN)))
  ST=$(st_get_stage "$NN")
  case "$ST" in WAIT_REVIEW|GATE|WAIT_VERDICT) ;; *) echo "章 $NN stage=$ST——check 须在语义验收之后（先 resume）"; exit 1;; esac
  DC=$(python3 -c "import json;print(json.load(open('$LEDGER_JSON')).get('$NN',{}).get('dispatch_comment',0))" 2>/dev/null || echo 0)
  [ "$DC" = "0" ] && { echo "章 $NN 无派工评论 id（先 resume）"; exit 1; }
  echo "[GATE] 运行验收闸（stdout=JSON 判定；进度走 stderr 并存档）……"
  GERR="$LEDGER/last_gate_stderr_$NN.log"
  GOUT=$(python3 "$SCRIPTS/acceptance_check.py" --num "$NN" --root "$ROOT" --proj "$PROJ" --ticket 31 --dispatch-comment "$DC" 2>"$GERR"); RC=$?
  VERDICT=$(printf '%s' "$GOUT" | python3 -c "import sys,json
try: print(json.load(sys.stdin).get('verdict','ERR'))
except Exception: print('ERR')" 2>/dev/null || echo ERR)
  echo "$GOUT" | tail -5
  case "$VERDICT" in
    PASS) st_set "$NN" stage '"WAIT_VERDICT"'; st_set "$NN" gate '"PASS"'; ev "$NN" gate_pass "{\"run_id\":\"$(printf '%s' "$GOUT" | python3 -c 'import sys,json; print(json.load(sys.stdin).get("run_id",""))' 2>/dev/null)\"}"
       echo "[WAIT_VERDICT·暂停] 闸 PASS。验收席确认判词并执行真实 git commit 后：$0 committed $NN" ;;
    REVIEW_REQUIRED) echo "REVIEW_REQUIRED：语义判词未签字——人工判后重跑 check。"; exit 2 ;;
    BLOCKED) echo "BLOCKED：缺证据，按缺项补齐后重跑 check。"; exit 1 ;;
    *) echo "[GATE-ERROR] gate runner rc=$RC - not a state. stderr: $GERR"; exit 3 ;;
  esac
  exit 0
  ;;

committed)
  NN="${2:?}"; NN=$(printf '%02d' $((10#$NN)))
  G=$(st_get_stage "$NN")
  case "$G" in WAIT_VERDICT|GATE|GATE_PASS) ;; *) echo "章 $NN stage=$G——须先过闸"; exit 1;; esac
  HEAD=$(git -C "$ROOT" rev-parse HEAD)
  HEADB=$(git -C "$ROOT" show "HEAD:$PROJ/manuscript/第一卷_重写版v4/第${NN}章.md" 2>/dev/null | git -C "$ROOT" hash-object --stdin)
  LB=$(python3 -c "import json;print(json.load(open('$LEDGER_JSON')).get('$NN',{}).get('body_blob',''))" 2>/dev/null)
  [ "$HEADB" = "$LB" ] || { echo "拒绝：HEAD 中第${NN}章 blob 与验收时 blob 不一致——先重新验收"; exit 1; }
  st_set "$NN" stage '"COMMITTED"'
  st_set "$NN" commit "\"$HEAD\""
  ev "$NN" committed "{\"head\":\"$HEAD\",\"body_blob\":\"$HEADB\"}"
  echo "[COMMITTED] 章 $NN 对应真实 commit $HEAD（blob 比对一致）。"
  ;;

rebuild)
  ensure_dirs
  python3 - "$EVENTS" "$LEDGER_JSON" << 'PY'
import json, sys
evs, out = sys.argv[1], sys.argv[2]
d = {}
try:
    lines = open(evs, encoding="utf-8").readlines()
except Exception as e:
    print(f"[FATAL] events 不可读: {e}", file=sys.stderr); sys.exit(9)
for ln, line in enumerate(lines, 1):
    try:
        e = json.loads(line)
    except Exception as ex:
        print(f"[FATAL] events 第 {ln} 行损坏（fail-closed，不静默跳过）: {ex}", file=sys.stderr); sys.exit(9)
    ch = e.get("chapter")
    if not ch: continue
    d.setdefault(ch, {})
    t = e["event"]
    if t == "start":
        d.setdefault(ch, {})
        if "stage" not in d[ch]: d[ch]["stage"] = "WAIT_DISPATCH"  # start 只初始化，不覆盖已有推进（历史回填场景）
        if e["detail"].get("body_blob"): d[ch]["body_blob"] = e["detail"]["body_blob"]
    elif t == "body_changed":
        d[ch]["body_blob"] = e["detail"].get("new"); d[ch]["stage"] = "EXTRACT"
        d[ch]["gate"] = None  # 正文变更→旧验收失效
    elif t == "dispatch_confirmed":
        d[ch]["stage"] = "EXTRACT"; d[ch]["dispatch_comment"] = e["detail"].get("comment")
    elif t == "extracted": d[ch]["stage"] = "WAIT_REVIEW"
    elif t == "acceptance_check":
        d[ch]["last_run_id"] = e.get("run_id"); d[ch]["last_verdict"] = e.get("verdict")
        bb = (e.get("detail") or {}).get("body_blob")
        if bb: d[ch]["body_blob"] = bb
    elif t == "gate_pass":
        d[ch]["stage"] = "WAIT_VERDICT"; d[ch]["gate"] = "PASS"; d[ch]["gate_run_id"] = e["detail"].get("run_id")
    elif t == "gate_signed":
        d[ch]["gate_signed_by"] = e["detail"].get("by"); d[ch]["stage"] = "GATE_PASS"
    elif t == "body_changed":
        d[ch]["body_blob"] = e["detail"].get("new"); d[ch]["gate"] = None
        d[ch].pop("gate_signed_by", None); d[ch]["stage"] = "EXTRACT"
    elif t == "committed": d[ch]["stage"] = "COMMITTED"; d[ch]["commit"] = e["detail"].get("head")
json.dump(d, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ledger 已由 events 回放重建")
PY
  ;;

status)
  if [ -n "${2:-}" ]; then NN=$(printf '%02d' $((10#$2))); python3 -c "import json;print(json.dumps(json.load(open('$LEDGER_JSON')).get('$NN',{}),ensure_ascii=False,indent=1))" 2>/dev/null || echo none; else python3 -c "
import json
d=json.load(open('$LEDGER_JSON'))
for k,v in sorted(d.items()): print(k, v.get('stage','?'), 'gate='+str(v.get('gate','-')))" 2>/dev/null; fi
  ;;

*) echo "用法: $0 start <NN> | resume <NN> --dispatch-comment <id> | check <NN> | committed <NN> | rebuild | status [NN]"; exit 1;;
esac
