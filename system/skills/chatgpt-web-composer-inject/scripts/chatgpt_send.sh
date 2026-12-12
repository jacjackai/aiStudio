#!/usr/bin/env bash
# chatgpt_send.sh — bsk 驱动 ChatGPT 网页 composer：注入 → 标记回读 →（--send）发送。默认 dry-run。
# ⚠ 2026-11-06 起本脚本的注入/清场走 execCommand，在 bsk 0.4.2 下会被记成人类输入并永久收回控制权
#   （见 SKILL.md §4 更正），**不得再用于真实投递**。现行投递用 novel-chapter-collab/scripts/nudge.sh
#   （原生 fill 路径）；本脚本仅留作历史复现。
# 配方与判据出自 2026-10-13 实测（SKILL.md §3-§6）；判据优先于选择器。
# 退出码：0 成功 | 2 会话/环境故障 | 3 回读校验失败 | 4 发送被阻塞 | 5 页面状态异常 | 6 用法错误。
set -u

SESS="" FILE="" URL="" BEGIN="" END="" SEND=0 KEEP_DRAFT=0

usage() {
cat <<'EOF'
Usage: chatgpt_send.sh --session <CODE> --file <TEXT_FILE> [options]

  --session <CODE>   bsk 4 位会话短码（非 window id）
  --file <PATH>      注入的 UTF-8 文本文件
  --url <URL>        可选，先导航到该会话 URL
  --begin <MARK>     可选，回读校验起始标记（如 QODER_REPORT_BEGIN）
  --end <MARK>       可选，回读校验结束标记（如 QODER_REPORT_END）
  --send             显式发送；缺省 dry-run（注入+回读后停止）
  --keep-draft       保留 composer 已有草稿（默认清空后注入）

Exit: 0 成功 | 2 会话/环境故障 | 3 回读校验失败 | 4 发送被阻塞 | 5 页面状态异常 | 6 用法错误
EOF
exit 6
}

err() { echo "ERROR: $*" >&2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --session) SESS="${2:-}"; shift 2 ;;
    --file) FILE="${2:-}"; shift 2 ;;
    --url) URL="${2:-}"; shift 2 ;;
    --begin) BEGIN="${2:-}"; shift 2 ;;
    --end) END="${2:-}"; shift 2 ;;
    --send) SEND=1; shift ;;
    --keep-draft) KEEP_DRAFT=1; shift ;;
    -h|--help) usage ;;
    *) err "未知参数: $1"; usage ;;
  esac
done
[ -n "$SESS" ] || { err "--session 必填"; usage; }
[ -n "$FILE" ] || { err "--file 必填"; usage; }
[ -f "$FILE" ] || { err "文件不存在: $FILE"; exit 6; }

# bsk evaluate 封装：stdout = JS 返回值；bsk 失败即 exit 2 并给恢复提示
ev() {
  local out rc
  out=$(bsk evaluate --session "$SESS" --json --quiet "$1" 2>&1); rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "$out" >&2
    err "bsk evaluate 失败(rc=$rc)。会话可能暴毙：bsk session list / bsk browsers 看现状，bsk session start 重开（新短码）。"
    exit 2
  fi
  printf '%s' "$out" | python3 -c '
import json, sys
raw = sys.stdin.read()
try:
    d = json.loads(raw)
except Exception:
    i = raw.find("{")
    d = json.loads(raw[i:]) if i >= 0 else {}
v = d.get("value", "")
print(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))'
}

inner() {  # inner <json-string> <py-expr> —— 从内层 JSON 取字段
  printf '%s' "$1" | VALUE="$2" python3 -c '
import json, sys, os
try:
    d = json.loads(sys.stdin.read())
except Exception:
    print("PARSE_ERR"); raise SystemExit
print(eval(os.environ["VALUE"], {"d": d, "json": json}))'
}

# 判据：可见 composer（offsetParent 真）必须恰好 1 个
ENUM_JS='(() => { const ces = [...document.querySelectorAll("form [contenteditable=true]")].filter(el => el.offsetParent ? true : false); return JSON.stringify({visible: ces.length, forms: [...document.querySelectorAll("form")].map(f => { const ce = f.querySelector("[contenteditable=true]"); return ce ? {len: ce.textContent.length, visible: ce.offsetParent ? true : false} : null; })}); })()'

READBACK_JS='(() => { const ces = [...document.querySelectorAll("form [contenteditable=true]")].filter(el => el.offsetParent ? true : false); if (ces.length === 1) { const t = ces[0].textContent; return JSON.stringify({len: t.length, text: t}); } return JSON.stringify({visible: ces.length}); })()'

ev '1+1' > /dev/null   # 探活；失败即 exit 2 带恢复提示

if [ -n "$URL" ]; then
  bsk navigate --session "$SESS" "$URL" > /dev/null 2>&1 || { err "navigate 失败: $URL"; exit 2; }
fi

# 等 composer 就位（最多 ~15s）
VIS=""
for i in 1 2 3 4 5 6 7 8 9 10; do
  RES=$(ev "$ENUM_JS") || exit 2
  VIS=$(inner "$RES" 'd.get("visible", -1)')
  [ "$VIS" = "1" ] && break
  [ -n "$URL" ] && sleep 1.5
done
if [ "$VIS" != "1" ]; then
  echo "$RES"
  err "可见 composer 数量=${VIS}（预期 1）。页面未加载完 / 非会话页 / UI 改版。刷新或核对 URL（SKILL.md §3）。"
  exit 5
fi
echo '{"step":"composer_ready","visible":1}'

# 清陈稿（默认）
if [ "$KEEP_DRAFT" -eq 0 ]; then
  CLEAR_JS='(() => { const ces = [...document.querySelectorAll("form [contenteditable=true]")].filter(el => el.offsetParent ? true : false); if (ces.length === 1) { const ce = ces[0]; ce.focus(); document.execCommand("selectAll", false, null); document.execCommand("insertText", false, ""); if (ce.textContent.length > 0) { ce.textContent = ""; ce.dispatchEvent(new InputEvent("input", {bubbles: true})); } return JSON.stringify({len: ce.textContent.length}); } return JSON.stringify({visible: ces.length}); })()'
  RES=$(ev "$CLEAR_JS") || exit 2
  L=$(inner "$RES" 'd.get("len", -1)')
  if [ "$L" != "0" ]; then
    echo "$RES"
    err "清空草稿失败（len=${L}）。若草稿是有效载荷，用 --keep-draft 重跑。"
    exit 5
  fi
  echo '{"step":"cleared","len":0}'
fi

# 注入：base64 + TextDecoder + execCommand insertText
FILESIZE=$(wc -c < "$FILE" | tr -d ' ')
if [ "$FILESIZE" -gt 102400 ]; then
  err "文件 ${FILESIZE}B 超过单次注入建议上限 100KB，请拆分两步注入（SKILL.md §4）"
  exit 6
fi
B64=$(base64 < "$FILE" | tr -d '\n')
INJECT_JS='(() => { const b64 = "__B64__"; const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0)); const text = new TextDecoder().decode(bytes); const ces = [...document.querySelectorAll("form [contenteditable=true]")].filter(el => el.offsetParent ? true : false); if (ces.length === 1) { const ce = ces[0]; ce.focus(); const sel = window.getSelection(); const range = document.createRange(); range.selectNodeContents(ce); range.collapse(false); sel.removeAllRanges(); sel.addRange(range); const execOk = document.execCommand("insertText", false, text); return JSON.stringify({execOk: execOk, len: ce.textContent.length}); } return JSON.stringify({visible: ces.length}); })()'
INJECT_JS=${INJECT_JS/__B64__/$B64}
RES=$(ev "$INJECT_JS") || exit 2
EXEC_OK=$(inner "$RES" '1 if d.get("execOk") else 0')
if [ "$EXEC_OK" != "1" ]; then
  echo "$RES"
  err "execCommand insertText 未生效（SKILL.md §4）"
  exit 5
fi

# 回读校验：标记 + 去空白首尾比对（长度差为换行归一化，不比长度）
RES=$(ev "$READBACK_JS") || exit 2
VERIFY=$(printf '%s' "$RES" | FILE="$FILE" BEGIN="$BEGIN" END="$END" python3 -c '
import json, sys, os
d = json.loads(sys.stdin.read())
if "text" not in d:
    print(json.dumps({"pass": False, "reason": "visible_" + str(d.get("visible", "?"))}, ensure_ascii=False)); raise SystemExit
t = d["text"]
src = open(os.environ["FILE"], encoding="utf-8").read()
squash = lambda s: "".join(s.split())
checks = {"len": d["len"], "src_len": len(src)}
p = True
if os.environ["BEGIN"]:
    checks["hasBegin"] = os.environ["BEGIN"] in t or os.environ["BEGIN"] in squash(t)
    p = p and checks["hasBegin"]
if os.environ["END"]:
    checks["hasEnd"] = os.environ["END"] in t or os.environ["END"] in squash(t)
    p = p and checks["hasEnd"]
checks["head_ok"] = squash(t)[:60] == squash(src)[:60]
checks["tail_ok"] = squash(t)[-60:] == squash(src)[-60:]
checks["pass"] = p and checks["head_ok"] and checks["tail_ok"]
print(json.dumps(checks, ensure_ascii=False))')
echo "$VERIFY"
PASS=$(inner "$VERIFY" '1 if d.get("pass") else 0')
[ "$PASS" = "1" ] || { err "回读校验失败（标记/首尾不中）"; exit 3; }

# 发送
if [ "$SEND" -eq 1 ]; then
  SEND_JS='(() => { const forms = [...document.querySelectorAll("form")].filter(f => { const ce = f.querySelector("[contenteditable=true]"); return ce && ce.offsetParent ? true : false; }); if (forms.length === 1) { const f = forms[0]; let btn = f.querySelector("button[data-testid=send-button]"); if (btn === null) { const cands = [...f.querySelectorAll("button")].filter(b => (b.getAttribute("aria-label") || "").indexOf("发送") >= 0); btn = cands.length ? cands[cands.length - 1] : null; } if (btn === null) return JSON.stringify({ok: false, reason: "no_send_button"}); const disabled = btn.getAttribute("aria-disabled") === "true" || btn.disabled === true; if (disabled) return JSON.stringify({ok: false, reason: "send_disabled", banner: document.body.innerText.indexOf("聊天上下文已用完") >= 0, dialog: document.querySelector("[role=dialog]") ? true : false}); btn.click(); return JSON.stringify({ok: true}); } return JSON.stringify({ok: false, reason: "visible_" + forms.length}); })()'
  RES=$(ev "$SEND_JS") || exit 2
  REASON=$(inner "$RES" '("ok" if d.get("ok") else d.get("reason", "unknown"))')
  # 渲染竞态兜底：no_send_button 稍候后重试一次（SKILL.md §10：竞态窗口内 aria 兜底同样失败，需等重试）
  if [ "$REASON" = "no_send_button" ]; then
    echo "$RES"
    echo "[retry] no_send_button（渲染竞态疑似），3s 后重试一次（SKILL.md §10）"
    sleep 3
    RES=$(ev "$SEND_JS") || exit 2
    REASON=$(inner "$RES" '("ok" if d.get("ok") else d.get("reason", "unknown"))')
  fi
  case "$REASON" in
    ok) ;;
    send_disabled)
      echo "$RES"
      err "发送按钮 aria-disabled（dialog/横幅阻塞，SKILL.md §7）。草稿未丢，可稍后重试。"
      exit 4 ;;
    no_send_button|visible_*)
      echo "$RES"
      err "页面状态异常：${REASON}（SKILL.md §6/§10）"
      exit 5 ;;
    *)
      echo "$RES"
      err "发送失败：$REASON"
      exit 4 ;;
  esac
  # 确认 composerLen == 0
  for i in 1 2 3 4 5 6; do
    sleep 0.7
    RES=$(ev "$READBACK_JS") || exit 2
    L=$(inner "$RES" 'd.get("len", -1)')
    if [ "$L" = "0" ]; then
      echo '{"step":"sent","composerLen":0}'
      exit 0
    fi
  done
  RES=$(ev '(() => JSON.stringify({banner: document.body.innerText.indexOf("聊天上下文已用完") >= 0}))()') || RES='{"banner":"probe_failed"}'
  echo "$RES"
  err "点击后 composer 未清空。banner=true → 免费上下文耗尽，走 SKILL.md §8 迁移；否则查 §7。"
  exit 4
fi

echo '{"step":"dry_run_complete"}'
exit 0
