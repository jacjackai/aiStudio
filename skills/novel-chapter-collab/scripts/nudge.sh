#!/usr/bin/env bash
# dev-collab 网页规划席投递：原生填充 →〔失败则原生 paste fallback〕→ GitHub chip → 思考 → 发送 → 投递确认
# 投递确认只核「这条进了 thread、composer 已清空」；等回帖是 wait_reply.sh 的事，通道死活是 probe_seat.sh 的事。
# 用法: nudge.sh <消息文本文件> <bsk短码> [--dry-run] [--force]
#       nudge.sh --self-test        # 固定回归样本＋本地模拟，不连页面、不发送
#       环境变量 NUDGE_FORCE_PASTE=1：跳过 fill 直连 paste fallback（回归这条路径用）
#
# 2026-11-06 重写（bsk 0.4.2）：旧版用 document.execCommand('insertText') 注入，
# 该动作被扩展记成「人类输入」，标签页翻成 mode=human 后永久收回控制权（cooperate wait 不阻塞，
# 官方 wait→sync 恢复路径是空转）。现在：打字首选 `bsk fill --no-clear`（原生填充，不清场），
# 清场走原生 Meta+A + Backspace，点击/按键一律用原生 click/press。禁止在任何 evaluate 里写 DOM 文本。
#
# 2026-11-13 补 paste fallback：部分会话里 fill 持续报「page moved focus away」，
# 三轮重试一个字也落不进去。改派原生 ClipboardEvent('paste')（DataTransfer 带 text/plain）
# 让 ProseMirror 自己插入——浏览器原生粘贴事件，不是写 DOM 文本，不会记成人类 input 活动；
# 已退役的 execCommand/insertText 不得复活。fallback 前后同样清场回读＋PRE-SEND 硬校验。
#
# 2026-11-08 加固定回归自测（issue #25 P6；2026-11-13 增 J；2026-11-28 增 K，现十一项 A—K）：composer 可见选择器、清场后长度 0、
# GitHub chip 不计入全长、UTF-16 长度核算（测试串含 BMP＋补充平面），另加动作目标唯一、
# chip 节点判据、投递确认轮询、URL mark、dry-run 残留幂等、paste fallback 边界、
# 发送前全文全等（含同前缀同长度异正文反例）。任何一项失败 rc 5，且在发送前退出；
# 真实投递每次先跑同一套自测，不允许「自测失败但继续发送」。
# 2026-11-08 补：SPA 切会话后页面会残留隐藏 .ProseMirror（实测新聊天页 2 个：旧节点藏旧草稿、
# 新节点为空），选择器因「matched 2 elements」拒动、fill 落到旧节点。点/填/按键改走快照 ref
# （快照只列可见节点），并把「动作不许直连 .ProseMirror」纳入自测。
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"

usage() { echo "用法: nudge.sh <消息文本文件> <bsk短码> [--dry-run] [--force] | nudge.sh --self-test" >&2; }

msg_file=""; sess=""; dry=0; force=0; self_mode=0
for a in "$@"; do
  case "$a" in
    --self-test|--preflight) self_mode=1 ;;
    --dry-run) dry=1 ;;
    --force) force=1 ;;
    -*) echo "未知参数: $a"; exit 6 ;;
    *)
      if [ -z "$msg_file" ]; then msg_file="$a"
      elif [ -z "$sess" ]; then sess="$a"
      else echo "多余参数: $a"; exit 6; fi ;;
  esac
done

self_test() {
  python3 - "$0" "${SELF_TEST_VERBOSE:-0}" <<'PY'
import pathlib, re, sys

src = pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')
verbose = sys.argv[2] == '1'
fails = []

def check(name, ok, detail):
    if verbose or not ok:
        print(f'  [{"PASS" if ok else "FAIL"}] {name}：{detail}')
    if not ok:
        fails.append(name)

# A. composer 选择器：五个量测点（composer_state／paste fallback／chip 检查／发送前硬校验／投递确认）都必须
#    定位「form 内可见 ProseMirror 的最后一个」，且量测跳过 contenteditable=false；
#    少一处就可能在 broken 站点上继续发送。
#    2026-11-26 实测：SPA 切会话残留的隐藏旧编辑器 offsetParent 非空（仅 display:none 才为 null），
#    旧的「取第一个可见」会读到残留节点里的旧草稿 → 假报「composer 有别的草稿」ABORT，
#    --force 清场也清错节点；真 composer＝form 内、视口底部小尺寸节点，故一律 closest('form') 过滤后取末位。
need = "document.querySelectorAll('." + "ProseMirror')).filter(x => x.offsetParent && x.closest('form')).pop()"
sites = src.count(need)
skip_chip = "parentElement.closest('[contenteditable=false]')" in src
missing = [] if sites >= 4 and skip_chip else [f'form 内可见选择器 {sites} 处（需 ≥4：五个量测点＋自测样例）' + ('' if skip_chip else '；缺 ce=false 跳过')]
if not missing and verbose:
    try:
        import subprocess
        js = "(() => { const e = Array.from(document.querySelectorAll('.ProseMirror')).filter(x => x.offsetParent && x.closest('form')).pop(); if (!e) return 0; const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let s='', n; while ((n = w.nextNode())) { if (!n.parentElement.closest('[contenteditable=false]')) s += n.textContent; } return s.length; })()"
        subprocess.run(['node', '-e', 'new Function(process.argv[1])', js],
                       capture_output=True, check=True)
        detail = f'form 内可见选择器 {sites} 处＋跳过 ce=false＋JS 语法通过'
    except FileNotFoundError:
        detail = f'form 内可见选择器 {sites} 处＋跳过 ce=false（node 不可用，跳过语法检查）'
    except subprocess.CalledProcessError:
        missing.append('composer_state JS 语法')
        detail = 'JS 语法检查失败'
else:
    detail = ('缺：' + '；'.join(missing)) if missing else f'form 内可见选择器 {sites} 处＋跳过 ce=false'
check('A composer 选择器', not missing, detail)

TEST = '测试🦊送达'  # BMP＋补充平面（emoji 在 UTF-16 占 2 个码元）

def u16(s):
    return len(s.encode('utf-16-le')) // 2

def measure(nodes):
    """复刻 composer_state：只累计可编辑文本，去换行、去尾部空白，按 UTF-16 计长。"""
    s = ''.join(t for editable, t in nodes if editable).replace('\n', '').rstrip()
    return u16(s)

# B. 清场后长度 0（chip 仍在、编辑器只剩尾部空白）
n = measure([(False, 'GitHub'), (True, '   ')])
check('B 清场后长度为 0', n == 0, f'模拟 [{n}]')

# C. GitHub chip 不计入全长
n = measure([(False, 'GitHub'), (True, TEST)])
check('C GitHub chip 不计入全长', n == u16(TEST), f'{u16("GitHub" + TEST)}→{n}')

# D. UTF-16 长度核算：BMP＋补充平面混合串
bmp = sum(1 for ch in TEST if ord(ch) <= 0xFFFF)
sup = sum(1 for ch in TEST if ord(ch) > 0xFFFF)
check('D UTF-16 长度核算', sup >= 1 and bmp >= 1 and u16(TEST) == len(TEST) + sup,
      f'{TEST!r} BMP={bmp} 补充平面={sup} len={len(TEST)} u16={u16(TEST)}')

# E. 动作目标唯一：同一页面可能有隐藏编辑器（新聊天页实测 2 个 .ProseMirror），
#    选择器会因「matched 2 elements」拒动或落到旧节点；点/填/按键只许走快照 ref。
bad_sel = src.count('--selector" ' + '".ProseMirror"')
calls = src.count('"$(composer' + '_ref)"')
check('E 动作目标唯一', bad_sel == 0 and calls >= 10,
      f'直连选择器 {bad_sel} 处（需 0）＋composer_ref {calls} 处（需 ≥10）')

# F. GitHub chip 判据：chip 是编辑器内的 ce=false mention，innerText 不换行，
#    按行匹配会假报缺失（实测 form.innerText 显示为「…复核。GitHub 思考」一行）。
legacy_chip = src.count("split('" + "\\n').some(x => x.trim() === 'GitHub')")
chip_mark = ("x.children.length === 0 && x.textContent.trim" +
             "() === 'GitHub' && x.closest('[contenteditable=false]')")
chip_hits = src.count(chip_mark)
check('F GitHub chip 判据', legacy_chip == 0 and chip_hits >= 2,
      f'按行匹配 {legacy_chip} 处（需 0）＋chip 节点判据 {chip_hits} 处（需 ≥2：挂 chip 后与发送前各一）')

# G. 投递确认：带 chip 的消息发出后连接器先拉 issue/commit，正文延迟入 DOM；
#    新聊天生成期间 user 消息甚至不渲染（实测 body/outerHTML 都查不到）。
#    确认须有界轮询，并允许「composer 清空＋URL 跳到 /c/」作为新线程的投递事实。
usr = src.count('[data-message-author-role=' + 'user]')
poll = src.count('for i in 1 2 3 4 5 6 7' + ' 8 9 10 11 12')
urlf = src.count('start_' + 'url')
check('G 投递确认轮询', usr >= 1 and poll == 1 and urlf >= 2,
      f'user 节点判据 {usr} 处（需 ≥1）＋12 次有界轮询 {poll} 处（需 1）＋URL 跳转兜底 {urlf} 处（需 ≥2）')

# H. 投递确认 mark 避开 URL 段：页面把裸 URL 渲染成链接节点，跨进 URL 的前 24 字会假报未投递
#    （2026-11-08 实测）；mark 只取 URL 之外的文本段，旧写法（直接截前 24 字）须绝迹。
naive_mark = src.count('sys.argv[1]' + '[:24]')
sample = '[qoder]｜v9-03 判词：https://github.com/a/b 见上'
m = ([s.strip() for s in re.split(r'https?://\S+', sample) if len(s.strip()) >= 8] or [sample])[0][:24]
check('H URL mark 避开链接段', naive_mark == 0 and 'http' not in m and m in sample,
      f'旧截断 {naive_mark} 处（需 0）＋样串 mark={m!r}')

# I. --dry-run 残留幂等：chip 已挂／思考已开时跳过，再点一次是摘掉／关掉（2026-11-08 实测）
skip_chip = src.count('CHIP already attached')
skip_th = src.count('THINK already on')
check('I 残留幂等', skip_chip >= 1 and skip_th >= 1,
      f'chip 跳过 {skip_chip} 处（需 ≥1）＋思考跳过 {skip_th} 处（需 ≥1）')

# J. paste fallback 边界（2026-11-13）：fill 失败只允许原生粘贴事件，不得直接写 DOM 文本
#    （自指字符串一律拼接拆开，避免自测代码本身把计数凑绿）。
pe = src.count("new Clipboard" + "Event('paste'")
sd = src.count("dt.set" + "Data('text/plain'")
sw = src.count("NUDGE_FORCE" + "_PASTE")
call = src.count('act evaluate "$paste' + '_js"')
dom_assign = src.count('.text' + 'Content =') + src.count('.inner' + 'HTML =')
check('J paste fallback 边界', pe >= 1 and sd >= 1 and sw >= 2 and call >= 1 and dom_assign == 0,
      f'paste 事件 {pe}／setData {sd}／回归开关 {sw}／evaluate 调用 {call}／DOM 赋值 {dom_assign}（需 0）')

# K. 发送前最终校验＝全文全等（2026-11-28 P1，#51 LEAD 返修：head16＋len 判据有「同前缀、同长度、
#    正文不同」的竞态——检查与发送之间 composer 被换成另一条同头同长的草稿时旧判据照样放行）。
#    反例可复算：构造 head16 相同、UTF-16 全长相同、仅一字之差的两条消息——
#      旧判据（head_ok＋len_ok）对反例放行；新判据（txt === want，即 PRE-SEND 的 full_ok）必须拒绝；
#      正例（逐字相同）放行；两者 SHA-256 不同。
#    另断言源码：PRE-SEND 代码行用的是全等比较且不含旧 head 判据；发送闸只认 full_ok。
#    （自指字符串一律拼接拆开，避免自测代码本身把计数凑绿。）
import hashlib
want_k = '头部十六字之后还有正文的内容用于反例测试甲'
other_k = '头部十六字之后还有正文的内容用于反例测试乙'   # 同 head16、同长、仅末字不同
pre_line = next((l for l in src.splitlines() if l.startswith('pre="$(read_js ')), '')
u16 = lambda s: len(s.encode('utf-16-le')) // 2
same_head = want_k[:16] == other_k[:16]
same_len = u16(want_k) == u16(other_k)
old_ok = (other_k[:16] == want_k[:16]) and (u16(other_k) == u16(want_k))   # 旧判据（head_ok＋len_ok）对反例的结论
new_ok = other_k == want_k                                 # 新判据对反例的结论（＝PRE-SEND 的 txt === want）
pos_ok = want_k == want_k                                  # 正例
sha_want = hashlib.sha256(want_k.encode('utf-8')).hexdigest()
sha_other = hashlib.sha256(other_k.encode('utf-8')).hexdigest()
has_full = ('full' + '_ok') in pre_line and ('txt === ') in pre_line
has_weak = ('head' + '_ok') in pre_line
gate_full = src.count('grep -q \'"full' + '_ok":true\'') >= 1
gate_weak = src.count('grep -q \'"head' + '_ok":true\'') >= 1
check('K 发送前全文全等＋同前缀同长度异正文反例',
      same_head and same_len and old_ok and (not new_ok) and pos_ok and (sha_want != sha_other)
      and has_full and (not has_weak) and gate_full and (not gate_weak),
      f'反例 head16 同={same_head}／长同={same_len}／旧判据放行={old_ok}／新判据放行={new_ok}／'
      f'正例放行={pos_ok}／sha 不同={sha_want != sha_other}／PRE-SEND 用全等={has_full}／含旧 head 判据={has_weak}／'
      f'闸只认 full_ok={gate_full and not gate_weak}')

# L. 防再犯（2026-12-02 实投 ABORT 根因）：$want 变量真源＝完整消息，不得截成 head16。
#    P1 全文全等比较（三处 SHA＋PRE-SEND txt===want）把 $want 当整句；若被截成 [:16]，
#    则 sha256(全文) 恒 ≠ sha256(head16)，全等闸永不放行→每次真投递必 ABORT。
#    K 项只查 PRE-SEND 代码行本身，抓不住这种「变量被截断」，故单独加 L。
want_line = next((l for l in src.splitlines() if l.lstrip().startswith('want=')), '')
l_is_full = want_line.strip() == 'want="$msg"'
l_no_trunc = ('[:1' + '6]' not in want_line)
check('L $want 变量真源＝完整消息（防 head16 截断回归）',
      l_is_full and l_no_trunc,
      f'want 赋值行={want_line.strip()!r} 整句={l_is_full} 非截断={l_no_trunc}')

if fails:
    print('SELF-TEST FAIL: ' + '、'.join(fails))
    sys.exit(5)
print('SELF-TEST OK')
PY
}

self_test || { echo "ABORT: 自测未过，未发送（先修 nudge.sh 再投递）"; exit 5; }
[ "$self_mode" = 1 ] && exit 0

[ -n "$msg_file" ] && [ -n "$sess" ] || { usage; exit 6; }
[ -f "$msg_file" ] || { echo "消息文件不存在: $msg_file"; exit 6; }
msg="$(cat "$msg_file")"
case "$msg" in
  *$'\n'*) echo "ABORT: 消息含换行——填充可能被当成提交键，请压成单行"; exit 6 ;;
esac

# 全长期望按 UTF-16 码元计，与 JS .length 同口径（emoji 占 2，Python len 会少算）
want="$msg"
want_len="$(python3 -c 'import sys; print(len(sys.argv[1].encode("utf-16-le"))//2)' "$msg")"

# sync 取 context+observation；每次动作前都必须重新取（0.4.2 的一次性凭证）
sync_ids() {
  local out
  out="$(bsk cooperate sync --session "$sess" --json 2>/dev/null)"
  # 页面 activity 里可能带裸换行/控制字符，标准 json 解析会整段失败 → 先转义再 strict=False
  CTX="$(printf '%s' "$out" | python3 -c 'import json,sys
try:
    d=json.loads(sys.stdin.read(), strict=False)
    print("" if "code" in d else d.get("context_id",""))
except Exception: print("")')"
  OBS="$(printf '%s' "$out" | python3 -c 'import json,sys
try:
    d=json.loads(sys.stdin.read(), strict=False)
    print("" if "code" in d else (d.get("observation_id") or (d.get("observation") or {}).get("observation_id","")))
except Exception: print("")')"
  [ -n "$CTX" ] && [ -n "$OBS" ]
}

# act <命令...>：sync + 执行，遇到观察漂移/聚焦抖动自动重试
act() {
  local i out
  for i in 1 2 3 4 5; do
    if ! sync_ids; then
      echo "SYNC_DENIED"
      return 4
    fi
    out="$(bsk "$@" --session "$sess" --context "$CTX" --observation "$OBS" 2>&1 | head -4)"
    case "$out" in
      *"strict observation changed"*|*"page moved focus"*|*"observation ref was not found"*)
        sleep 1.5; continue ;;
    esac
    printf '%s' "$out"
    return 0
  done
  echo "RETRIED_FAIL: $out"
  return 5
}

# read <js>：只读脚本（0.4.2 下只读不产生活动记录）；禁止写 DOM 文本
read_js() {
  local i out
  for i in 1 2 3 4 5; do
    sync_ids || { echo "SYNC_DENIED"; return 4; }
    out="$(bsk evaluate "$1" --session "$sess" --context "$CTX" --observation "$OBS" 2>&1 | head -3)"
    case "$out" in *"strict observation changed"*) sleep 1.2; continue ;; esac
    printf '%s' "$out"
    return 0
  done
  echo "RETRIED_FAIL"
  return 5
}

# snap_ref <grep 正则>：从最新快照里取最后一个匹配元素的 ref
snap_ref() {
  bsk snapshot --session "$sess" 2>/dev/null | grep -E "$1" | tail -1 | grep -oE '@e[0-9]+'
}

# ref <正则>：取不到就失败关闭，绝不带着空目标去点
ref() {
  local r
  r="$(snap_ref "$1")"
  [ -n "$r" ] || { echo "ABORT: 页面找不到元素 [$1]（未发送）"; exit 3; }
  printf '%s' "$r"
}

# composer 目标：快照只列可见节点，能绕开 SPA 残留的隐藏编辑器；每次动作前重取，不缓存。
composer_ref() { ref 'textbox "询问 ChatGPT"'; }

# 量测只取可编辑文本：chip 是 contenteditable=false 节点、挂 chip 后编辑器还补一个尾空格，
# 用 innerText 全长会把它们算进正文（实测 249→256），故 TreeWalker 跳过 ce=false 再 trimEnd。
composer_state() {
  read_js "(() => { const e = Array.from(document.querySelectorAll('.ProseMirror')).filter(x => x.offsetParent && x.closest('form')).pop(); if (!e) return JSON.stringify({len:-1,head:''}); const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let s='', n; while ((n = w.nextNode())) { if (!n.parentElement.closest('[contenteditable=false]')) s += n.textContent; } const t = s.replace(/\n/g,'').replace(/\s+$/,''); return JSON.stringify({len: t.length, head: t.slice(0,16), full: t}); })()"
}

# ---- 1 前置检查：composer 必须为空或已是我们这条消息（--force 才允许清场） ----
# 记下发送前 URL：新聊天首条消息发出后页面会跳到 /c/…，这是比正文回读更硬的事实
# （实测新聊天线程在生成期间不把 user 消息放进 DOM，body.innerText 与 outerHTML 都查不到）。
start_url="$(read_js "location.href" | tr -d '[:space:]')"
st="$(composer_state)"
printf 'PRE %s\n' "$st"
case "$st" in SYNC_DENIED*|RETRIED_FAIL*) echo "ABORT: 拿不到页面（见上）"; exit 4 ;; esac
clen="$(printf '%s' "$st" | python3 -c 'import json,sys; print(json.load(sys.stdin)["len"])' 2>/dev/null)"
if [ "${clen:-0}" -gt 1 ]; then
  # 2026-11-28 P1 加固（#51 LEAD 判词）：head16+len 判据有检查—发送竞态，改完整正文 SHA-256 相等（三处同步）
  has="$(printf '%s' "$st" | python3 -c 'import json,sys
import json,sys,hashlib
d=json.load(sys.stdin); print(1 if hashlib.sha256(d["full"].encode("utf-8")).hexdigest()==sys.argv[1] else 0)' "$(printf '%s' "$want" | openssl dgst -sha256 -hex | awk '{print $NF}')" 2>/dev/null)"
  if [ "$has" = "1" ]; then
    echo "SKIP_FILL: composer 已是这条消息"
  elif [ "$force" = "1" ]; then
    # 必须先点进 composer：chip 挂着时焦点可能在 chip 上，Meta+A 选不中正文
    act click "$(composer_ref)" >/dev/null
    act press "Meta+A" "--ref" "$(composer_ref)" >/dev/null; act press "Backspace" "--ref" "$(composer_ref)" >/dev/null
    echo "CLEARED composer（--force）"
  else
    echo "ABORT: composer 里有别的草稿（len=${clen:-未知}）——不清场不发送；确认可丢再 --force"; exit 7
  fi
fi

# ---- 2 原生填充（--no-clear：默认清场步会触发页面重渲染导致 fill 失焦） ----
# fill 三轮仍报「page moved focus away」时走 paste fallback；NUDGE_FORCE_PASTE=1 直连该路径做回归。
if [ "${has:-0}" != "1" ]; then
  ok=0; st2=""
  if [ "${NUDGE_FORCE_PASTE:-0}" != "1" ]; then
  for round in 0 1 2; do
    # 0.4.2 实测：navigate 刚落地或页面空闲重排后，composer 尚未水合完毕，
    # 直接 fill 报「page moved focus away from the fill target」且一个字都落不进去。
    # 点进编辑区只拿到 DOM 焦点，不足以完成水合；失败后须用一次真实按键激活再重试。
    act click "$(composer_ref)" >/dev/null
    sleep 1
    echo "[1] round=$round $(act fill "--ref" "$(composer_ref)" "--no-clear" "--value" "$msg")"
    sleep 1
    st2="$(composer_state)"
    ok="$(printf '%s' "${st2:-页面竞态}" | python3 -c 'import json,sys
import json,sys,hashlib
d=json.load(sys.stdin); print(1 if hashlib.sha256(d["full"].encode("utf-8")).hexdigest()==sys.argv[1] else 0)' "$(printf '%s' "$want" | openssl dgst -sha256 -hex | awk '{print $NF}')" 2>/dev/null)"
    [ "${ok:-0}" = "1" ] && break
    [ "$round" = "2" ] && break
    # press 必须带 ref 才落地：不带时 Meta+A／Backspace 静默无效（实测）
    act press "x" "--ref" "$(composer_ref)" >/dev/null
    act press "Meta+A" "--ref" "$(composer_ref)" >/dev/null
    act press "Backspace" "--ref" "$(composer_ref)" >/dev/null
    sleep 1
    # 预热按 x 会留字，清场没落地就带污染进下一轮 fill——读回确认，不清空不重试
    st3="$(composer_state)"
    left="$(printf '%s' "${st3:-页面竞态}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["len"])' 2>/dev/null)"
    if [ "${left:--1}" != "0" ]; then
      act press "Meta+A" "--ref" "$(composer_ref)" >/dev/null
      act press "Backspace" "--ref" "$(composer_ref)" >/dev/null
      sleep 1
      st3="$(composer_state)"
      left="$(printf '%s' "${st3:-页面竞态}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["len"])' 2>/dev/null)"
      [ "${left:--1}" = "0" ] || { echo "ABORT: 预热后清场未确认（len=${left:--1}，${st3:-页面竞态}）"; exit 3; }
    fi
    echo "WARMUP round=$round 按键预热后重试"
    sleep 2
  done
  fi
  if [ "${ok:-0}" != "1" ]; then
    echo "[1-paste] FILL_FAILED：改用原生 paste fallback（${st2:-页面竞态}）"
    # 预热轮可能留下字符；paste 是追加语义，先清场并回读确认，不带污染进正文。
    act click "$(composer_ref)" >/dev/null
    act press "Meta+A" "--ref" "$(composer_ref)" >/dev/null
    act press "Backspace" "--ref" "$(composer_ref)" >/dev/null
    sleep 1
    st3="$(composer_state)"
    left="$(printf '%s' "${st3:-页面竞态}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["len"])' 2>/dev/null)"
    [ "${left:--1}" = "0" ] || { echo "ABORT: paste 前清场未确认（len=${left:--1}，${st3:-页面竞态}）"; exit 3; }
    paste_js="$(python3 - "$msg" <<'PY'
import json, sys
lit = json.dumps(sys.argv[1], ensure_ascii=False)
lit = lit.replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
print("(() => { const e = Array.from(document.querySelectorAll('.ProseMirror')).filter(x => x.offsetParent && x.closest('form')).pop(); if (!e) return 'NO_EDITOR'; e.focus(); const dt = new DataTransfer(); dt.setData('text/plain', " + lit + "); const ev = new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}); e.dispatchEvent(ev); return 'PASTE_DISPATCHED'; })()")
PY
)"
    act evaluate "$paste_js" >/dev/null
    sleep 1
    st2="$(composer_state)"
    ok="$(printf '%s' "${st2:-页面竞态}" | python3 -c 'import json,sys
import json,sys,hashlib
d=json.load(sys.stdin); print(1 if hashlib.sha256(d["full"].encode("utf-8")).hexdigest()==sys.argv[1] else 0)' "$(printf '%s' "$want" | openssl dgst -sha256 -hex | awk '{print $NF}')" 2>/dev/null)"
    echo "[1-paste] 回读 ${st2}"
    [ "${ok:-0}" = "1" ] || { echo "ABORT: paste fallback 回读不符（未发送）"; exit 3; }
  fi
fi

# ---- 3 挂 GitHub chip（幂等：--dry-run 留下的 chip 直接复用；再点一次会摘掉） ----
chip_js="(() => { const e = Array.from(document.querySelectorAll('.ProseMirror')).filter(x => x.offsetParent && x.closest('form')).pop(); if (!e) return JSON.stringify({chip:false,no_editor:true}); const chip = Array.from(e.querySelectorAll('span,button,a,div')).some(x => x.children.length === 0 && x.textContent.trim() === 'GitHub' && x.closest('[contenteditable=false]')); return JSON.stringify({chip}); })()"
chip="$(read_js "$chip_js")"
if printf '%s' "$chip" | grep -q '"chip":true'; then
  echo "[2-3] CHIP already attached（跳过挂载）"
else
  echo "[2] $(act click "$(ref 'button "添加文件')")"
  sleep 2
  echo "[3] $(act click "$(ref 'button "GitHub ')")"
  sleep 2
  chip="$(read_js "$chip_js")"
fi
echo "CHIP $chip"
printf '%s' "$chip" | grep -q '"chip":true' || { echo "ABORT: 无 GitHub chip（未发送）"; exit 3; }

# ---- 4 开思考（挂 chip 会复位它；已开则跳过，再点会关掉；disabled = 通道死亡） ----
th_js="(() => { const t = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && x.closest('form') && x.innerText.trim() === '思考'); return JSON.stringify({pressed: t ? t.getAttribute('aria-pressed') : 'GONE', disabled: t ? t.disabled : 'GONE'}); })()"
th="$(read_js "$th_js")"
if printf '%s' "$th" | grep -q '"pressed":"true"'; then
  echo "[4] THINK already on（跳过）"
else
  echo "[4] $(act click "$(ref 'button "思考"$')")"
  sleep 2
  th="$(read_js "$th_js")"
fi
echo "THINK $th"
printf '%s' "$th" | grep -q '"pressed":"true"' || {
  printf '%s' "$th" | grep -q '"disabled":true' && echo "ABORT: 思考按钮 disabled＝通道已死，请迁移会话（未发送）" || echo "ABORT: 思考未开（未发送）"
  exit 3; }

# ---- 5 发送前硬校验：正文头 + chip + 思考 ----
pre="$(read_js "(() => { const e = Array.from(document.querySelectorAll('.ProseMirror')).filter(x => x.offsetParent && x.closest('form')).pop(); const t = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && x.closest('form') && x.innerText.trim() === '思考'); let txt = ''; if (e) { const w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) { if (!n.parentElement.closest('[contenteditable=false]')) txt += n.textContent; } txt = txt.replace(/\n/g,'').replace(/\s+$/,''); } return JSON.stringify({full_ok: e ? txt === $(python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$want") : false, len_ok: e ? txt.length === $want_len : false, chip: e ? Array.from(e.querySelectorAll('span,button,a,div')).some(x => x.children.length === 0 && x.textContent.trim() === 'GitHub' && x.closest('[contenteditable=false]')) : false, pressed: t ? t.getAttribute('aria-pressed') : 'GONE'}); })()")"
echo "PRE-SEND $pre"
# 2026-11-28 P1（#51 LEAD 返修）：发送前最终校验升级完整正文全等（head16+len 有同前缀同长度异正文竞态）
# 反例机械证明：txt === $want 为全文全等比较——同前缀同长度但正文不同的草稿 txt ≠ want，
# full_ok=false → ABORT（未发送），竞态在判定层面被消除；正例（全文逐字相同）才放行。
printf '%s' "$pre" | grep -q '"full_ok":true' || { echo "ABORT: 正文全文不符（未发送）"; exit 3; }
printf '%s' "$pre" | grep -q '"len_ok":true' || { echo "ABORT: 正文全长不符（未发送）"; exit 3; }
printf '%s' "$pre" | grep -q '"chip":true' || { echo "ABORT: 无 GitHub chip（未发送）"; exit 3; }
printf '%s' "$pre" | grep -q '"pressed":"true"' || { echo "ABORT: 思考未开（未发送）"; exit 3; }

if [ "$dry" = "1" ]; then echo "DRY-RUN: 全部前置通过，未发送"; exit 0; fi

# ---- 6 发送并做「投递确认」（有界轮询事实核对，不等回帖：回帖监听是 wait_reply.sh 的事） ----
# 带 GitHub chip 的消息发送后，连接器会先拉取 issue/commit（实测页面停在「获取…」占位，
# 正文暂不入 DOM），6 秒一次核对会假报未投递。改为有界轮询：composer 清空＋首 24 字命中即确认。
echo "[5] $(act click "$(ref 'button "发送"$')")"
sleep 6
# 含裸 URL 的消息：页面把 URL 渲染成链接节点，mark 跨进 URL 段就匹配不上（2026-11-08 实测假阴性）。
# mark 只取 URL 之外的文本段（优先开头，否则第一个 ≥8 字的段）；纯 URL 消息退回原样并提示人工核。
mark="$(python3 - "$msg" <<'PY'
import json, re, sys
msg = sys.argv[1]
segs = [s.strip() for s in re.split(r'https?://\S+', msg)]
segs = [s for s in segs if len(s) >= 8]
print(json.dumps((segs[0] if segs else msg)[:24]))
PY
)"
case "$msg" in *http*) echo "NOTE 消息含 URL：mark 已避开链接段" ;; esac
conf=""
conf_ok() {
  printf '%s' "$1" | python3 -c 'import json,sys
try:
    d = json.loads(sys.stdin.read())
except Exception:
    print(0); raise SystemExit
url = d.get("url") or ""
new_thread = url.startswith("https://chatgpt.com/c/") and url != sys.argv[1]
print(1 if d.get("composer") == 0 and (d.get("in_thread") is True or new_thread) else 0)' "$start_url"
}
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
  conf="$(read_js "(() => { const e = Array.from(document.querySelectorAll('.ProseMirror')).filter(x => x.offsetParent && x.closest('form')).pop(); const u = Array.from(document.querySelectorAll('[data-message-author-role=user]')); const hit = document.body.innerText.includes($mark) || u.some(x => x.innerText.includes($mark)); return JSON.stringify({in_thread: hit, users: u.length, composer: e ? e.innerText.replace(/\n/g,'').length : -1, title: document.title, url: location.href}); })()")"
  [ "$(conf_ok "$conf")" = "1" ] && break
  [ "$i" = "12" ] && break
  sleep 5
done
echo "[6] $conf"
[ "$(conf_ok "$conf")" = "1" ] || {
  echo "ABORT: 投递未确认（thread 未命中或 composer 未清空）——先查页面，不要重发；消息含 URL 时先排除链接渲染造成的 mark 假阴性" >&2
  exit 5; }
echo "DELIVERY CONFIRMED"
