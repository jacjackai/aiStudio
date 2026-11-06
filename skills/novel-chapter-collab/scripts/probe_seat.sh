#!/usr/bin/env bash
# 通道健康探针：只回答「网页席位还活着吗、是否正在生成」，不判断「交没交」（那是 wait_reply.sh 的事）。
# 用法: probe_seat.sh <bsk短码> [--json]
# 读页面状态：耗尽横幅／思考按钮 disabled／停止生成按钮／composer 长度。全程只读，不产生人类活动记录。
# rc: 0=通道可用（空闲或正在生成） 2=通道已死（横幅／思考禁用） 3=拿不到页面（会话已停／未开）
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"

sess="${1:?用法: probe_seat.sh <bsk短码> [--json]}"
mode="${2:-}"

sync_ids() {
  local out
  out="$(bsk cooperate sync --session "$sess" --json 2>/dev/null)"
  CTX="$(printf '%s' "$out" | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin)
    print("" if "code" in d else d.get("context_id",""))
except Exception: print("")')"
  OBS="$(printf '%s' "$out" | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin)
    print("" if "code" in d else d.get("observation_id",""))
except Exception: print("")')"
  [ -n "$CTX" ] && [ -n "$OBS" ]
}

read_js() {
  local i out
  for i in 1 2 3; do
    sync_ids || return 4
    out="$(bsk evaluate "$1" --session "$sess" --context "$CTX" --observation "$OBS" 2>&1 | head -1)"
    case "$out" in
      *"strict observation changed"*|*"observation ref was not found"*) sleep 1.2; continue ;;
    esac
    printf '%s' "$out"
    return 0
  done
  return 5
}

JS="(() => {
  const body = document.body.innerText || '';
  const think = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && x.closest('form') && x.innerText.trim() === '思考');
  const stop = Array.from(document.querySelectorAll('button')).find(x => x.offsetParent && /停止/.test((x.getAttribute('aria-label') || '') + x.innerText));
  const pm = Array.from(document.querySelectorAll('.ProseMirror')).find(x => x.offsetParent);
  return JSON.stringify({
    banner: /上下文已用完|升级以在此继续/.test(body),
    think: think ? (think.disabled ? 'disabled' : 'ok') : 'gone',
    generating: !!stop,
    composer: pm ? pm.innerText.replace(/\n/g,'').length : -1,
    title: document.title
  });
})()"

# 页面加载中 evaluate 可能暂时报错：取到 JSON 为止，最多 3 次
state=""
for _ in 1 2 3; do
  state="$(read_js "$JS")"
  case "$state" in
    \{*) break ;;
  esac
  sleep 2
done
case "$state" in
  \{*) : ;;
  *) echo "SEAT unreachable=1 reason=no-json" >&2; exit 3 ;;
esac

if [ "$mode" = "--json" ]; then
  printf '%s\n' "$state" | python3 -c '
import json,sys
d=json.load(sys.stdin)
d["alive"] = not (d["banner"] or d["think"] == "disabled")
print(json.dumps(d, ensure_ascii=False))
sys.exit(0 if d["alive"] else 2)'
else
  printf '%s\n' "$state" | python3 -c '
import json,sys
d=json.load(sys.stdin)
dead = d["banner"] or d["think"] == "disabled"
print("SEAT alive=%s generating=%s banner=%s think=%s composer=%s title=%s" % (
    "false" if dead else "true", str(d["generating"]).lower(),
    str(d["banner"]).lower(), d["think"], d["composer"], d["title"]))
sys.exit(2 if dead else 0)'
fi
