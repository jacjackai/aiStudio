#!/usr/bin/env bash
# dev-collab 网页规划席投递：正文 → GitHub chip → 思考 → 发送 → 回读校验
# 用法: nudge.sh <消息文本文件> <bsk短码>
# 只做敲门：内容一律走 GitHub issue 评论，本脚本不含业务正文。
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"

msg_file="$1"; sess="$2"
msg="$(python3 -c 'import json,sys; print(json.dumps(open(sys.argv[1]).read()))' "$msg_file")"

bs_e() { bsk evaluate "$1" --session "$sess" 2>&1 | head -3; }

# 1 清场并注入正文
bs_e "(() => { const el = Array.from(document.querySelectorAll('.ProseMirror')).find(e => e.offsetParent); if (!el) return 'NO_COMPOSER'; el.focus(); document.execCommand('selectAll', false, null); document.execCommand('delete', false, null); document.execCommand('insertText', false, $msg); return {injected: el.innerText.length}; })()"
sleep 2

# 2 展开加号 → 挂 GitHub chip（挂载项按钮文本以 "GitHub\n" 开头）
bs_e "(() => { const p = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && (x.getAttribute('aria-label')||'').includes('添加文件')); if (!p) return 'NO_PLUS'; p.click(); return 'plus'; })()"
sleep 2
bs_e "(() => { const g = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && /^GitHub\s/.test(x.innerText.trim())); if (!g) return 'NO_GITHUB_ITEM'; g.click(); return 'attached'; })()"
sleep 2

# 3 挂完 chip 思考会被复位，必须在这里重开
bs_e "(() => { const t = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && x.closest('form') && x.innerText.trim() === '思考'); if (!t) return 'NO_TOGGLE'; if (t.getAttribute('aria-pressed') !== 'true') t.click(); return 'thinking'; })()"
sleep 2

# 4 发送前硬校验：正文头部 + chip + 思考为 true，缺一不发
# gen-3 的 chip 渲染为无子元素的叶子 SPAN，innerText 恰好是 "GitHub"（无 Triage/PRs 字样）
pre="$(bs_e "(() => { const el = Array.from(document.querySelectorAll('.ProseMirror')).find(e => e.offsetParent); const t = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && x.closest('form') && x.innerText.trim() === '思考'); const want = $msg.slice(0,20); const chip = Array.from(document.querySelectorAll('form span')).some(x => x.children.length===0 && (x.innerText||'').trim()==='GitHub'); return JSON.stringify({len: el.innerText.length, head_ok: el.innerText.startsWith(want), chip, pressed: t ? t.getAttribute('aria-pressed') : 'GONE'}); })()")"
echo "PRE-SEND $pre"
echo "$pre" | grep -q '"chip":true' || { echo "ABORT: 无 GitHub chip"; exit 3; }
echo "$pre" | grep -q '"pressed":"true"' || { echo "ABORT: 思考未开"; exit 3; }
echo "$pre" | grep -q '"head_ok":true' || { echo "ABORT: 正文开头不符（可能被吞字）"; exit 3; }

bs_e "(() => { const s = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && x.closest('form') && /发送/.test(x.getAttribute('aria-label')||'')); if (!s) return 'NO_SEND'; s.click(); return 'sent'; })()"
sleep 5
bs_e "(() => JSON.stringify({url: location.href, title: document.title}))()"
