#!/usr/bin/env bash
# chapter_pipeline.sh v3 — 章节生命周期状态机（2026-11-15，issue #33 复审 P0-1/2/3/4/5/6/8 修复版）
#
# 架构（GPT 复审定案）：**events-first**——events.jsonl 是唯一审计事实，ledger.json 是其投影；
# 状态只能由经过验证的证据推进。所有状态变更＝先追加事件（失败即停）→再投影。
# 三个暂停点：WAIT_DISPATCH（等网页派工）／WAIT_REVIEW（等语义验收）／WAIT_VERDICT（等判词提交授权）。
# 并发：flock 单写者锁；ledger 原子写（tmp+rename）。
set -uo pipefail
# bash 3.2 + UTF-8 locale 潜伏 bug：case 块里中文字符串与 $VAR 混排时误读变量名（实测
# 「章 $NN stage=$CUR——…」在 en_US.UTF-8 下报 CUR: unbound；LC_ALL=C 正常）。锁 C locale。
export LC_ALL=C
export PYTHONIOENCODING=utf-8  # 2026-11-16：C locale 下 python 内嵌输出中文路径（章文件名）须显式 utf-8
export PATH="$HOME/.local/bin:$PATH"
# 2026-11-17 复审 A6：ROOT 优先取 GPT_NOVEL_ROOT 环境变量——从安装位（~/.agents/skills/…）调用时
# 脚本位置推导会指到错误根目录（fail-closed 报未配置但不可用）；显式 export GPT_NOVEL_ROOT=<项目根> 即修复。
ROOT="${GPT_NOVEL_ROOT:-$(cd "$(dirname "$0")/../../.." && pwd)}"
# 2026-11-16 全面审查 #35 F-01：项目专属值（PROJ/正文目录/章文件名/repo/票号）全部外置到
# 项目管线配置 pipeline_config.json（各项目 ledger/ 下一份；通用层不带任何作品默认值）。
# 显式：PIPELINE_CONFIG=/path 可指定；缺省自动搜 <root>/projects/*/ledger/pipeline_config.json，
# 多份或缺失 → fail-closed 报「未配置」（退出码 3）。
resolve_config() {
  local cfg="${PIPELINE_CONFIG:-}"
  if [ -z "$cfg" ]; then
    local hits n; hits=$(ls "$ROOT"/projects/*/ledger/pipeline_config.json 2>/dev/null); n=$(echo "$hits" | grep -c . || true)
    if [ "$n" -ne 1 ]; then echo "[FATAL] 未配置：pipeline_config.json 命中 $n 份（须唯一；多项目请设 PIPELINE_CONFIG）" >&2; exit 3; fi
    cfg="$hits"
  fi
  [ -f "$cfg" ] || { echo "[FATAL] 未配置：$cfg 不存在" >&2; exit 3; }
  CFG_PATH="$cfg"
  PROJ=$(python3 - "$cfg" << 'PY' || { echo "[FATAL] 未配置：config 必备字段缺失（project/repo/manuscript_dir/chapter_file/card_dir/card_file）" >&2; exit 3; }
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
missing = [k for k in ("project", "repo", "manuscript_dir", "chapter_file", "card_dir", "card_file") if not d.get(k)]
if missing:
    sys.stderr.write("缺字段: " + ",".join(missing) + "\n"); sys.exit(1)
print(d["project"])
PY
)
  REPO=$(python3 -c "import json;print(json.load(open('$cfg',encoding='utf-8'))['repo'])")
  CFG_MS=$(python3 -c "import json;print(json.load(open('$cfg',encoding='utf-8'))['manuscript_dir'])")
  CFG_CARD_DIR=$(python3 -c "import json;print(json.load(open('$cfg',encoding='utf-8'))['card_dir'])")
  TICKET=$(python3 -c "import json;print(json.load(open('$cfg',encoding='utf-8')).get('ticket',0))")
}
resolve_config
LEDGER="$ROOT/$PROJ/ledger"
EVENTS="$LEDGER/events.jsonl"
LEDGER_JSON="$LEDGER/ledger.json"
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"  # 2026-11-17 复审 A6：scripts 相对脚本自身位置（真源/安装位均自洽），不随 GPT_NOVEL_ROOT/ROOT 变
LOCK="$LEDGER/.lock"

chapter_path() { python3 -c "import json;print(json.load(open('$CFG_PATH',encoding='utf-8'))['chapter_file'].format(num=int('$1')))"; }
card_path() { python3 -c "import json;print(json.load(open('$CFG_PATH',encoding='utf-8'))['card_file'].format(num=int('$1')))"; }

ensure_dirs() { mkdir -p "$LEDGER" "$LEDGER/runs"; [ -f "$EVENTS" ] || : > "$EVENTS"; }

# ---- 核心原语：append_event（events-first；失败即停） ----
append_event() { # append_event <chapter> <event> <detail-json>
  ensure_dirs
  python3 - "$1" "$2" "$3" "$EVENTS" << 'PY' || { echo "[FATAL] 事件追加失败——状态推进被阻止（events-first fail-closed）" >&2; exit 9; }
import json, sys, os
from datetime import datetime, timezone
ch, ev, de, path = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
rec = {"ts": datetime.now(timezone.utc).isoformat(), "chapter": ch, "event": ev,
       "detail": json.loads(de) if de else {}}
# 追加模式（保留全部历史事件）——不用 tmp/replace（tmp 只含新事件，replace 会销毁历史）
with open(path, "a", encoding="utf-8") as f:
    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    f.flush(); os.fsync(f.fileno())
PY
}

# ---- 投影：events → ledger（唯一合法的 ledger 写入方式） ----
project_ledger() {
  ensure_dirs
  python3 - "$EVENTS" "$LEDGER_JSON" << 'PY' || { echo "[FATAL] ledger 投影失败——状态推进被阻止" >&2; exit 9; }
import json, sys, os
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
        print(f"[FATAL] events 第 {ln} 行损坏（fail-closed）: {ex}", file=sys.stderr); sys.exit(9)
    ch = e.get("chapter")
    if not ch: continue
    d.setdefault(ch, {})
    t = e["event"]; det = e.get("detail") or {}
    if t == "start":
        if "stage" not in d[ch]:
            d[ch]["stage"] = "WAIT_DISPATCH"
        if det.get("body_blob"): d[ch]["body_blob"] = det["body_blob"]
    elif t == "dispatch_confirmed":
        d[ch]["stage"] = "EXTRACT"
        dc = det.get("delivery_comment") or det.get("comment")
        d[ch]["delivery_comment"] = dc
        d[ch]["dispatch_comment"] = dc  # 旧字段兼容（2026-11-17 A2 改名前的读法）
    elif t == "extracted":
        d[ch]["stage"] = "WAIT_REVIEW"
        if det.get("body_blob"): d[ch]["body_blob"] = det["body_blob"]  # 提取后新 blob 写回（P0-3）
    elif t == "body_changed":
        d[ch]["body_blob"] = det.get("new"); d[ch]["stage"] = "EXTRACT"
        d[ch]["gate"] = None; d[ch].pop("gate_signed_by", None)
        d[ch].pop("gate_run_id", None); d[ch].pop("last_run_id", None)
        d[ch].pop("last_verdict", None); d[ch].pop("commit", None)  # P1-3：下游全清
    elif t == "hands_on_done":
        d[ch]["stage"] = "WAIT_REVIEW"  # 手动干预完成，保持语义验收阶段
    elif t == "reverify":
        d[ch]["stage"] = "WAIT_REVIEW"
        for k in ("gate", "gate_run_id", "gate_signed_by", "commit", "last_run_id", "last_verdict"):
            d[ch].pop(k, None)  # 已提交章再验收：下游全清，须重过闸＋重 commit
    elif t == "acceptance_check":
        d[ch]["last_run_id"] = e.get("run_id"); d[ch]["last_verdict"] = e.get("verdict")
        if det.get("body_blob"): d[ch]["body_blob"] = det["body_blob"]
        if e.get("verdict") != "PASS":
            # GPT 第四轮：非 PASS 验收使旧 gate 失效——旧 PASS/签字/commit 不得残留被误读为当前
            d[ch]["stage"] = "WAIT_REVIEW"
            for k in ("gate", "gate_run_id", "gate_signed_by", "commit"):
                d[ch].pop(k, None)
    elif t == "gate_pass":
        d[ch]["stage"] = "WAIT_VERDICT"; d[ch]["gate"] = "PASS"; d[ch]["gate_run_id"] = det.get("run_id")
    elif t == "gate_signed":
        d[ch]["gate_signed_by"] = det.get("by"); d[ch]["stage"] = "GATE_PASS"
    elif t == "committed":
        d[ch]["stage"] = "COMMITTED"; d[ch]["commit"] = det.get("head")
tmp = out + ".tmp"
json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
os.replace(tmp, out)  # 原子写
PY
}

# 状态变更统一入口：先事件后投影（P1-2 events-first）
mutate() { # mutate <chapter> <event> <detail-json>
  append_event "$@"
  project_ledger
}

st() { # st <chapter> <key> —— 从投影读
  python3 -c "import json,sys; d=json.load(open('$LEDGER_JSON')); print(json.dumps(d.get('$1',{}).get('$2','')))" 2>/dev/null || echo '""'
}
stage_of() { python3 -c "import json;print(json.load(open('$LEDGER_JSON')).get('$1',{}).get('stage','none'))" 2>/dev/null || echo none; }
body_blob() { git -C "$ROOT" hash-object "$ROOT/$PROJ/$CFG_MS/$(chapter_path "$1")" 2>/dev/null | head -c 40; }

with_lock() { # 单写者锁（mkdir 原子锁，macOS 兼容；15s 自旋超时）
  local n=0
  while ! mkdir "$LOCK" 2>/dev/null; do
    n=$((n+1)); [ $n -gt 150 ] && { echo "[FATAL] 锁等待超时"; exit 9; }
    sleep 0.1
  done
  "$@"
  local rc=$?
  rmdir "$LOCK" 2>/dev/null
  return $rc
}

cmd="${1:-}"; case "$cmd" in

start)
  with_lock "$0" _start "${2:?用法: start <NN>}" ;;
_start)
  NN="$2"; NN=$(printf '%02d' $((10#$NN)))
  ensure_dirs
  CUR=$(stage_of "$NN")
  if [ "$CUR" != "none" ]; then echo "章 $NN 已在台账（stage=${CUR}）"; exit 1; fi
  # 2026-11-17：派工前规划依赖闸。缺 registry / card metadata / 完整依赖声明均 fail-closed。
  CARD_PATH="$ROOT/$PROJ/$CFG_CARD_DIR/$(card_path "$NN")"
  PLANNING_STATE="$LEDGER/planning_state.json"
  python3 "$SCRIPTS/check_planning_dependencies.py" --state "$PLANNING_STATE" --card "$CARD_PATH" --chapter "$NN" || {
    echo "[BLOCKED] 规划事实依赖未通过；不创建 WAIT_DISPATCH，不派工。" >&2
    exit 2
  }
  # 每次 start 都必须消费 dispatch_preflight；正文不存在时记录绑定 body_state=absent/body_sha256=null，
  # 只授权进入写作派工，不代表正文语义审查通过。
  BODY_PATH="$ROOT/$PROJ/$CFG_MS/$(chapter_path "$NN")"
  B=$(body_blob "$NN")
  REVIEW_RECORD="$LEDGER/review_records/$(python3 - "$CARD_PATH" << 'PY'
import json,re,sys
s=open(sys.argv[1],encoding="utf-8").read()
m=re.search(r"<!--\s*planning-dependencies:\s*(.*?)\s*-->",s,re.S)
if not m: sys.exit(2)
aid=json.loads(m.group(1))["artifact_id"]
if not isinstance(aid,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",aid) or ".." in aid: sys.exit(2)
print(aid)
PY
).json"
  python3 "$SCRIPTS/check_review_record.py" --state "$PLANNING_STATE" --card "$CARD_PATH" --body "$BODY_PATH" --record "$REVIEW_RECORD" --config "$CFG_PATH" --repo "$REPO" --ticket "$TICKET" --chapter "$NN" --scope dispatch_preflight || {
    echo "[BLOCKED] dispatch_preflight 审查记录缺失或未通过；不写 start event。" >&2
    exit 2
  }
  if [ -n "$B" ]; then
    append_event "$NN" start "{\"body_blob\":\"$B\"}"; project_ledger
    echo "[WAIT_DISPATCH·暂停] 章 $NN 启动（现有正文 blob ${B:0:12}）。写手交付评论就绪后："
  else
    append_event "$NN" start "{}"; project_ledger
    echo "[WAIT_DISPATCH·暂停] 章 $NN 启动（正文未提取，待写手交付）。写手交付评论就绪后："
  fi
  echo "  $0 resume $NN --delivery-comment <id>"
  ;;

resume)
  with_lock "$0" _resume "${2:?}" "${3:-}" "${4:-}" ;;
_resume)
  NN="$2"; NN=$(printf '%02d' $((10#$NN)))
  # 2026-11-17 复审 A2：参数改名义 --delivery-comment（写手交付评论，携带正文）；
  # --dispatch-comment 保留为兼容别名。派工票评论（dispatch）与交付评论（delivery）自此分离。
  case "${3:-}" in
    --delivery-comment|--dispatch-comment) DC="${4:-}" ;;
    *) echo "用法: resume <NN> --delivery-comment <id>（旧名 --dispatch-comment 兼容）"; exit 1 ;;
  esac
  [ -z "$DC" ] && { echo "缺评论 id"; exit 1; }
  ensure_dirs
  CUR=$(stage_of "$NN")
  case "$CUR" in
    WAIT_DISPATCH|EXTRACT|WAIT_REVIEW|WAIT_VERDICT|GATE_PASS|COMMITTED) ;;
    *) echo "章 $NN stage=$CUR 不可 resume"; exit 1;;
  esac
  # P0-2：**所有阶段**统一先做正文 blob 检测（变化即失效全下游）
  B_NOW=$(body_blob "$NN"); B_OLD=$(st "$NN" body_blob | tr -d '"')
  if [ "$B_NOW" != "$B_OLD" ]; then
    append_event "$NN" body_changed "{\"old\":\"$B_OLD\",\"new\":\"$B_NOW\"}"; project_ledger
    echo "[resume] 正文 blob 已变化——下游旧验收/签字全部失效：${B_OLD:0:12} -> ${B_NOW:0:12}"
  fi
  case "$(stage_of "$NN")" in
    COMMITTED)
      append_event "$NN" reverify "{\"from\":\"COMMITTED\",\"reason\":\"闸/记录升级或正文复核——回退 WAIT_REVIEW，须重过闸＋重 commit\"}"; project_ledger
      echo "[reverify] ch $NN COMMITTED back to WAIT_REVIEW"
      exit 0 ;;
  esac
  CUR=$(stage_of "$NN")  # body_changed/reverify 可能已回退阶段
  # 2026-11-17 复审 A5：WAIT_REVIEW/WAIT_VERDICT/GATE_PASS 下带**新**交付评论 id＝F 级改稿后的
  # 重新提取路径（旧版只记 note 退出，重提取须手工拷贝正文——ch02 v2 实测踩坑）；
  # 同一评论 id 复跑＝复核现场，保持 review note 行为。
  if [ "$CUR" = "WAIT_REVIEW" ] || [ "$CUR" = "WAIT_VERDICT" ] || [ "$CUR" = "GATE_PASS" ]; then
    DC_CUR=$(st "$NN" delivery_comment | tr -d '"')
    [ -n "$DC_CUR" ] || DC_CUR=$(st "$NN" dispatch_comment | tr -d '"')
    if [ -n "$DC_CUR" ] && [ "$DC" = "$DC_CUR" ]; then
      append_event "$NN" dispatch_review_note "{\"comment\":$DC}"; project_ledger
      append_event "$NN" resume_review "{\"comment\":$DC,\"from\":\"$CUR\"}"; project_ledger
      exit 0
    fi
    echo "[resume] 章 $NN stage=$CUR 收到新交付评论 ${DC}（≠ 当前 ${DC_CUR:-无}）——重新提取（旧验收/签字随之失效）"
  fi
  # WAIT_DISPATCH|EXTRACT（含上述新交付评论落下来的重新提取）走提取
  # P0-1：提取前校验评论属于本票且章号=NN（GitHub API + 标题双重绑定）
  V=$(python3 - "$DC" "$NN" "$ROOT" "$REPO" << 'PY'
import json, subprocess, re, sys
cid, nn, root, repo = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
r = subprocess.run(["gh","api",f"repos/{repo}/issues/comments/{cid}","--jq","{u:.issue_url,b:.body}"],capture_output=True,text=True)
if r.returncode != 0: print("BLOCKED: 评论不可达"); sys.exit(1)
d = json.loads(r.stdout)
if f"/issues/" not in d.get("u",""): print("BLOCKED: 评论不在本仓库"); sys.exit(1)
m = re.search(r"#\s*第\s*(\d+)\s*章", d.get("b",""))
if not m: print("BLOCKED: 评论缺章标题行"); sys.exit(1)
if m.group(1).zfill(2) != nn: print(f"BLOCKED: 评论章号 {m.group(1)} ≠ 目标章 {nn}（防验错旧正文）"); sys.exit(1)
print("OK")
PY
) || { echo "$V"; exit 1; }
  case "$V" in
    OK*) ;;
    BLOCKED*) echo "$V"; exit 1 ;;
    *) echo "$V"; exit 1 ;;
  esac
  append_event "$NN" dispatch_confirmed "{\"delivery_comment\":$DC,\"comment\":$DC}"; project_ledger
  # 2026-11-17 复审 A3：提取统一走唯一合法提取器 check_chapter_source.py --card（作者归属硬闸：
  # 自带章标题绑定/交付标记截断/最短长度校验）；pipeline 保留 P0-1 前置校验＋临时文件＋原子替换＋blob 登记，
  # 来源评论 id 落 dispatch_confirmed 事件（events-first 审计链）。
  ETMP=$(mktemp /tmp/chapter_extract.XXXXXX)
  if ! python3 "$SCRIPTS/check_chapter_source.py" --issue "$TICKET" --repo "$REPO" --comment-id "$DC" --card --chapter $((10#$NN)) --stdout > "$ETMP"; then
    echo "[FATAL] 提取失败（check_chapter_source rc≠0，fail-closed）"; rm -f "$ETMP"; exit 9
  fi
  [ -s "$ETMP" ] || { echo "[FATAL] 提取产物为空（fail-closed）"; rm -f "$ETMP"; exit 9; }
  NB=$(git -C "$ROOT" hash-object "$ETMP")
  DEST="$ROOT/$PROJ/$CFG_MS/$(chapter_path "$NN")"
  B_OLD=$(st "$NN" body_blob | tr -d '"')
  if [ "$NB" != "$B_OLD" ]; then
    append_event "$NN" body_changed "{\"old\":\"$B_OLD\",\"new\":\"$NB\"}"; project_ledger  # P0-3：提取即登记新 blob
  fi
  mkdir -p "$(dirname "$DEST")"; mv "$ETMP" "$DEST"   # 原子替换
  append_event "$NN" extracted "{\"body_blob\":\"$NB\"}"; project_ledger
  echo "[WAIT_REVIEW·暂停] 提取完成（新 blob ${NB}_12位已写回台账）。"
  echo "AI 语义验收（对话八项＋四问＋判词，绑 body-blob: ${NB}_完）完成后：$0 check $NN"
  ;;

check)
  with_lock "$0" _check "${2:?}" ;;
_check)
  NN="$2"; NN=$(printf '%02d' $((10#$NN)))
  DC=$(st "$NN" delivery_comment | tr -d '"')
  [ -n "$DC" ] || DC=$(st "$NN" dispatch_comment | tr -d '"')
  [ -z "$DC" ] || [ "$DC" = "0" ] && { echo "章 $NN 无交付评论 id"; exit 1; }
  CUR=$(stage_of "$NN")
  case "$CUR" in WAIT_REVIEW|WAIT_VERDICT|GATE_PASS) ;; *) echo "章 $NN stage=${CUR}——check 须在语义验收阶段后"; exit 1;; esac
  # P1 #45：正文审查记录必须在 acceptance_check 之前验证；
  # acceptance_check 自身会写事件，因此该校验失败必须保持 events/ledger 零变化。
  BODY_PATH="$ROOT/$PROJ/$CFG_MS/$(chapter_path "$NN")"
  CARD_PATH="$ROOT/$PROJ/$CFG_CARD_DIR/$(card_path "$NN")"
  REVIEW_RECORD="$LEDGER/review_records/$(python3 - "$CARD_PATH" << 'PY'
import json,re,sys
s=open(sys.argv[1],encoding="utf-8").read()
m=re.search(r"<!--\s*planning-dependencies:\s*(.*?)\s*-->",s,re.S)
if not m: sys.exit(2)
aid=json.loads(m.group(1))["artifact_id"]
if not isinstance(aid,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}",aid) or ".." in aid: sys.exit(2)
print(aid)
PY
).json"
  python3 "$SCRIPTS/check_review_record.py" --state "$LEDGER/planning_state.json" --card "$CARD_PATH" --body "$BODY_PATH" --record "$REVIEW_RECORD" --config "$CFG_PATH" --repo "$REPO" --ticket "$TICKET" --chapter "$NN" --scope manuscript_review || {
    echo "[BLOCKED] reviewer manuscript_review 记录未通过；不写 acceptance_check/gate_pass event。" >&2
    exit 2
  }
  echo "[GATE] 运行验收闸……"
  GERR="$LEDGER/last_gate_stderr_$NN.log"
  GOUT=$(python3 "$SCRIPTS/acceptance_check.py" --num "$NN" --root "$ROOT" --config "$CFG_PATH" --ticket "$TICKET" --dispatch-comment "$DC" 2>"$GERR"); RC=$?
  VERDICT=$(printf '%s' "$GOUT" | python3 -c "import sys,json
try: print(json.load(sys.stdin).get('verdict','ERR'))
except Exception: print('ERR')" 2>/dev/null || echo ERR)
  echo "$GOUT" | tail -5
  # 退出码传播（P1 复审项）：不吞闸状态
  case "$VERDICT" in
    PASS) GD=$(printf '%s' "$GOUT" | python3 -c 'import sys,json
d = json.load(sys.stdin)
print(json.dumps({"run_id": d.get("run_id",""), "body_blob": d.get("body_blob",""), "checker_sha": d.get("checker_sha","")}, ensure_ascii=False))' 2>/dev/null || echo '{}')
       append_event "$NN" gate_pass "$GD"; project_ledger
       echo "[WAIT_VERDICT·暂停] 闸 PASS。验收席判词确认并真实 commit 后：$0 committed $NN"; exit 0 ;;
    REVIEW_REQUIRED) echo "REVIEW_REQUIRED：语义判词未签（checker 变更或候选未核）——人工处理后重跑。"; exit 2 ;;
    BLOCKED) echo "BLOCKED：缺证据。"; exit 1 ;;
    *) echo "[GATE-ERROR] rc=$RC verdict=$VERDICT"; exit 3 ;;
  esac
  ;;

committed)
  with_lock "$0" _committed "${2:?}" ;;
_committed)
  NN="$2"; NN=$(printf '%02d' $((10#$NN)))
  G=$(stage_of "$NN")
  case "$G" in WAIT_VERDICT|GATE_PASS) ;; *) echo "章 $NN stage=${G}——须先过闸"; exit 1;; esac
  HEAD=$(git -C "$ROOT" rev-parse HEAD)
  HEADB=$(git -C "$ROOT" show "HEAD:$PROJ/$CFG_MS/$(chapter_path "$NN")" 2>/dev/null | git -C "$ROOT" hash-object --stdin)
  LB=$(st "$NN" body_blob | tr -d '"')
  [ "$HEADB" = "$LB" ] || { echo "拒绝：HEAD 章 blob ≠ 验收绑定 blob——先重新验收"; exit 1; }
  # GPT 第四轮：committed 须同时校验 最近验收＝PASS 且 run 与 gate 一致（非 PASS/过期验收不得提交）
  LV=$(st "$NN" last_verdict | tr -d '"'); LRI=$(st "$NN" last_run_id | tr -d '"'); GRI=$(st "$NN" gate_run_id | tr -d '"')
  [ "$LV" = "PASS" ] || { echo "拒绝：最近验收 verdict=${LV}（须 PASS）——先重过闸"; exit 1; }
  [ -n "$LRI" ] && [ "$LRI" = "$GRI" ] || { echo "拒绝：last_run $LRI ≠ gate_run ${GRI}（签字与最近验收不同 run）——先重过闸"; exit 1; }
  append_event "$NN" committed "{\"head\":\"$HEAD\",\"body_blob\":\"$HEADB\"}"; project_ledger
  echo "[COMMITTED] 章 $NN ↔ 真实 commit ${HEAD}（blob 一致）。"
  ;;

rebuild) with_lock "$0" _rebuild ;;
_rebuild) ensure_dirs; project_ledger; echo "ledger 已由 events 投影重建";;

status)
  if [ -n "${2:-}" ]; then NN=$(printf '%02d' $((10#$2))); python3 -c "import json;print(json.dumps(json.load(open('$LEDGER_JSON')).get('$NN',{}),ensure_ascii=False,indent=1))" 2>/dev/null || echo none; else python3 -c "
import json
d=json.load(open('$LEDGER_JSON'))
for k,v in sorted(d.items()): print(k, v.get('stage','?'), 'gate='+str(v.get('gate','-')))" 2>/dev/null; fi
  ;;

*) echo "用法: $0 start <NN> | resume <NN> --dispatch-comment <id> | check <NN> | committed <NN> | rebuild | status [NN]（用法错退出码 3，与 checker 约定一致；状态错仍 1/2）" >&2; exit 3;;
esac
