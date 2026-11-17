#!/usr/bin/env bash
# gpt_bus.sh — LEAD(ChatGPT) ↔ EXEC(本地) 协作总线的一体化入口
#
# 两个方向：
#   LEAD→EXEC  轮询 GitHub Issue，发现新派工       → gpt_bus_poll.py
#   EXEC→LEAD  投递单行敲门到 ChatGPT 网页会话     → gpt_bus_wake.sh
#
# 用法：
#   gpt_bus.sh poll                 查看是否有新派工（有新派工 rc=10）
#   gpt_bus.sh list                 列出全部角色化评论
#   gpt_bus.sh mark <id...>         标记派工已处理
#   gpt_bus.sh wake <消息文件>       投递单行敲门唤醒 LEAD
#   gpt_bus.sh cycle                一轮完整巡检：poll → 有待办就打印清单
#   gpt_bus.sh listen [间隔秒]      持续巡检（前台；Ctrl-C 退出）。默认 180s
#
# 设计边界（必须知道）：
#   1) 本脚本只能"发现"与"敲门"，不能替代 ChatGPT 的思考与编码。
#   2) ChatGPT 只在开着的网页会话里响应；页面关闭/掉登录则 wake 失败（rc=2）。
#   3) listen 是前台阻塞循环，不适合无人值守长跑；需常驻请用桌面端定时任务。
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
POLL="$REPO_ROOT/scripts/gpt_bus_poll.py"
WAKE="$REPO_ROOT/scripts/gpt_bus_wake.sh"

cmd="${1:-}"
case "$cmd" in
  poll)  exec python3 "$POLL" poll ;;
  list)  exec python3 "$POLL" list ;;
  status) exec python3 "$POLL" status ;;
  mark)
    shift
    [ $# -ge 1 ] || { echo "用法: gpt_bus.sh mark <id...>" >&2; exit 6; }
    exec python3 "$POLL" mark "$@" ;;
  wake)
    shift
    [ $# -ge 1 ] || { echo "用法: gpt_bus.sh wake <消息文件>" >&2; exit 6; }
    exec bash "$WAKE" "$@" ;;
  cycle)
    python3 "$POLL" poll
    rc=$?
    if [ $rc -eq 10 ]; then
      echo "──── 上面是待办。执行后请：gpt_bus.sh mark <id...> ────"
    elif [ $rc -eq 0 ]; then
      echo "──── 无新派工 ────"
    fi
    exit $rc ;;
  listen)
    shift
    INTERVAL="${1:-180}"
    echo "[listen] 每 ${INTERVAL}s 巡检一次；Ctrl-C 退出"
    while true; do
      echo "── $(date -u +%Y-%m-%dT%H:%M:%SZ) ──"
      python3 "$POLL" poll
      rc=$?
      [ $rc -eq 10 ] && echo "[listen] ↑ 发现新派工，等待人工/上层执行"
      sleep "$INTERVAL"
    done ;;
  *)
    cat >&2 <<'EOF'
用法:
  gpt_bus.sh poll              查看是否有新派工（rc=10 表示有）
  gpt_bus.sh list              列出全部角色化评论
  gpt_bus.sh status            状态文件摘要
  gpt_bus.sh mark <id...>      标记派工已处理
  gpt_bus.sh wake <消息文件>    投递单行敲门唤醒 LEAD
  gpt_bus.sh cycle             一轮巡检
  gpt_bus.sh listen [秒]       持续巡检（前台）
EOF
    exit 6 ;;
esac
